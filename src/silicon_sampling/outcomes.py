"""The 13 scored outcomes + cell aggregation (shared by Tier 2 and Tier 3).

Each outcome is a cleaned composite the locked analysis scores (see
``codebook.csv`` section B and ``scripts/lib/submission_spec.R``). A group-
reasoning method (Tier 2) or a direct forecaster (Tier 3) estimates the
*population mean* of each outcome on its native scale; this module is the single
source for the outcome list, their plain-language descriptions, their scale
bounds, and the mean+interval aggregation rule.

Scales (decision: native units, matching the Tier-1 example export):
  - 11 composites are 0-100 sliders;
  - ``donation_ams`` is dollars, 0-10;
  - ``newsletter_signup`` is a **proportion** subscribing, 0-1.

Interval rule (revised 2026-06-26, organizer dropped n_eff/SD): the 95% interval
on a cell mean is ``mean ± Z * SD(run-estimates) * C`` — the *dispersion* of the
ensemble run-estimates (NOT ``SD/sqrt(K)``, which would shrink with the number of
generations and re-introduce the n_eff trap), widened by an uncalibrated factor
``C`` because LLM ensembles under-disperse. Shared with Tier 3 so both entries use
one uncertainty primitive. ``C`` is uncalibrated by necessity (blinding forbids
fitting it on this study's effects); disclose in registration E.3.
"""

import statistics

# Uncalibrated interval-inflation factor, shared with Tier 3 (registration E.3).
INTERVAL_INFLATION_C = 1.5
Z_95 = 1.96

# Minimum interval half-width, as a fraction of each outcome's scale range. Guards
# against zero-width (degenerate) cells where every ensemble run agrees exactly —
# observed on coarse outcomes like newsletter_signup in the 2026-06-26 probe, where
# a 0-width 95% interval would imply a known-exactly cell mean (SE = 0). Uncalibrated,
# disclosed alongside C; only bites near-collapsed cells (normal widths are far above it).
INTERVAL_MIN_HALFWIDTH_FRAC = 0.01


# label -> (description shown to the model, scale_lo, scale_hi, scale hint).
# Descriptions paraphrase the codebook composites and state polarity so the model
# knows what a high vs low mean means.
OUTCOMES = [
    ("trust_multidimensional",
     "Overall trust in climate scientists (average of competence, integrity, "
     "benevolence, and openness ratings). Higher = more trust.",
     0, 100, "average on a 0-100 scale"),
    ("trust_post",
     "How much people trust climate scientists overall. Higher = trust more.",
     0, 100, "average on a 0-100 scale"),
    ("distrust_post",
     "How much people distrust climate scientists. Higher = distrust more "
     "(this is the opposite pole of trust, asked separately).",
     0, 100, "average on a 0-100 scale"),
    ("funding_perceptions",
     "Support for more federal funding of climate research (reverse of 'the "
     "government spends too much'). Higher = sees current funding as too low / "
     "wants more.",
     0, 100, "average on a 0-100 scale"),
    ("policy_role_mean",
     "Agreement that climate scientists should engage with policy-making (work "
     "with policymakers, advocate, communicate findings, be more involved). "
     "Higher = more agreement.",
     0, 100, "average on a 0-100 scale"),
    ("inst_trust_mean",
     "Trust in science-related institutions (EPA, NASA, NOAA, universities, the "
     "federal government). Higher = trust more.",
     0, 100, "average on a 0-100 scale"),
    ("belief_post",
     "Belief that human activities are causing climate change (rated accuracy of "
     "that statement). Higher = believes more.",
     0, 100, "average on a 0-100 scale"),
    ("concern_mean",
     "Concern about climate change (how concerned, how serious, how important "
     "relative to other issues). Higher = more concern.",
     0, 100, "average on a 0-100 scale"),
    ("policy_general",
     "Support for the U.S. government doing more to reduce global warming. "
     "Higher = more support.",
     0, 100, "average on a 0-100 scale"),
    ("policy_specific_mean",
     "Support for specific climate policies (fuel taxes, public transit, "
     "renewables, protecting land, carbon-food taxes, green jobs, clean water). "
     "Higher = more support.",
     0, 100, "average on a 0-100 scale"),
    ("behavior_mean",
     "Self-reported likelihood of pro-environment behaviors in the next 12 "
     "months (eat less meat, greener transport, install solar, fly less, talk to "
     "others, donate). Higher = more likely.",
     0, 100, "average on a 0-100 scale"),
    ("donation_ams",
     "Of a $10 bonus, the amount donated to the American Meteorological Society.",
     0, 10, "average dollars donated, 0 to 10"),
    ("newsletter_signup",
     "Whether people subscribed to the 'Talking Climate' newsletter.",
     0, 1, "proportion who subscribed, 0 to 1 (e.g. 0.2 = 20%)"),
]

