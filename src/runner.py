"""Runs one experiment (model x prompt version x sampling) over a list of documents and
writes one JSON line per advert to results/<run_id>.jsonl.

Status of a result:
- valid    - the first answer passed the AdExtraction schema;
- repaired - the first answer did not pass (broken JSON, schema error or cut off), the model was
             shown its answer and the error once, and the corrected answer passed;
- failed   - the corrected answer did not pass either (or the repair request itself failed);
- error    - no answer at all: the API failed even after retries, there is nothing to repair.
For repaired / failed, first_raw_content and first_error keep the first answer and its error.
Latency, tokens and attempts are summed over both requests. One bad advert never stops the run.

"invalid" in runs made before the repair loop (2026-11-28, gpt-4o-mini v1-v3) never occurred:
all those answers were valid on the first try.
"""

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

import openai
from pydantic import ValidationError

from src.data import NORMALIZE_VERSION, Document
from src.llm import LLMClient, LLMResponse, ModelConfig, Sampling, build_messages
from src.schema import AdExtraction

REPO_ROOT = Path(__file__).resolve().parent.parent
PROMPTS_DIR = REPO_ROOT / "prompts"
RESULTS_DIR = REPO_ROOT / "results"


def load_prompt(version: str) -> tuple[str, str]:
    """Prompt text and a short sha256 of it, so an edited prompt file is visible in the log.

    Line endings are normalised to "\\n" first: git may check the same file out with "\\r\\n"
    (Windows) or "\\n" (Linux / macOS), and the model and the hash must not depend on that.
    """
    raw = (PROMPTS_DIR / version / "system.txt").read_bytes().decode("utf-8")
    text = raw.replace("\r\n", "\n").replace("\r", "\n")
    return text, hashlib.sha256(text.encode("utf-8")).hexdigest()[:8]


def make_run_id(config: ModelConfig, prompt_version: str, sampling: Sampling) -> str:
    stamp = datetime.now().strftime("%Y_%m_%d_%H_%M_%S")  # local time, readable in file names
    return f"{stamp}_{config.name}_{prompt_version}_{sampling.name}"


# The single repair message (same for every prompt version; part of the pipeline, not of prompts/).
REPAIR_INSTRUCTION = "Your JSON failed validation: {error}. Return the corrected JSON for the same advertisement."
CUT_OFF_INSTRUCTION = ("Your answer was cut off before the JSON was complete. "
                       "Return the complete JSON for the same advertisement, keep it short.")
CUT_OFF_ERROR = "answer cut off by max_tokens (finish_reason=length)"


def check_answer(r: LLMResponse) -> tuple[AdExtraction | None, str | None]:
    """The parsed answer, or None and a short description of what is wrong."""
    if r.finish_reason == "length":
        return None, CUT_OFF_ERROR
    try:
        return AdExtraction.model_validate_json(r.content), None
    except ValidationError as e:
        return None, "; ".join(f"{'.'.join(map(str, err['loc'])) or 'root'}: {err['msg']}" for err in e.errors())


