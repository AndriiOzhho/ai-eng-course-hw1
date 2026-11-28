"""Metrics for saved runs. Reads results/*.jsonl only, never calls an API.

    python -m src.metrics                     # latest full run of every model x prompt x sampling
    python -m src.metrics results/a.jsonl ... # exactly these runs
    python -m src.metrics --update-report     # ... and copy the fresh tables into REPORT.md

The metrics are printed and saved to results/metrics.md (overwritten on every call).
--update-report replaces the metric tables in REPORT.md with the ones from results/metrics.md
(matched by their header row), so the numbers in the report are never typed by hand.

Per run:
- field accuracy on the golden set: 8 scalar fields, strings compared ignoring case and extra
  spaces; a run that has no valid answer for an advert gets every field of it wrong;
- document accuracy: share of golden adverts with all 8 fields right;
- attributes (author and partner separately): micro precision / recall / F1 over sets of
  normalised phrases (lower case, hyphens and apostrophes deleted, other punctuation -> space);
- baseline: accuracy of always answering the most frequent golden value of each field
  (optimistic: the value is taken from the same golden set it is scored on);
- on all texts of the run: % valid answers, latency p50 / p95, cost per 1000 documents.
"""

import json
import re
import statistics
import sys
from collections import Counter
from datetime import datetime
from pathlib import Path

from src.data import SPLITS, load_documents, load_golden
from src.llm import ModelConfig, load_config

REPO_ROOT = Path(__file__).resolve().parent.parent
RESULTS_DIR = REPO_ROOT / "results"
REPORT_PATH = REPO_ROOT / "REPORT.md"
USABLE = ("valid", "repaired")  # statuses whose output is scored; failed / error count as wrong

# The configuration chosen for production in REPORT.md (section 8); marked with a star there.
PRODUCTION_CHOICE = ("gpt-4o-mini", "v3", "deterministic")

SCALAR_FIELDS = {
    "author_gender": lambda o: o["author_gender"],
    "author_age": lambda o: o["author_age"],
    "author_location": lambda o: o["author_location"],
    "relationship_goal": lambda o: o["relationship_goal"],
    "partner.gender": lambda o: o["partner_preferences"]["gender"],
    "partner.age_min": lambda o: o["partner_preferences"]["age_min"],
    "partner.age_max": lambda o: o["partner_preferences"]["age_max"],
    "partner.location": lambda o: o["partner_preferences"]["location"],
}
ATTRIBUTE_FIELDS = {
    "author_attributes": lambda o: o["author_attributes"],
    "partner_attributes": lambda o: o["partner_preferences"]["attributes"],
}


def norm_scalar(value):
    return " ".join(value.split()).lower() if isinstance(value, str) else value


def norm_attribute(phrase: str) -> str:
    phrase = re.sub(r"[-'’]", "", phrase.lower())  # clean-shaven = cleanshaven
    phrase = re.sub(r"[^\w\s]", " ", phrase)        # commas, dots, quotes, dashes -> space
    return " ".join(phrase.split())


def attribute_set(phrases: list[str]) -> set[str]:
    return {p for p in map(norm_attribute, phrases) if p}


def percentile(values: list[float], q: int) -> float | None:
    if not values:
        return None
    if len(values) == 1:
        return values[0]
    return statistics.quantiles(values, n=100, method="inclusive")[q - 1]


