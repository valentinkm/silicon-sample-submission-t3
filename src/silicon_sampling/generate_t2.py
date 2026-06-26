"""Layer 2 — orchestrator (Tier 2: group-level reasoning).

For each cell the model estimates a population mean; we ensemble K runs per call
and collapse them to ``mean`` + a 95% interval (``outcomes.aggregate``). Two
prediction files come out: main cells (condition x outcome) and moderator cells
(condition x moderator x level x outcome). The full model JSON is logged verbatim
(I.2) before aggregation.

Run inside the Apptainer container on DAIS:
    PYTHONPATH=src python3 -m silicon_sampling.generate_t2 \
        --model llama33-70b \
        --out-main      predictions/vkriegmair_T2_primary_v1_cells_main.csv \
        --out-moderator predictions/vkriegmair_T2_primary_v1_cells_moderator.csv

Off-cluster smoke test (no GPU, schema-valid mock numbers — NOT a real submission):
    PYTHONPATH=src python3 -m silicon_sampling.generate_t2 --dry-run --runs 4 \
        --out-main /tmp/t2_main.csv --out-moderator /tmp/t2_mod.csv
"""

import argparse
import csv
import json
import os

from . import adapter_t2, outcomes, registry, stimuli

MAIN_COLS = ["condition", "outcome", "mean", "pi_lower", "pi_upper"]
MOD_COLS = ["condition", "moderator", "moderator_level",
            "outcome", "mean", "pi_lower", "pi_upper"]


def _repo_root():
    return os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))


def _conditions():
    return ["control"] + list(stimuli.INTERVENTION_TITLES)


def build_backend(args):
    """Construct the backend (mirrors generate.py)."""
    kind = "mock" if args.dry_run else args.backend
    if kind == "mock":
        from .backend import MockBackend
        print("backend: MOCK (schema-valid random numbers — NOT a real submission)")
        return MockBackend(), "mock"
    if kind == "ollama":
        from .backend import OllamaBackend
        label = args.model_name or "llama3.1:8b"
        print("backend: Ollama {} (local test — NOT the production model)".format(label))
        return OllamaBackend(model_name=label), label
    cfg = registry.resolve(args.model)
    from .backend import OfflineVLLMBackend
    tp = int(os.environ.get("TENSOR_PARALLEL_SIZE", "1"))
    backend = OfflineVLLMBackend(
        model_path=cfg["hf_id"], tensor_parallel_size=tp,
        max_model_len=cfg["max_model_len"],
        quantization=cfg["quantization"] if tp == 1 else None)
    print("backend: vLLM {} (TP={}, {})".format(cfg["hf_id"], tp, cfg["quantization"]))
    return backend, cfg["hf_id"]


def _run_batch(backend, convs, schema, parse_fn, args, raw_sink):
    """Run one schema-homogeneous batch with a single retry for failed calls.

    A call is "failed" if no draw parses to a usable structure. Returns, per
    conversation, the list of valid parsed-value objects (drops unparseable
    draws), and appends verbatim raw texts to ``raw_sink`` (parallel to convs).
    """
    def draws_for(texts):
        parsed = [parse_fn(t) for t in texts]
        return [v for v, _ in parsed if v is not None]

    raw = backend.chat_batch(
        convs, schema=schema, temperature=args.temperature, top_p=args.top_p,
        max_tokens=args.max_tokens, n=args.runs, seed=args.seed)
    valid = [draws_for(texts) for texts in raw]

    retry_idx = [i for i, v in enumerate(valid) if not v]
    if retry_idx:
        print("  retrying {} call(s) with a new seed".format(len(retry_idx)))
        rraw = backend.chat_batch(
            [convs[i] for i in retry_idx], schema=schema,
            temperature=args.temperature, top_p=args.top_p,
            max_tokens=args.max_tokens, n=args.runs, seed=(args.seed or 0) + 1)
        for j, i in enumerate(retry_idx):
            raw[i] = rraw[j]
            valid[i] = draws_for(rraw[j])

    raw_sink.extend(raw)
    return valid


def _cell(values_per_run, outcome):
    """Aggregate one outcome across the valid runs of a cell."""
    lo, hi = outcomes.BOUNDS[outcome]
    vals = [v[outcome] for v in values_per_run if v.get(outcome) is not None]
    return outcomes.aggregate(vals, lo, hi)


