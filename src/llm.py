"""LLM client: one OpenAI-compatible interface for the provider model (OpenRouter) and the
local model (Ollama). Models and sampling settings come from config.toml (load_config).

What this module does:
- builds the request: system prompt + advert in <advert> tags + JSON Schema of AdExtraction
  as strict structured output;
- timeout per request and its own retry loop with exponential backoff for transient errors
  (timeouts, connection errors, rate limits, 5xx). The SDK's built-in retries are switched
  off, so every retry is visible and counted in LLMResponse.attempts;
- returns the raw answer, token usage and latency. Validation and the repair attempt live
  in the runner (src/runner.py), not here.
"""

import os
import time
import tomllib
from dataclasses import dataclass
from pathlib import Path

import openai
from dotenv import load_dotenv
from openai import OpenAI

from src.schema import AdExtraction

REPO_ROOT = Path(__file__).resolve().parent.parent
CONFIG_PATH = REPO_ROOT / "config.toml"

RESPONSE_FORMAT = {
    "type": "json_schema",
    "json_schema": {"name": "advertisement", "strict": True, "schema": AdExtraction.model_json_schema()},
}

# Errors worth retrying: the request may succeed a moment later.
# Everything else (bad request, wrong key, unknown model) fails at once.
RETRYABLE = (
    openai.APITimeoutError,
    openai.APIConnectionError,
    openai.RateLimitError,
    openai.InternalServerError,
)


@dataclass(frozen=True)
class ModelConfig:
    name: str                    # short label used in logs and the report (key in config.toml)
    model: str                   # model id sent to the API
    base_url: str
    api_key_env: str | None = None  # name of the .env variable with the key; None for local models
    max_tokens: int = 600       # one advert's JSON is ~150-250 tokens; the cap stops runaway output
    timeout_s: float = 60.0      # per request
    max_retries: int = 2         # extra attempts after the first one, for RETRYABLE errors only
    extra_body: dict | None = None
    price_in_per_1m: float = 0.0   # USD per 1M input tokens (0 for local models)
    price_out_per_1m: float = 0.0  # USD per 1M output tokens


@dataclass(frozen=True)
class Sampling:
    name: str
    temperature: float
    top_p: float


@dataclass(frozen=True)
class Config:
    models: dict[str, ModelConfig]      # by short name, as written to results ("model" field)
    samplings: dict[str, Sampling]
    run_models: list[str]               # what `python main.py` runs by default
    run_prompts: list[str]
    run_samplings: list[str]


def load_config(path: Path = CONFIG_PATH) -> Config:
    """Read config.toml. Unknown keys and names missing from [run] fail loudly."""
    data = tomllib.loads(path.read_text(encoding="utf-8"))
    models = {name: ModelConfig(name=name, **settings) for name, settings in data["models"].items()}
    samplings = {name: Sampling(name=name, **settings) for name, settings in data["samplings"].items()}
    run = data["run"]
    for kind, known in (("models", models), ("samplings", samplings)):
        unknown = [name for name in run[kind] if name not in known]
        if unknown:
            raise SystemExit(f"config.toml: [run] {kind} {unknown} are not defined")
    return Config(models, samplings, list(run["models"]), list(run["prompts"]), list(run["samplings"]))


@dataclass(frozen=True)
class LLMResponse:
    content: str                 # raw text of the answer (JSON expected)
    finish_reason: str | None    # "length" means the answer was cut off by max_tokens
    input_tokens: int
    output_tokens: int
    latency_s: float             # wall time of the whole call, retries and backoff included
    attempts: int                # 1 = succeeded on the first try


def build_messages(system_prompt: str, advert_text: str) -> list[dict]:
    return [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": f"<advert>\n{advert_text}\n</advert>"},
    ]


class LLMClient:
    def __init__(self, config: ModelConfig):
        self.config = config
        api_key = "not-needed"
        if config.api_key_env:
            load_dotenv(REPO_ROOT / ".env")
            api_key = os.getenv(config.api_key_env)
            if not api_key:
                raise SystemExit(f"{config.api_key_env} is missing: copy .env.example to .env and set it")
        self._client = OpenAI(base_url=config.base_url, api_key=api_key,
                              timeout=config.timeout_s, max_retries=0)

    def check_reachable(self) -> None:
        """Fail fast with a clear message (e.g. Ollama not started) instead of 38 errors in a row."""
        try:
            self._client.with_options(timeout=10).models.list()
        except openai.OpenAIError as e:
            raise SystemExit(f"{self.config.name}: {self.config.base_url} is not reachable "
                             f"({type(e).__name__}). For a local model, start Ollama first.") from e

    def complete(self, messages: list[dict], sampling: Sampling) -> LLMResponse:
        start = time.perf_counter()
        for attempt in range(1, self.config.max_retries + 2):
            try:
                r = self._client.chat.completions.create(
                    model=self.config.model,
                    messages=messages,
                    temperature=sampling.temperature,
                    top_p=sampling.top_p,
                    max_tokens=self.config.max_tokens,
                    response_format=RESPONSE_FORMAT,
                    extra_body=self.config.extra_body,
                )
            except RETRYABLE:
                if attempt > self.config.max_retries:
                    raise
                time.sleep(2 ** (attempt - 1))  # 1 s, 2 s, ...
                continue
            return LLMResponse(
                content=r.choices[0].message.content or "",
                finish_reason=r.choices[0].finish_reason,
                input_tokens=r.usage.prompt_tokens if r.usage else 0,
                output_tokens=r.usage.completion_tokens if r.usage else 0,
                latency_s=time.perf_counter() - start,
                attempts=attempt,
            )
        raise AssertionError("unreachable")