def load_run(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def latest_full_runs(results_dir: Path = RESULTS_DIR) -> list[Path]:
    """Latest run of every model x prompt x sampling that covers all texts (trial runs are skipped).
    File names start with a timestamp, so the last one in sorted order is the latest."""
    all_ids = {d.ad_id for split in SPLITS for d in load_documents(split)}
    latest = {}
    for path in sorted(results_dir.glob("*.jsonl")):
        records = load_run(path)
        if not records or {r["ad_id"] for r in records} != all_ids:
            continue
        r = records[0]
        latest[(r["model"], r["prompt_version"], r["sampling"])] = path
    return [latest[key] for key in sorted(latest)]


def evaluate(records: list[dict], golden: dict, models: dict[str, ModelConfig] | None = None) -> dict:
    by_id = {r["ad_id"]: r for r in records}
    first = records[0]

    # All texts of the run: validity, latency, cost (price from config.toml; unknown model -> n/a).
    latencies = [r["latency_s"] for r in records if r["latency_s"] is not None]
    config = (models if models is not None else load_config().models).get(first["model"])
    cost_per_1000 = None
    if config is not None:
        cost = sum(r["input_tokens"] * config.price_in_per_1m + r["output_tokens"] * config.price_out_per_1m
                   for r in records) / 1e6
        cost_per_1000 = cost / len(records) * 1000

    # Golden set: scalar fields, documents, attributes.
    correct = Counter()
    docs_all_right = 0
    attr_counts = {name: Counter() for name in ATTRIBUTE_FIELDS}
    missing = [ad_id for ad_id in golden if ad_id not in by_id]
    for ad_id, gold_ad in golden.items():
        gold = gold_ad.model_dump(mode="json")
        record = by_id.get(ad_id)
        pred = record["output"] if record and record["status"] in USABLE else None
        right = 0
        for name, get in SCALAR_FIELDS.items():
            if pred is not None and norm_scalar(get(pred)) == norm_scalar(get(gold)):
                correct[name] += 1
                right += 1
        docs_all_right += right == len(SCALAR_FIELDS)
        for name, get in ATTRIBUTE_FIELDS.items():
            g = attribute_set(get(gold))
            p = attribute_set(get(pred)) if pred is not None else set()
            attr_counts[name].update(tp=len(p & g), fp=len(p - g), fn=len(g - p))

    n = len(golden)
    attributes = {}
    for name, c in attr_counts.items():
        precision = c["tp"] / (c["tp"] + c["fp"]) if c["tp"] + c["fp"] else 0.0
        recall = c["tp"] / (c["tp"] + c["fn"]) if c["tp"] + c["fn"] else 0.0
        f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
        attributes[name] = {"precision": precision, "recall": recall, "f1": f1, **c}

    return {
        "run_id": first["run_id"], "model": first["model"], "prompt_version": first["prompt_version"],
        "prompt_sha": first["prompt_sha"], "sampling": first["sampling"],
        "n_docs": len(records),
        "valid_first": sum(r["status"] == "valid" for r in records) / len(records),
        "valid_final": sum(r["status"] in USABLE for r in records) / len(records),
        "statuses": dict(Counter(r["status"] for r in records)),
        "latency_p50": percentile(latencies, 50), "latency_p95": percentile(latencies, 95),
        "cost_per_1000": cost_per_1000,
        "field_accuracy": {name: correct[name] / n for name in SCALAR_FIELDS},
        "fields_overall": sum(correct.values()) / (n * len(SCALAR_FIELDS)),
        "doc_accuracy": docs_all_right / n,
        "attributes": attributes,
        "missing_golden": missing,
    }


def baseline(golden: dict) -> dict:
    """Most frequent golden value of every scalar field and the accuracy of always answering it."""
    result = {}
    for name, get in SCALAR_FIELDS.items():
        values = Counter(norm_scalar(get(ad.model_dump(mode="json"))) for ad in golden.values())
        value, count = values.most_common(1)[0]
        result[name] = {"value": value, "count": count, "accuracy": count / len(golden)}
    return result


def _pct(x: float | None) -> str:
    return "-" if x is None else f"{x:.0%}"


def print_run(m: dict, base: dict) -> None:
    cost = "n/a" if m["cost_per_1000"] is None else f"${m['cost_per_1000']:.3f} / 1000 docs"
    p50 = "-" if m["latency_p50"] is None else f"{m['latency_p50']:.2f}s"
    p95 = "-" if m["latency_p95"] is None else f"{m['latency_p95']:.2f}s"
    print(f"\nrun: {m['model']} | {m['prompt_version']} ({m['prompt_sha']}) | {m['sampling']}  ({m['run_id']})")
    print(f"  valid: first try {_pct(m['valid_first'])}, after repair {_pct(m['valid_final'])} of {m['n_docs']} "
          f"{m['statuses']} | latency p50 {p50} p95 {p95} | {cost}")
    if m["missing_golden"]:
        print(f"  WARNING: no answer for golden {m['missing_golden']} (counted as wrong)")
    print(f"  {'field (golden)':<22}{'model':>7}{'baseline':>10}  most frequent value")
    for name, acc in m["field_accuracy"].items():
        b = base[name]
        value = repr(b["value"]) if b["count"] > 1 else "(all values differ)"
        print(f"  {name:<22}{_pct(acc):>7}{_pct(b['accuracy']):>10}  {value}")
    print(f"  {'all 8 fields':<22}{_pct(m['fields_overall']):>7}")
    print(f"  {'document accuracy':<22}{_pct(m['doc_accuracy']):>7}")
    for name, a in m["attributes"].items():
        print(f"  {name:<22} P {a['precision']:.2f}  R {a['recall']:.2f}  F1 {a['f1']:.2f}"
              f"   (tp {a['tp']}, fp {a['fp']}, fn {a['fn']})")


def print_summary(rows: list[dict]) -> None:
    print("\nsummary")
    print(f"  {'model':<14}{'prompt':<8}{'sampling':<15}{'valid1':>7}{'valid':>6}{'fields':>8}{'docs':>6}"
          f"{'F1 auth':>9}{'F1 part':>9}{'p50':>7}{'p95':>7}{'$/1000':>9}")
    for m in rows:
        cost = "n/a" if m["cost_per_1000"] is None else f"{m['cost_per_1000']:.3f}"
        p50 = "-" if m["latency_p50"] is None else f"{m['latency_p50']:.1f}"
        p95 = "-" if m["latency_p95"] is None else f"{m['latency_p95']:.1f}"
        print(f"  {m['model']:<14}{m['prompt_version']:<8}{m['sampling']:<15}{_pct(m['valid_first']):>7}"
              f"{_pct(m['valid_final']):>6}"
              f"{_pct(m['fields_overall']):>8}{_pct(m['doc_accuracy']):>6}"
              f"{m['attributes']['author_attributes']['f1']:>9.2f}{m['attributes']['partner_attributes']['f1']:>9.2f}"
              f"{p50:>7}{p95:>7}{cost:>9}")


def _md_table(rows: list[dict], columns: list[tuple]) -> list[str]:
    """Markdown table: model / prompt / sampling + metric columns. Each column is
    (title, format(m) -> str, value(m) -> number or None, "max" | "min"); the best shown value
    of every column is bold (all ties), unless more than half of the rows share it - then
    bold would mark almost everything and tell nothing."""
    lines = ["| model | prompt | sampling | " + " | ".join(c[0] for c in columns) + " |",
             "|---|---|---|" + "---|" * len(columns)]
    best_shown = []
    for _, fmt, value, mode in columns:
        scored = [m for m in rows if value(m) is not None]
        best = (max if mode == "max" else min)(scored, key=value) if scored else None
        shown = fmt(best) if best is not None else None
        if shown is not None and sum(fmt(m) == shown for m in scored) > len(rows) / 2:
            shown = None
        best_shown.append(shown)
    for m in rows:
        cells = []
        for (_, fmt, value, _), best in zip(columns, best_shown):
            shown = fmt(m)
            cells.append(f"**{shown}**" if value(m) is not None and shown == best else shown)
        lines.append(f"| {m['model']} | {m['prompt_version']} | {m['sampling']} | " + " | ".join(cells) + " |")
    return lines


def _best_table(rows: list[dict], columns: list[tuple]) -> list[str]:
    """One line per metric: the best shown value and every configuration that reaches it.
    A model whose runs all share the best value is written once ("<model> (all N runs)")."""
    lines = ["| metric | best | configurations |", "|---|---|---|"]
    for title, fmt, value, mode in columns:
        scored = [m for m in rows if value(m) is not None]
        if not scored:
            continue
        shown = fmt((max if mode == "max" else min)(scored, key=value))
        winners = [m for m in scored if fmt(m) == shown]
        label = lambda m: f"{m['model']} · {m['prompt_version']} · {m['sampling']}"
        if len(winners) == len(rows):
            lines.append(f"| {title} | **{shown}** | all {len(rows)} runs |")
            continue
        if len(winners) > len(rows) / 2:  # shorter to name the few that miss it
            others = [label(m) for m in rows if m not in winners]
            lines.append(f"| {title} | **{shown}** | all except: " + "; ".join(others) + " |")
            continue
        names = []
        for model in dict.fromkeys(m["model"] for m in winners):
            model_rows = [m for m in rows if m["model"] == model]
            model_winners = [m for m in winners if m["model"] == model]
            if len(model_rows) > 1 and len(model_winners) == len(model_rows):
                names.append(f"{model} (all {len(model_rows)} runs)")
            else:
                names += [label(m) for m in model_winners]
        lines.append(f"| {title} | **{shown}** | " + "; ".join(names) + " |")
    return lines


def write_markdown(rows: list[dict], base: dict, path: Path) -> None:
    """Save the metrics as a Markdown file, so the numbers in REPORT.md can be checked against it."""
    def cost(m):
        return "n/a" if m["cost_per_1000"] is None else f"{m['cost_per_1000']:.3f}"

    def sec(x):
        return "-" if x is None else f"{x:.1f}"

    lines = [
        "# Metrics",
        "",
        f"Generated by `src/metrics.py` on {datetime.now().strftime('%Y-%m-%d %H:%M')} from the runs listed below "
        "(latest full run of every model x prompt x sampling, unless files were given explicitly). "
        "Do not edit by hand: re-run `python main.py --metrics-only`.",
        "",
        "Field accuracy and attributes: test golden set (20 adverts). Validity, latency, cost: all texts of the run.",
        "**Bold** — the best value in the column (all equal best values are bold; "
        "not marked when more than half of the rows share it).",
        "",
        "## Summary",
        "",
    ]

    def attr(m, who, key):
        return m["attributes"][who][key]

    summary = [
        ("valid 1st try", lambda m: _pct(m["valid_first"]), lambda m: m["valid_first"], "max"),
        ("valid after repair", lambda m: _pct(m["valid_final"]), lambda m: m["valid_final"], "max"),
        ("8 fields", lambda m: _pct(m["fields_overall"]), lambda m: m["fields_overall"], "max"),
        ("documents", lambda m: _pct(m["doc_accuracy"]), lambda m: m["doc_accuracy"], "max"),
        ("F1 author attr.", lambda m: f"{attr(m, 'author_attributes', 'f1'):.2f}",
         lambda m: attr(m, "author_attributes", "f1"), "max"),
        ("F1 partner attr.", lambda m: f"{attr(m, 'partner_attributes', 'f1'):.2f}",
         lambda m: attr(m, "partner_attributes", "f1"), "max"),
        ("p50, s", lambda m: sec(m["latency_p50"]), lambda m: m["latency_p50"], "min"),
        ("p95, s", lambda m: sec(m["latency_p95"]), lambda m: m["latency_p95"], "min"),
        ("$ / 1000 docs", cost, lambda m: m["cost_per_1000"], "min"),
    ]
    lines += _md_table(rows, summary)
    lines += ["", "## Best per metric", ""] + _best_table(rows, summary)

    fields = list(SCALAR_FIELDS)
    lines += ["", "## Field accuracy (golden)", ""]
    lines += _md_table(rows, [(f, lambda m, f=f: _pct(m["field_accuracy"][f]),
                               lambda m, f=f: m["field_accuracy"][f], "max") for f in fields])
    lines.append("| baseline (most frequent value) | | | "
                 + " | ".join(_pct(base[f]["accuracy"]) for f in fields) + " |")

    lines += ["", "## Attributes (golden, micro)", ""]
    attr_columns = []
    for who, label in (("author_attributes", "author"), ("partner_attributes", "partner")):
        for key, short in (("precision", "P"), ("recall", "R"), ("f1", "F1")):
            attr_columns.append((f"{label} {short}", lambda m, w=who, k=key: f"{attr(m, w, k):.2f}",
                                 lambda m, w=who, k=key: attr(m, w, k), "max"))
    lines += _md_table(rows, attr_columns)

    lines += ["", "## Runs", "", "| run_id | prompt_sha | statuses |", "|---|---|---|"]
    for m in rows:
        statuses = ", ".join(f"{k} {v}" for k, v in sorted(m["statuses"].items()))
        lines.append(f"| `{m['run_id']}` | `{m['prompt_sha']}` | {statuses} |")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")  # same bytes on every OS


def report(paths: list[Path] | None = None, save_to: Path | None = RESULTS_DIR / "metrics.md") -> list[dict]:
    """Print metrics for the given runs (default: latest full run of every combination)
    and save them to results/metrics.md."""
    paths = paths or latest_full_runs()
    if not paths:
        print("no full runs found in results/")
        return []
    golden = load_golden()
    models = load_config().models
    base = baseline(golden)
    rows = []
    for path in paths:
        m = evaluate(load_run(path), golden, models)
        print_run(m, base)
        rows.append(m)
    print_summary(rows)
    if save_to is not None:
        write_markdown(rows, base, save_to)
        print(f"\n-> {save_to.relative_to(RESULTS_DIR.parent).as_posix() if save_to.is_relative_to(RESULTS_DIR.parent) else save_to}")
    return rows


def _md_tables(lines: list[str]) -> dict[tuple, tuple[int, int]]:
    """{key: (first line, line after the table)} for every Markdown table in lines.
    key = first four header cells + number of columns, so tables are matched by their header."""
    found, i = {}, 0
    while i < len(lines):
        if lines[i].startswith("|") and i + 1 < len(lines) and lines[i + 1].startswith("|---"):
            j = i
            while j < len(lines) and lines[j].startswith("|"):
                j += 1
            cells = [c.strip() for c in lines[i].strip("|").split("|")]
            found[(tuple(cells[:4]), len(cells))] = (i, j)
            i = j
        else:
            i += 1
    return found


def update_report(report_path: Path = REPORT_PATH, metrics_path: Path = RESULTS_DIR / "metrics.md") -> None:
    """Copy the metric tables from metrics.md into REPORT.md: tables with the same header are
    replaced; the "Best per metric" table is inserted after the summary table if missing;
    the production row of the summary table gets a star."""
    metrics = metrics_path.read_text(encoding="utf-8").splitlines()
    report = report_path.read_text(encoding="utf-8").splitlines()
    source, target = _md_tables(metrics), _md_tables(report)

    replaced = 0
    for key, (start, end) in sorted(target.items(), key=lambda kv: -kv[1][0]):  # bottom-up: indices stay valid
        if key in source:
            s, e = source[key]
            report[start:end] = metrics[s:e]
            replaced += 1

    best_key = next((k for k in source if k[0][:1] == ("metric",)), None)
    if best_key is not None and best_key not in target:
        summary = next((v for k, v in _md_tables(report).items() if k[0][3:4] == ("valid 1st try",)), None)
        if summary is not None:
            s, e = source[best_key]
            report[summary[1]:summary[1]] = ["", "**Найкраще значення кожного показника:**", ""] + metrics[s:e]
            replaced += 1

    model, prompt, sampling = PRODUCTION_CHOICE
    plain, starred = f"| {model} | {prompt} | {sampling} |", f"| {model} ★ | {prompt} | {sampling} |"
    summary = next((v for k, v in _md_tables(report).items() if k[0][3:4] == ("valid 1st try",)), None)
    if summary is not None:
        for i in range(*summary):
            if report[i].startswith(plain):
                report[i] = starred + report[i][len(plain):]

    report_path.write_text("\n".join(report) + "\n", encoding="utf-8", newline="\n")
    print(f"-> {report_path.name}: {replaced} tables updated from {metrics_path.name}")


if __name__ == "__main__":
    args = sys.argv[1:]
    update = "--update-report" in args
    report([Path(a) for a in args if a != "--update-report"])
    if update:
        update_report()