OUTCOME_LABELS = [o[0] for o in OUTCOMES]
BOUNDS = {o[0]: (o[2], o[3]) for o in OUTCOMES}


# Moderators (decision #6) -> ordered levels. Mirrors submission_spec.R exactly.
MODERATORS = {
    "gender":    ["Male", "Female", "Other"],
    "age_band":  ["18-29", "30-44", "45-59", "60+"],
    "race":      ["White / Caucasian", "Black / African American",
                  "Hispanic / Latino", "Asian / Asian American", "Other"],
    "education": ["Less than high school",
                  "High school diploma / GED",
                  "Some college or Associate's degree",
                  "Bachelor's degree",
                  "Master's degree / Professional degree",
                  "Doctorate degree / Ph.D."],
    "income":    ["Less than $30,000", "$30,000 to $55,999",
                  "$56,000 to $99,999", "$100,000 to $167,999",
                  "$168,000 or more"],
    "party":     ["Republican", "Democrat", "Independent", "Other"],
}

# Human-readable phrasing of each moderator for the prompt.
MODERATOR_LABEL = {
    "gender": "gender",
    "age_band": "age group",
    "race": "race / ethnicity",
    "education": "education level",
    "income": "household income bracket",
    "party": "political party",
}


def aggregate(values, lo, hi, c=INTERVAL_INFLATION_C, z=Z_95):
    """Collapse the K ensemble run-estimates for one cell into (mean, lo, hi).

    ``values`` is the list of valid per-run mean estimates for one outcome.
    Returns ``(mean, pi_lower, pi_upper)`` rounded to 3 decimals, with the point
    estimate and interval clipped to the outcome's scale bounds and
    ``pi_lower <= mean <= pi_upper`` guaranteed.
    """
    if not values:
        return None
    mean = sum(values) / len(values)
    sd = statistics.stdev(values) if len(values) >= 2 else 0.0
    half = max(z * sd * c, INTERVAL_MIN_HALFWIDTH_FRAC * (hi - lo))
    mean = min(hi, max(lo, mean))
    lower = min(hi, max(lo, mean - half))
    upper = min(hi, max(lo, mean + half))
    return round(mean, 3), round(lower, 3), round(upper, 3)


def aggregate_ate(values, c=INTERVAL_INFLATION_C, z=Z_95):
    """Collapse the K ensemble run-ATEs for one outcome into (ate, lo, hi).

    Tier-3 counterpart of ``aggregate``. ``values`` is the list of valid per-run
    ATE forecasts (intervention mean minus control mean, in native outcome units)
    for one outcome. Returns ``(ate, pi_lower, pi_upper)`` rounded to 3 decimals.

    ATEs are **unbounded** — they can be negative and have no scale ceiling — so,
    unlike ``aggregate`` (Tier 2), there is **no scale clipping** and **no
    min-width floor** (``INTERVAL_MIN_HALFWIDTH_FRAC`` is a bounded-mean guard that
    has no meaning for a difference). The 95% interval is purely the ensemble
    dispersion ``Z * SD(run-ATEs) * C`` — the same uncertainty primitive and the
    same uncalibrated factor ``C`` as Tier 2 (registration E.3) — and
    ``pi_lower <= pi_upper`` is guaranteed.
    """
    if not values:
        return None
    ate = sum(values) / len(values)
    sd = statistics.stdev(values) if len(values) >= 2 else 0.0
    half = z * sd * c
    lower, upper = ate - half, ate + half
    if lower > upper:  # only reachable via rounding; keep the ordering invariant
        lower, upper = upper, lower
    return round(ate, 3), round(lower, 3), round(upper, 3)
