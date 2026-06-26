"""Tier-3 direct ATE forecast — prompts, guided-JSON schema, response parse.

Tier 3 is the genuinely distinct, no-simulation method: for each intervention the
model **directly forecasts the average treatment effect (ATE)** on each of the 13
scored outcomes — the treatment-group mean minus the control-group mean, in the
outcome's native units — rather than estimating cell means (Tier 2) or simulating
respondents (Tier 1). One call per intervention; the K-run ensemble is collapsed
to a point ATE + 95% interval by ``outcomes.aggregate_ate``.

The two conditions whose respondent-facing text isn't a single fixed passage are
framed at the group level exactly as in Tier 2 — we reuse ``adapter_t2``'s
``CONTROL_FRAMING`` (the neutral-filler baseline, here used as the ATE's reference)
and ``condition_stimulus`` (which resolves the Extreme-weather arm to its generic
state-matched description). As in Tiers 1-2, numeric ranges are stated textually,
NOT encoded in the grammar (XGrammar can crash on numeric bounds), and ATEs are
unbounded anyway (they may be negative).
"""

from . import adapter, adapter_t2, outcomes

SYSTEM_PROMPT = (
    "You are an expert survey methodologist and social scientist forecasting the "
    "result of a randomized experiment on U.S. public opinion about climate "
    "scientists. Two groups are drawn from the same population of U.S. adults and "
    "randomly assigned: a CONTROL group that reads a neutral, unrelated filler "
    "passage, and a TREATMENT group that reads one specific message. After reading, "
    "both groups answer the same survey. Your task is to forecast the AVERAGE "
    "TREATMENT EFFECT (ATE) on each outcome: the treatment-group average minus the "
    "control-group average, on the outcome's native scale. Reason about the "
    "population as a whole — the relevant base rates of opinion and how this "
    "particular message would shift each outcome relative to the neutral baseline. "
    "Do NOT invent or simulate individual people; reason at the level of group "
    "averages.\n\n"
    "The number you report for each outcome is a DIFFERENCE between two group "
    "averages on that scale (treatment minus control), NOT a level: if the treatment "
    "group's average is A and the control group's average is B, report A minus B. It "
    "can be positive (the message raises the outcome), negative (it lowers it), or "
    "near zero (no detectable effect). Respond with a SINGLE JSON object and nothing "
    "else: a brief \"reasoning\" field (a few sentences of analysis), then an "
    "\"effects\" object giving the forecast ATE for every outcome on its stated scale."
)


def _scale_phrase(lo, hi):
    """Scale wording for an ATE bracket, derived from the outcome's bounds.

    States the native scale and frames the quantity as a *difference* (this is
    tier-specific — Tier 3 reports changes, Tier 2 reports levels — not a drift of
    the shared outcome definitions). Carries NO effect-magnitude example; the only
    number is a units conversion for the 0-1 proportion outcome (the scale
    ambiguity flagged in issue-log #20), not a hint about how large the effect is.
    """
    if (lo, hi) == (0, 1):
        return "on the 0-1 proportion scale (a difference of 0.2 on this scale = 20 percentage points)"
    if (lo, hi) == (0, 10):
        return "in dollars on the 0-10 donation scale"
    return "in points on the 0-100 scale"


def _battery_text():
    """Outcome battery: labels + descriptions verbatim from ``outcomes.py`` (the
    single source of truth, shared with Tiers 1-2), each bracket framing the
    quantity as the change vs. control on the outcome's native scale. No
    effect-magnitude anchors."""
    lines = []
    for label, desc, lo, hi, _hint in outcomes.OUTCOMES:
        lines.append("- {label}: {desc}\n    [report the change vs. control, {scale}]".format(
            label=label, desc=desc, scale=_scale_phrase(lo, hi)))
    return "\n".join(lines)


def _effects_props():
    """JSON-schema property block for the 13 outcome ATEs (no range bounds)."""
    cell = {
        "type": "object",
        "properties": {"ate": {"type": "number"}},
        "required": ["ate"],
        "additionalProperties": False,
    }
    return {
        "type": "object",
        "properties": {label: cell for label in outcomes.OUTCOME_LABELS},
        "required": list(outcomes.OUTCOME_LABELS),
        "additionalProperties": False,
    }


def build_schema():
    """`{ reasoning, effects: { <outcome>: { ate: number } } }` (13 outcomes)."""
    return {
        "type": "object",
        "properties": {
            "reasoning": {"type": "string"},
            "effects": _effects_props(),
        },
        "required": ["reasoning", "effects"],
        "additionalProperties": False,
    }


def build_messages(condition, stim):
    """[system, user] forecasting the ATE for one intervention vs. control."""
    user = (
        "CONTROL group — what they read:\n\"\"\"\n{control}\n\"\"\"\n\n"
        "TREATMENT group — what they read:\n\"\"\"\n{treatment}\n\"\"\"\n\n"
        "Both groups are large, representative samples of U.S. adults, randomly "
        "assigned to read one passage. For every outcome below, forecast the AVERAGE "
        "TREATMENT EFFECT: the treatment-group average minus the control-group "
        "average, on the scale shown in brackets. Report the CHANGE versus control "
        "(it may be positive, negative, or near zero) — not the level.\n\n"
        "Return a JSON object with a leading \"reasoning\" field and an \"effects\" "
        "object whose fields are exactly the outcome labels shown; each holds "
        "{{\"ate\": <number>}}.\n\n"
        "{battery}"
    ).format(
        control=adapter_t2.CONTROL_FRAMING,
        treatment=adapter_t2.condition_stimulus(condition, stim),
        battery=_battery_text(),
    )
    return [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": user},
    ]


def _parse_effects(obj):
    """Validate one `{<outcome>: {ate: number}}` block -> (values, problems)."""
    values, problems = {}, []
    for label in outcomes.OUTCOME_LABELS:
        cell = obj.get(label)
        if not isinstance(cell, dict) or "ate" not in cell:
            problems.append("missing:{}".format(label))
            values[label] = None
            continue
        try:
            values[label] = float(cell["ate"])
        except (TypeError, ValueError):
            problems.append("nonnumeric:{}".format(label))
            values[label] = None
    return values, problems


def parse(text):
    """Parse a forecast completion -> (values, problems).

    ``values``: dict outcome -> ATE float (or None). ATEs are unbounded, so nothing
    is clipped; only structural failures are problems.
    """
    try:
        obj = adapter._extract_json(text)
    except Exception as exc:  # malformed / unparseable
        return None, ["unparseable: {}".format(exc)]
    if not isinstance(obj, dict) or not isinstance(obj.get("effects"), dict):
        return None, ["missing 'effects' object"]
    return _parse_effects(obj["effects"])
