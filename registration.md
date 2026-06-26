# Silicon Sample Benchmark — method registration form

This form covers **one entry: Tier 3, `primary`** (`team_id = vkriegmair`; one repo / one Zenodo
release). The Tier-1 and Tier-2 entries are separate repos with their own copies of this form. Items
marked **★** are disclosed **fully publicly**. Items not applicable to this approach are marked `N/A`.
`[…]` placeholders are run-time facts to be completed from the generation run before the deposit. This
document is self-contained: where it cites code it links the exact file in `src/silicon_sampling/` that
implements the choice.

---

## 0 · Approach identity and output

- **0.1 Team ★** — Valentin Kriegmair (sole team member), Max Planck Institute for Human Development,
  Berlin. Corresponding contact: kriegmair@mpib-berlin.mpg.de.
- **0.2 Plain-language summary ★** — We forecast each intervention's effect **directly**, without
  simulating respondents or estimating cell means. For each of the 16 intervention messages we ask an
  open-weight language model to reason about the U.S.-adult population and forecast the **average
  treatment effect (ATE)** on each outcome — the treatment-group average minus the control-group
  average, in native units. We repeat each forecast as an ensemble and report, per outcome, the mean ATE
  plus a 95% interval expressing our uncertainty about that ATE.
- **0.3 Submission tier & approach family ★** — Tier 3 (direct effect forecast).
  Family: direct effect forecast; single open-weight model; ensemble; zero-shot (no fine-tuning, no
  in-context outcome data).
- **0.4 Pipeline diagram** — (1) build each intervention's group-facing stimulus and the neutral control
  reference (`stimuli.py`, `adapter_t2.condition_stimulus` / `adapter_t2.CONTROL_FRAMING`) → (2) one LLM
  call per intervention directly forecasting the ATE of each outcome vs. control, constrained-JSON output
  (`adapter_t3.py`, `backend.py`) → (3) ensemble **K = 30** completions per call (`generate_t3.py`) →
  (4) aggregate the K run-ATEs into `ate` + a 95% interval (`outcomes.aggregate_ate`) → (5) write the
  single ATE CSV → `make manifest`.
- **0.5 Coverage ★** — Full coverage. **208 ATE rows** (16 interventions × 13 outcomes), **no control
  row** — the ATE is already the contrast against control. All 16 interventions; all 13 preregistered
  outcomes. No declared subset.

## A · Scope of LLM use

- **A.1 Purpose** — the LLM is used at a single stage: forecasting each intervention's ATE per outcome.
  Cell enumeration, ensembling, and aggregation are deterministic (non-LLM).
- **A.2 Degree of automation ★** — fully automated; no human in the loop at prediction time. No
  exceptions.

## B · Model / system details (once per model)

