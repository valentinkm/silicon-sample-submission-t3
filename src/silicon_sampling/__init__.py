"""Silicon Sample Benchmark — shared generation pipeline.

This package generates synthetic survey respondents with an open-weight LLM
(offline in-process vLLM on the DAIS cluster). Tier 1 (`primary`) is built here;
Tier 2 / Tier 3 fork this code (see docs/plan_T2.md, plan_T3.md).

Only ``backend`` imports vLLM (soft import), so the rest of the package imports
cleanly on a laptop / login node for testing, persona generation, and the
dry-run mock backend.
"""

__all__ = ["registry", "personas", "stimuli", "adapter", "backend", "generate"]
