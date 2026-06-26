"""Layer 2 — orchestrator (Tier 3: direct ATE forecast).

For each of the 16 interventions the model directly forecasts the average
treatment effect (vs. the neutral control) on all 13 outcomes; we ensemble K runs
per call and collapse them to ``ate`` + a 95% interval (``outcomes.aggregate_ate``,
unbounded — no scale clip, no min-width floor). One prediction file comes out:
16 interventions x 13 outcomes = 208 rows, **no control row** (the ATE is already
the contrast against control). The full model JSON is logged verbatim (I.2) before
aggregation.

Shared infrastructure (backend construction, the retry-once batch runner, CSV
writer, repo root) is reused verbatim from ``generate_t2`` — Tier 3 only differs in
the cell set (interventions, no control), the adapter, and the aggregator.

Run inside the Apptainer container on DAIS:
    PYTHONPATH=src python3 -m silicon_sampling.generate_t3 \
        --model llama33-70b \
        --out predictions/vkriegmair_T3_primary_v1.csv

Off-cluster smoke test (no GPU, schema-valid mock numbers — NOT a real submission):
    PYTHONPATH=src python3 -m silicon_sampling.generate_t3 --dry-run --runs 4 \
        --limit 2 --out /tmp/t3.csv
"""

import argparse
import json
import os

from . import adapter_t3, generate_t2, outcomes, registry, stimuli

COLS = ["condition", "outcome", "ate", "pi_lower", "pi_upper"]


def _interventions():
    """The 16 intervention conditions — NO control row (ATEs are vs control)."""
    return list(stimuli.INTERVENTION_TITLES)


def _cell(values_per_run, outcome):
    """Aggregate one outcome's run-ATEs across the valid runs of a cell."""
    vals = [v[outcome] for v in values_per_run if v.get(outcome) is not None]
    return outcomes.aggregate_ate(vals)


def run(args):
    root = generate_t2._repo_root()
    stim = stimuli.load_all(os.path.join(root, "survey"))
    conditions = _interventions()
    if args.limit:
        conditions = conditions[:args.limit]

    os.makedirs(os.path.dirname(os.path.abspath(args.out)) or ".", exist_ok=True)
    raw_log = args.raw_log or os.path.join(root, "outputs", "raw_responses_t3.jsonl")
    os.makedirs(os.path.dirname(raw_log), exist_ok=True)

    backend, model_label = generate_t2.build_backend(args)
    raw_records = []   # (meta-dict, [raw texts]) for the verbatim I.2 log
    missing = []

    # --- ATE forecasts: one batch (one schema) --------------------------------
    print("ATE forecasts: {} interventions x {} runs".format(len(conditions), args.runs))
    convs = [adapter_t3.build_messages(c, stim) for c in conditions]
    raw = []
    valid = generate_t2._run_batch(
        backend, convs, adapter_t3.build_schema(),
        adapter_t3.parse, args, raw)
    for c, texts in zip(conditions, raw):
        raw_records.append(({"kind": "ate", "condition": c}, texts))

    rows = []
    for c, runs in zip(conditions, valid):
        for label in outcomes.OUTCOME_LABELS:
            agg = _cell(runs, label) if runs else None
            if agg is None:
                missing.append("{}/{}".format(c, label))
                continue
            ate, lo, hi = agg
            rows.append([c, label, ate, lo, hi])

    # --- raw verbatim log (I.2) -----------------------------------------------
    with open(raw_log, "w", encoding="utf-8") as fh:
        for meta, texts in raw_records:
            fh.write(json.dumps({**meta, "model": model_label, "runs": texts},
                                ensure_ascii=False) + "\n")

    # --- write the single prediction file -------------------------------------
    generate_t2._write_csv(args.out, COLS, rows)

    print("wrote {} rows -> {}".format(len(rows), args.out))
    print("raw responses logged -> {}".format(raw_log))
    if missing:
        print("WARNING: {} cell(s) had no valid estimate:".format(len(missing)))
        for m in missing[:20]:
            print("  ", m)


def build_arg_parser():
    ap = argparse.ArgumentParser(description="Generate Tier-3 direct ATE forecasts.")
    ap.add_argument("--model", default=registry.DEFAULT_MODEL,
                    help="model key (registry.py) for the vLLM backend")
    ap.add_argument("--backend", choices=["vllm", "ollama", "mock"], default="vllm",
                    help="vllm = production (DAIS); ollama = local test; mock = no model")
    ap.add_argument("--model-name", default=None,
                    help="backend model tag for ollama (default llama3.1:8b)")
    ap.add_argument("--out", required=True, help="ATE prediction CSV path")
    ap.add_argument("--raw-log", default=None,
                    help="verbatim JSONL log path (default outputs/raw_responses_t3.jsonl)")
    ap.add_argument("--runs", type=int, default=30, help="ensemble runs per cell (K)")
    ap.add_argument("--temperature", type=float, default=0.9)
    ap.add_argument("--top-p", type=float, default=1.0)
    ap.add_argument("--max-tokens", type=int, default=2048,
                    help="one call returns 13 ATEs + a short reasoning field")
    ap.add_argument("--seed", type=int, default=20260625)
    ap.add_argument("--limit", type=int, default=0,
                    help="cap interventions (smoke test); 0 = all 16")
    ap.add_argument("--dry-run", action="store_true",
                    help="use the dependency-free mock backend (TEST ONLY)")
    return ap


def main(argv=None):
    run(build_arg_parser().parse_args(argv))


if __name__ == "__main__":
    main()