- **B.1 Model name(s)** — `meta-llama/Llama-3.3-70B-Instruct` (Meta; 70B dense; released Dec 2024;
  https://huggingface.co/meta-llama/Llama-3.3-70B-Instruct). Resolved from the key `llama33-70b` in
  `src/silicon_sampling/registry.py`. Same model as the Tier-1 and Tier-2 entries.
- **B.2 Access & context mode** — local, self-hosted; **offline in-process vLLM** (not an HTTP server;
  `src/silicon_sampling/backend.py`) on the DAIS GPU cluster (MPCDF); single NVIDIA H200, FP8. Stateless
  single-turn chat per intervention (no carry-over across calls). Exact call date: 2026-06-26
  (generation run; SLURM job 304801 on DAIS, 18:20–18:25).
- **B.3 Configuration** — temperature 0.9; top_p 1.0; no frequency/presence penalties; stop sequences
  none (structured decoding bounds the output); `max_tokens` = 2048 (one call returns 13 ATEs + a short
  reasoning field); seed fixed = 20260625 (`--seed` default in `generate_t3.py`); reasoning effort N/A
  (standard instruct model, native thinking disabled); **completions per intervention: K = 30** (the
  ensemble; see B.7, D.1). K is a method parameter, **not** a reported quantity — it appears nowhere in
  the prediction file.
- **B.4 Customization** — none: no fine-tuning, no RAG, no prompt optimization against outcome data, no
  tool use, no web search, no agentic scaffold. Constrained decoding (guided JSON via XGrammar) enforces
  the response schema. (Cross-ref F.)
- **B.5 Persistent memory** — none; each intervention is an independent stateless call.
- **B.6 Inference stack** — vLLM `0.19.1` in the `vllm/vllm-openai` Apptainer container (apptainer
  1.4.1); FP8 quantization; NVIDIA H200 (141 GB); tensor-parallel size 1. Launch script:
  `src/silicon_sampling/slurm/submit_t3.sbatch`.
- **B.7 Ensembles** — **K = 30 completions per intervention**, aggregated to one ATE + interval per
  outcome (D). The ensemble is over **direct effect forecasts** (each completion is one estimate of the
  *average treatment effect*, not a simulated person or a cell mean), which is what makes this a
  distinct Tier-3 method. MC ensembling is essential here: single direct forecasts are too noisy (the
  literature finds direct forecasting matches simulation on accuracy *only* with ensembling). The Tier-1
  entry uses a single completion per respondent; the Tier-2 entry ensembles K = 30 group-mean estimates.

## C · Prompts

- **C.1 Exact prompts** — verbatim prompt templates deposited with the code (`code_repository` in
  `metadata.json`). Finalized in `src/silicon_sampling/adapter_t3.py`: `SYSTEM_PROMPT` +
  `build_messages()`; the outcome battery and the guided-JSON schema are built from `outcomes.py` (single
  source for the 13 outcomes, their scales, and descriptions). Pre-specified from the study materials;
  **not** iteratively tuned against any outcome data.
- **C.2 System-wide instructions** — a system message (`adapter_t3.SYSTEM_PROMPT`) framing the model as a
  survey methodologist forecasting a randomized experiment: a control group reads a neutral filler
  passage, a treatment group reads one message, and the model forecasts the treatment-minus-control
  average per outcome, reasoning about the population as a whole and explicitly **not** simulating
  individuals. It states that effects may be positive, negative, or near zero. Exact text deposited with
  the code.
- **C.3 Prompt-design rationale** — three deliberate choices, all in `adapter_t3.py`: (a) an **analytical
  leading `reasoning` field** generated before the numbers — chain-of-thought helps deliberative
  forecasting (the opposite of the Tier-1 brief in-character immersion). (b) The outcome battery
  (labels + descriptions) and the response schema are **derived from `outcomes.py`** — the single source
  of truth shared with Tiers 1–2 — so wording and scales cannot drift; each outcome's bracket states its
  native scale (0–100 points; dollars 0–10; a 0–1 proportion for `newsletter_signup`, with a units
  conversion to percentage points) and frames the asked quantity as the **change versus control, not the
  level**. The prompt deliberately carries **no effect-magnitude prior** (no statement that effects are
  typically small, no worked effect-size example): such anchors are uncalibrated under blinding and would
  bias the scored ATE magnitude, so the only numeric example is the proportion-scale units conversion.
  The system prompt states only that the effect may be positive, negative, or near zero (sign-neutral),
  matching the Tier-2 prompt's neutrality. (c) **Constrained structured output** (guided JSON) rather
  than free-text parsing, removing parsing degrees of freedom and making the run reproducible. We do
  **not** ask the model to verbalize a confidence interval — verbalized LLM confidence is badly
  miscalibrated (confirmed by the Tier-2 probe); the interval comes from the ensemble dispersion instead
  (D.2).

## C · Persona / profile construction (Tiers 1–2)

- **C.4 Profile source** — **N/A by design.** This is a direct-forecast method: it builds **no persona
  pool** and instantiates **no individuals**. The model forecasts the population-level effect directly.
- **C.5 Profile verbalization** — N/A (no personas).
- **C.6 Assignment & weighting** — N/A (no personas, no per-respondent assignment). The unit of work is
  the **intervention**: each of the 16 intervention conditions (the neutral control is the forecast's
  reference, not a separate predicted cell). Intervention labels are enumerated from
  `stimuli.INTERVENTION_TITLES` (the 16 titles in `submission_spec.R`).

## C · Stimulus and survey administration

- **C.7 Stimulus presentation** — each call presents both arms of the contrast (`adapter_t3.build_messages`,
  drawing on `stimuli.py` via `adapter_t2.condition_stimulus`): the **control** reference framed as "a
  neutral, unrelated filler passage" (the three fillers are per-respondent in the real design, so one
  neutral description is used at the group level), and the **treatment** message — the 15 fixed
  interventions present their actual respondent-facing text (author/Qualtrics scaffolding stripped, as in
  Tiers 1–2); **Extreme weather predictions** is framed generically (state-matched risk — flood /
  wildfire / winter storm — since the group spans states). The four fully-interactive arms are out of
  scope (as in Tiers 1–2).