def run(args):
    root = _repo_root()
    stim = stimuli.load_all(os.path.join(root, "survey"))
    conditions = _conditions()
    if args.limit:
        conditions = conditions[:args.limit]

    for path in (args.out_main, args.out_moderator):
        os.makedirs(os.path.dirname(os.path.abspath(path)) or ".", exist_ok=True)
    raw_log = args.raw_log or os.path.join(root, "outputs", "raw_responses_t2.jsonl")
    os.makedirs(os.path.dirname(raw_log), exist_ok=True)

    backend, model_label = build_backend(args)
    raw_records = []   # (meta-dict, [raw texts]) for the verbatim I.2 log
    missing = []

    # --- main cells: one batch (one schema) -----------------------------------
    print("main cells: {} conditions x {} runs".format(len(conditions), args.runs))
    main_convs = [adapter_t2.build_messages_main(c, stim) for c in conditions]
    main_raw = []
    main_valid = _run_batch(
        backend, main_convs, adapter_t2.build_schema_main(),
        adapter_t2.parse_main, args, main_raw)
    for c, texts in zip(conditions, main_raw):
        raw_records.append(({"kind": "main", "condition": c}, texts))

    main_rows = []
    for c, runs in zip(conditions, main_valid):
        for label in outcomes.OUTCOME_LABELS:
            agg = _cell(runs, label) if runs else None
            if agg is None:
                missing.append("main/{}/{}".format(c, label))
                continue
            mean, lo, hi = agg
            main_rows.append([c, label, mean, lo, hi])

    # --- moderator cells: one batch per moderator (schema varies by levels) ----
    mod_rows = []
    for mod, levels in outcomes.MODERATORS.items():
        print("moderator '{}': {} conditions x {} levels x {} runs".format(
            mod, len(conditions), len(levels), args.runs))
        convs = [adapter_t2.build_messages_moderator(c, mod, stim) for c in conditions]
        schema = adapter_t2.build_schema_moderator(levels)
        parse_fn = (lambda lv: lambda t: adapter_t2.parse_moderator(t, lv))(levels)
        m_raw = []
        valid = _run_batch(backend, convs, schema, parse_fn, args, m_raw)
        for c, texts in zip(conditions, m_raw):
            raw_records.append(({"kind": "moderator", "condition": c,
                                 "moderator": mod}, texts))
        for c, runs in zip(conditions, valid):
            for lvl in levels:
                lvl_runs = [v[lvl] for v in runs if isinstance(v.get(lvl), dict)]
                for label in outcomes.OUTCOME_LABELS:
                    agg = _cell(lvl_runs, label) if lvl_runs else None
                    if agg is None:
                        missing.append("mod/{}/{}/{}/{}".format(c, mod, lvl, label))
                        continue
                    mean, lo, hi = agg
                    mod_rows.append([c, mod, lvl, label, mean, lo, hi])

    # --- raw verbatim log (I.2) -----------------------------------------------
    with open(raw_log, "w", encoding="utf-8") as fh:
        for meta, texts in raw_records:
            fh.write(json.dumps({**meta, "model": model_label, "runs": texts},
                                ensure_ascii=False) + "\n")

    # --- write the two prediction files ---------------------------------------
    _write_csv(args.out_main, MAIN_COLS, main_rows)
    _write_csv(args.out_moderator, MOD_COLS, mod_rows)

    print("wrote {} main rows  -> {}".format(len(main_rows), args.out_main))
    print("wrote {} moderator rows -> {}".format(len(mod_rows), args.out_moderator))
    print("raw responses logged -> {}".format(raw_log))
    if missing:
        print("WARNING: {} cell(s) had no valid estimate:".format(len(missing)))
        for m in missing[:20]:
            print("  ", m)


def _write_csv(path, header, rows):
    with open(path, "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(header)
        w.writerows(rows)


def build_arg_parser():
    ap = argparse.ArgumentParser(description="Generate Tier-2 group-level cell estimates.")
    ap.add_argument("--model", default=registry.DEFAULT_MODEL,
                    help="model key (registry.py) for the vLLM backend")
    ap.add_argument("--backend", choices=["vllm", "ollama", "mock"], default="vllm",
                    help="vllm = production (DAIS); ollama = local test; mock = no model")
    ap.add_argument("--model-name", default=None,
                    help="backend model tag for ollama (default llama3.1:8b)")
    ap.add_argument("--out-main", required=True, help="main cell CSV path")
    ap.add_argument("--out-moderator", required=True, help="moderator cell CSV path")
    ap.add_argument("--raw-log", default=None,
                    help="verbatim JSONL log path (default outputs/raw_responses_t2.jsonl)")
    ap.add_argument("--runs", type=int, default=30, help="ensemble runs per cell (K)")
    ap.add_argument("--temperature", type=float, default=0.9)
    ap.add_argument("--top-p", type=float, default=1.0)
    ap.add_argument("--max-tokens", type=int, default=4096,
                    help="larger than Tier 1: moderator calls return many numbers")
    ap.add_argument("--seed", type=int, default=20260625)
    ap.add_argument("--limit", type=int, default=0,
                    help="cap conditions (smoke test); 0 = all 17")
    ap.add_argument("--dry-run", action="store_true",
                    help="use the dependency-free mock backend (TEST ONLY)")
    return ap


def main(argv=None):
    run(build_arg_parser().parse_args(argv))


if __name__ == "__main__":
    main()
