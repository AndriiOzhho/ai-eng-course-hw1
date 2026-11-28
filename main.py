"""Structured extraction from 1920-1921 dating adverts (The Link).

One command runs the whole experiment from config.toml (every model x prompt x sampling over
all texts), saves each run to results/ and prints the metrics:

    python main.py

Options narrow it down (each can be repeated):
    --model llama3.2-3b     --prompt v3     --sampling creative
    --split dev             --limit 3       (quick checks; such runs are not used for metrics)
    --skip-done             skip combinations that already have a full run in results/
    --metrics-only          no requests, only metrics of the saved runs
"""

import argparse

from src.data import SPLITS, load_documents
from src.llm import LLMClient, load_config
from src.metrics import latest_full_runs, load_run, report
from src.runner import run_experiment


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--model", action="append", help="model name from config.toml (default: [run] models)")
    parser.add_argument("--prompt", action="append", help="prompt version from prompts/ (default: [run] prompts)")
    parser.add_argument("--sampling", action="append", help="sampling name from config.toml (default: [run] samplings)")
    parser.add_argument("--split", choices=[*SPLITS, "all"], default="all", help="which texts to run (default: all)")
    parser.add_argument("--limit", type=int, help="run only the first N texts")
    parser.add_argument("--skip-done", action="store_true", help="skip combinations that already have a full run")
    parser.add_argument("--metrics-only", action="store_true", help="only print metrics of saved runs")
    args = parser.parse_args()

    config = load_config()
    if not args.metrics_only:
        model_names = args.model or config.run_models
        prompts = args.prompt or config.run_prompts
        sampling_names = args.sampling or config.run_samplings
        for name in model_names:
            if name not in config.models:
                raise SystemExit(f"unknown model {name!r}; defined in config.toml: {list(config.models)}")
        for name in sampling_names:
            if name not in config.samplings:
                raise SystemExit(f"unknown sampling {name!r}; defined in config.toml: {list(config.samplings)}")

        splits = SPLITS if args.split == "all" else (args.split,)
        docs = [doc for split in splits for doc in load_documents(split)]
        if args.limit is not None:
            docs = docs[:args.limit]

        done = set()
        if args.skip_done:
            for path in latest_full_runs():
                r = load_run(path)[0]
                done.add((r["model"], r["prompt_version"], r["sampling"]))

        for model_name in model_names:
            todo = [(p, s) for p in prompts for s in sampling_names if (model_name, p, s) not in done]
            if not todo:
                print(f"\n{model_name}: all requested combinations already done, skipped")
                continue
            client = LLMClient(config.models[model_name])
            client.check_reachable()
            for prompt_version, sampling_name in todo:
                print()
                run_experiment(docs, client, prompt_version, config.samplings[sampling_name])

    print("\n=== metrics: latest full run of every model x prompt x sampling ===")
    report()


if __name__ == "__main__":
    main()