- **C.8 Survey walk-through** — no per-respondent survey administration. For each intervention the model
  forecasts the **ATE of all 13 post-treatment outcomes**. **Post-treatment effect only**: the scored
  effect is the post-treatment intervention mean minus control mean with **no baseline adjustment**;
  pre-measures are unused (confirmed by the organizers 2026-06-26). The model forecasts that quantity
  directly.
- **C.9 Response elicitation** — constrained structured output (guided JSON via XGrammar;
  `adapter_t3.build_schema()`): one numeric `ate` field per outcome, in each outcome's native units.
  ATEs are **unbounded** (they may be negative and have no scale ceiling); ranges are stated textually,
  not encoded in the grammar (XGrammar can crash on numeric bounds; same handling as Tiers 1–2), and no
  clipping is applied (unlike the bounded cell means of Tier 2).

## D · Stochasticity and aggregation

- **D.1 Runs & seeds** — **K = 30 completions per intervention** at temperature 0.9; fixed seed 20260625;
  reproducible under identical settings (fixed weights + seed + constrained decoding).
- **D.2 Aggregation rule** — per intervention and outcome, over the K valid run-ATEs: `ate` = **mean of
  the K run-ATEs**; the 95% interval is `ate ± 1.96 · SD(run-ATEs) · c` with **`c = 1.5`**
  (`outcomes.aggregate_ate`). The width is the **dispersion** of the run-ATEs — deliberately **not**
  `SD/√K` (which would shrink with compute). Unlike the Tier-2 aggregator there is **no scale clipping
  and no min-width floor**: an ATE is a difference, so it has no scale bounds and the bounded-mean floor
  does not apply. `pi_lower ≤ pi_upper` is guaranteed.
- **D.2a Interval meaning** — the interval expresses our **uncertainty about the ATE**; the organizers
  derive the SE from its width for the inferential-agreement and equivalence (TOST) scoring.

## E · Validation & post-processing

- **E.1 Human validation** — none (N/A).
- **E.2 Post-processing** — constrained decoding makes malformed output rare. Policy (`generate_t3.py` +
  `adapter_t3.parse`): a completion that fails to parse is dropped from that intervention's ensemble; a
  call whose every completion fails is retried once with a new seed. Out-of-range numbers are **not**
  clipped (ATEs are unbounded). Raw model responses are logged verbatim before aggregation (I.2). Run
  outcome (job 304801): **479 of 480 completions parsed — 1 dropped as an exclusion (the "Measurement &
  modeling (2)" intervention aggregated from K = 29); 0 calls retried (every call kept ≥ 1 valid draw);
  0 missing cells; full 208-cell coverage on the first pass.**
- **E.3 Calibration corrections** — the interval-inflation factor **`c = 1.5`** is **fixed and
  uncalibrated** — it is *not* fit on any human outcome data. Proper conformal calibration would require
  a held-out archive of known social-science effects, which blinding forbids touching (and the study's
  own effects do not yet exist); LLM ensembles are known to under-disperse, so `c > 1` widens the raw
  spread as a deliberate, disclosed stopgap. It is shared with the Tier-2 entry; the deferred calibrated
  upgrades (external meta-analytic τ²; conformal calibration on a public effects archive — both would
  trigger a G.2 external-data disclosure) are documented in `docs/plan_T3.md` and `literature.md` §4. No
  post-hoc scaling/shifting of the point ATEs.

## F · Learning and conditioning components

- **F.1 Fine-tuning data** — N/A (no fine-tuning).
- **F.2 Context & retrieval corpora** — N/A (no RAG / no in-context corpus). Methodological literature
  informed the *design* (see H.1) but is not provided to the model in context.

## G · Data inputs, blinding, and competing interests

- **G.1 Competing interests ★** — in-kind compute provided by the Max Planck Computing and Data Facility
  (DAIS cluster). No funding from, or relationships with, LLM vendors. For transparency: the author is at
  the Max Planck Institute for Human Development, the same institute as a core-team member (Dirk Wulff).
- **G.2 External human data** — no external human-subject datasets informed the model (no
  training/fine-tuning/retrieval/in-context-learning/calibration on human outcome data). This method uses
  **no** external aggregate inputs either (no persona pool, no census table — it forecasts effects
  directly). The interval factor `c` is a fixed constant, not fit on data.
- **G.3 Blinding attestation ★** — I attest that no team member accessed, solicited, or was shown any
  human outcome data from this study, including pilots, before the prediction lock. The human outcome
  data did not exist at design time (collection completes 2026-07-30). Signed: Valentin Kriegmair,
  2026-06-26.
- **G.4 Contamination note** — Llama-3.3-70B-Instruct's knowledge cutoff (~December 2023) predates the
  public release of this project's materials (2026) and the human outcome data (collected mid-2026, not
  yet existent). No model could have been exposed to the study's materials or outcomes.