def extract_one(client: LLMClient, system_prompt: str, doc: Document, sampling: Sampling) -> dict:
    """Ask the model about one advert, repair once if needed, classify. Never raises on API errors."""
    messages = build_messages(system_prompt, doc.text)
    totals = {"attempts": 0, "latency_s": 0.0, "input_tokens": 0, "output_tokens": 0}

    def call(msgs: list[dict]) -> LLMResponse:
        r = client.complete(msgs, sampling)
        totals["attempts"] += r.attempts
        totals["latency_s"] += r.latency_s
        totals["input_tokens"] += r.input_tokens
        totals["output_tokens"] += r.output_tokens
        return r

    def result(status: str, r: LLMResponse | None, ad: AdExtraction | None, error: str | None,
               first: LLMResponse | None = None, first_error: str | None = None) -> dict:
        return {
            "status": status, "error": error,
            "output": ad.model_dump(mode="json") if ad else None,
            "raw_content": r.content if r else None,
            "first_raw_content": first.content if first else None, "first_error": first_error,
            "finish_reason": r.finish_reason if r else None,
            "attempts": totals["attempts"], "latency_s": round(totals["latency_s"], 3),
            "input_tokens": totals["input_tokens"], "output_tokens": totals["output_tokens"],
        }

    try:
        first = call(messages)
    except openai.OpenAIError as e:
        return {**result("error", None, None, f"{type(e).__name__}: {e}"), "attempts": None, "latency_s": None}

    ad, error = check_answer(first)
    if ad is not None:
        return result("valid", first, ad, None)

    # One repair attempt: the model sees its own answer and what is wrong with it.
    instruction = CUT_OFF_INSTRUCTION if error == CUT_OFF_ERROR else REPAIR_INSTRUCTION.format(error=error)
    repair_messages = messages + [{"role": "assistant", "content": first.content},
                                  {"role": "user", "content": instruction}]
    try:
        second = call(repair_messages)
    except openai.OpenAIError as e:
        return result("failed", None, None, f"repair request failed: {type(e).__name__}: {e}", first, error)

    ad, second_error = check_answer(second)
    if ad is not None:
        return result("repaired", second, ad, None, first, error)
    return result("failed", second, None, second_error, first, error)


def run_experiment(docs: list[Document], client: LLMClient, prompt_version: str,
                   sampling: Sampling, results_dir: Path = RESULTS_DIR) -> Path:
    config = client.config
    system_prompt, prompt_sha = load_prompt(prompt_version)
    run_id = make_run_id(config, prompt_version, sampling)
    results_dir.mkdir(parents=True, exist_ok=True)
    out_path = results_dir / f"{run_id}.jsonl"
    if out_path.exists():
        raise SystemExit(f"{out_path} already exists")

    print(f"{config.name} | prompt {prompt_version} ({prompt_sha}) | {sampling.name} | {len(docs)} docs")
    counts = {"valid": 0, "repaired": 0, "failed": 0, "error": 0}
    tokens_in = tokens_out = 0
    with out_path.open("w", encoding="utf-8", newline="\n") as f:  # same bytes on every OS
        for doc in docs:
            res = extract_one(client, system_prompt, doc, sampling)
            record = {
                "run_id": run_id,
                "ts": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                "ad_id": doc.ad_id, "split": doc.split,
                "model": config.name, "model_id": config.model,
                "prompt_version": prompt_version, "prompt_sha": prompt_sha,
                "sampling": sampling.name, "temperature": sampling.temperature, "top_p": sampling.top_p,
                "normalize_version": NORMALIZE_VERSION,
                "status": res["status"], "error": res["error"],
                "output": res["output"], "raw_content": res["raw_content"],
                "first_raw_content": res["first_raw_content"], "first_error": res["first_error"],
                "finish_reason": res["finish_reason"], "attempts": res["attempts"],
                "latency_s": res["latency_s"],
                "input_tokens": res["input_tokens"], "output_tokens": res["output_tokens"],
            }
            f.write(json.dumps(record, ensure_ascii=False) + "\n")
            f.flush()  # a crash mid-run keeps everything written so far

            counts[res["status"]] += 1
            tokens_in += res["input_tokens"]
            tokens_out += res["output_tokens"]
            latency = f"{res['latency_s']:.1f}s" if res["latency_s"] is not None else "-"
            line = f"{doc.ad_id:<14} {doc.split:<5} {res['status']:<8} {latency:>6}"
            if res["first_error"]:
                line += f"  first: {res['first_error'][:70]}"
            if res["error"]:
                line += f"  {res['error'][:90]}"
            print(line)

    cost = tokens_in * config.price_in_per_1m / 1e6 + tokens_out * config.price_out_per_1m / 1e6
    print(f"\nvalid {counts['valid']}/{len(docs)} | repaired {counts['repaired']} | failed {counts['failed']} | "
          f"error {counts['error']} | tokens {tokens_in:,} / {tokens_out:,} | ~ ${cost:.4f}")
    shown = out_path.relative_to(REPO_ROOT) if out_path.is_relative_to(REPO_ROOT) else out_path
    print(f"-> {shown.as_posix()}")
    return out_path