## H · Internal selection procedure

- **H.1 Design-space search** — the pipeline was specified in a structured design session informed by a
  blinding-safe scan of the methodological literature (`docs/decisions.md` #2, #7). Direct forecasting
  was chosen as a *genuinely distinct* method from the Tier-1 simulation so the benchmark can isolate the
  simulation-vs-direct-forecast contrast; MC ensembling (K = 30) was adopted because single direct
  forecasts are too noisy. For the uncertainty interval we reuse the Tier-2 ensemble-**dispersion**
  construction (the on-cluster Tier-2 probe, SLURM job 304531, showed model-verbalized intervals to be
  systematically ~half as wide and uniform across outcomes — the overconfidence signature of verbalized
  LLM confidence — whereas dispersion is wider, discriminates uncertainty across outcomes, and is
  grounded in observed model variability). **No configuration was validated against any human outcome
  data** (blinding); selection criteria were qualitative (methodological soundness, reproducibility,
  distinctness from Tier 1). This is a usability-test pass; the pipeline may be refined before the Aug 30
  lock — the deposited version is what is registered.

## I · Reproducibility & frozen artifacts

- **I.1 Code & materials** — code repository: https://github.com/valentinkm/silicon-sample-submission-t3 ;
  deterministic (fixed weights + seed + constrained decoding); secrets removed. The repository bundles the
  shared generation pipeline in `src/silicon_sampling/` that the Tier-3 entry imports: the common modules
  (`adapter`, `backend`, `outcomes`, `registry`, `stimuli`) plus `adapter_t2.py` / `generate_t2.py`, from
  which `adapter_t3.py` / `generate_t3.py` reuse the shared group-level stimulus framing
  (`condition_stimulus`, control/extreme-weather framing) and the backend + ensemble-runner helpers
  (`build_backend`, `_run_batch`, `_write_csv`). These shared files are byte-identical to the Tier-1 and
  Tier-2 deposits; tier-specific files not used by Tier 3 are omitted. Code DOI:
  `[to complete after release]`.
- **I.2 Raw output logs** — complete unprocessed model responses (the K verbatim completions per
  intervention) are logged by `generate_t3.py` and archived, hashed, and time-stamped with the deposit.
  Hash (SHA-256 of `outputs/raw_responses_t3.jsonl`, 16 records):
  `d9a9926154c6cbbed42297ce98dd6cd6b1e719433dae758d509f5e76adb57772`.
- **I.3 Computational resources** — single NVIDIA H200 (FP8, tensor-parallel size 1); **480** LLM
  completions for this entry (16 interventions × K = 30); wall-clock 00:04:27 incl. model load/compile
  (SLURM job 304801, `sacct`); no monetary cost (academic cluster allocation).
