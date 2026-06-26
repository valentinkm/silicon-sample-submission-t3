"""Tier-2 group reasoning — prompts, guided-JSON schema, response parse.

The model never instantiates individuals (that would be Tier 1). Each call asks
it to estimate, for a population that read one condition's message, the
**population mean** of each scored outcome (main cells), or the mean within every
level of one demographic moderator (moderator cells). The reasoning field is
**analytical** (the model's read of U.S. public opinion), unlike Tier 1's brief
in-character immersion.

Outcomes, scales and bounds live in ``outcomes.py`` (shared with Tier 3). As in
Tier 1, numeric range bounds are NOT encoded in the grammar (XGrammar can crash on
integer ranges); ranges are stated textually and enforced in parse -> clip.
"""

from . import adapter, outcomes, stimuli

SYSTEM_PROMPT = (
    "You are an expert survey methodologist and social scientist. Your task is to "
    "estimate how a large, representative sample of U.S. adults would respond, on "
    "average, to a public-opinion survey about climate scientists. Reason about the "
    "population as a whole — its demographic composition, the relevant base rates of "
    "opinion, and how the specific message the group read would shift each outcome. "
    "Do NOT invent or simulate individual people; reason at the level of group "
    "averages.\n\n"
    "Respond with a SINGLE JSON object and nothing else. Start with a brief "
    "\"reasoning\" field (a few sentences of analysis), then give the estimated "
    "population mean for every outcome on the stated scale."
)

# Group-level framing of the two conditions whose respondent-facing text isn't a
# single fixed passage (control draws one of three neutral fillers; Extreme
# weather is state-matched). The 15 other interventions present their actual text.
CONTROL_FRAMING = (
    "They read a short, neutral filler passage on an everyday topic with no "
    "connection to climate change or science (for example, the history of "
    "neckties, the rules of baseball, or different types of dance)."
)
EXTREME_WEATHER_FRAMING = (
    "They read a message about a real U.S. initiative that helps local communities "
    "prepare for the extreme-weather risk most relevant to their own state — "
    "flooding, wildfires, or severe winter storms, depending on where they live."
)


def condition_stimulus(condition, stim):
    """Return the group-facing description of what `condition` read."""
    if condition == "control":
        return CONTROL_FRAMING
    if condition == stimuli.EXTREME_WEATHER:
        return EXTREME_WEATHER_FRAMING
    return stim[condition]


def _battery_text():
    lines = []
    for label, desc, _lo, _hi, hint in outcomes.OUTCOMES:
        lines.append("- {label}: {desc}\n    [{hint}]".format(
            label=label, desc=desc, hint=hint))
    return "\n".join(lines)


def _estimates_props():
    """JSON-schema property block for the 13 outcome means (no range bounds)."""
    props = {label: {"type": "number"} for label in outcomes.OUTCOME_LABELS}
    return {
        "type": "object",
        "properties": props,
        "required": list(outcomes.OUTCOME_LABELS),
        "additionalProperties": False,
    }


def build_schema_main():
    """`{ reasoning, estimates: { <outcome>: number } }`."""
    return {
        "type": "object",
        "properties": {
            "reasoning": {"type": "string"},
            "estimates": _estimates_props(),
        },
        "required": ["reasoning", "estimates"],
        "additionalProperties": False,
    }


def build_schema_moderator(levels):
    """`{ reasoning, groups: { <level>: { <outcome>: number } } }`."""
    return {
        "type": "object",
        "properties": {
            "reasoning": {"type": "string"},
            "groups": {
                "type": "object",
                "properties": {lvl: _estimates_props() for lvl in levels},
                "required": list(levels),
                "additionalProperties": False,
            },
        },
        "required": ["reasoning", "groups"],
        "additionalProperties": False,
    }


def build_messages_main(condition, stim):
    """[system, user] for one main (condition-level) cell."""
    user = (
        "Below is the message that one experimental group of U.S. adults read "
        "during the survey:\n\"\"\"\n{stimulus}\n\"\"\"\n\n"
        "After reading it, this group (a large, representative sample of U.S. "
        "adults) answered the survey. Estimate the group's AVERAGE response for "
        "every outcome below, on the stated scale.\n\n"
        "Return a JSON object with a leading \"reasoning\" field and an "
        "\"estimates\" object whose fields are exactly the outcome labels shown.\n\n"
        "{battery}"
    ).format(stimulus=condition_stimulus(condition, stim), battery=_battery_text())
    return [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": user},
    ]


def build_messages_moderator(condition, moderator, stim):
    """[system, user] for one moderator cell-group (all levels in one call)."""
    levels = outcomes.MODERATORS[moderator]
    mod_label = outcomes.MODERATOR_LABEL[moderator]
    user = (
        "Below is the message that one experimental group of U.S. adults read "
        "during the survey:\n\"\"\"\n{stimulus}\n\"\"\"\n\n"
        "After reading it, this group answered the survey. Now estimate the AVERAGE "
        "response SEPARATELY within each {mod_label} subgroup of this group. The "
        "subgroups differ in their views, so their averages should differ where you "
        "would expect them to.\n\n"
        "Subgroups ({mod_label}): {levels}.\n\n"
        "Return a JSON object with a leading \"reasoning\" field and a \"groups\" "
        "object keyed by the exact subgroup names above; each subgroup holds the "
        "average for every outcome label below, on the stated scale.\n\n"
        "{battery}"
    ).format(
        stimulus=condition_stimulus(condition, stim),
        mod_label=mod_label,
        levels=", ".join(levels),
        battery=_battery_text(),
    )
    return [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": user},
    ]


# --- arm B: model-constructed (verbalized) interval ---------------------------
# Probe variant. Instead of reading the interval off the ensemble spread (arm A),
# the model reasons about its own epistemic uncertainty and emits a 95% interval
# on the population mean per outcome. Used only by probe_t2.py to compare interval
# constructions before locking the method (see plan_T2.md watch-list).

VERBALIZED_SYSTEM_PROMPT = (
    "You are an expert survey methodologist and social scientist. Your task is to "
    "estimate how a large, representative sample of U.S. adults would respond, on "
    "average, to a public-opinion survey about climate scientists, AND to express "
    "how uncertain you are about each estimate. Reason about the population as a "
    "whole — its composition, the base rates of opinion, and how the message the "
    "group read would shift each outcome. Do NOT simulate individuals.\n\n"
    "For every outcome give three numbers: your best estimate of the group's "
    "average (mean), and a 95% interval [lower, upper] that expresses how uncertain "
    "you are about that AVERAGE — i.e. the range the true population mean could "
    "plausibly fall in, NOT the spread between individual people. Narrow it when you "
    "are confident, widen it when the true average could plausibly be quite "
    "different. Always lower <= mean <= upper.\n\n"
    "Respond with a SINGLE JSON object and nothing else: a brief \"reasoning\" "
    "field, then an \"estimates\" object."
)


def _estimates_props_verbalized():
    triple = {
        "type": "object",
        "properties": {k: {"type": "number"} for k in ("mean", "lower", "upper")},
        "required": ["mean", "lower", "upper"],
        "additionalProperties": False,
    }
    return {
        "type": "object",
        "properties": {label: triple for label in outcomes.OUTCOME_LABELS},
        "required": list(outcomes.OUTCOME_LABELS),
        "additionalProperties": False,
    }


def build_schema_main_verbalized():
    """`{ reasoning, estimates: { <outcome>: {mean,lower,upper} } }`."""
    return {
        "type": "object",
        "properties": {
            "reasoning": {"type": "string"},
            "estimates": _estimates_props_verbalized(),
        },
        "required": ["reasoning", "estimates"],
        "additionalProperties": False,
    }


def build_messages_main_verbalized(condition, stim):
    """[system, user] for one main cell, asking for a verbalized 95% interval."""
    user = (
        "Below is the message that one experimental group of U.S. adults read "
        "during the survey:\n\"\"\"\n{stimulus}\n\"\"\"\n\n"
        "After reading it, this group (a large, representative sample of U.S. "
        "adults) answered the survey. For every outcome below, give your best "
        "estimate of the group's AVERAGE plus a 95% interval expressing your "
        "uncertainty about that average, on the stated scale.\n\n"
        "Return a JSON object with a leading \"reasoning\" field and an "
        "\"estimates\" object whose fields are exactly the outcome labels shown; "
        "each holds {{\"mean\": .., \"lower\": .., \"upper\": ..}}.\n\n"
        "{battery}"
    ).format(stimulus=condition_stimulus(condition, stim), battery=_battery_text())
    return [
        {"role": "system", "content": VERBALIZED_SYSTEM_PROMPT},
        {"role": "user", "content": user},
    ]


def parse_main_verbalized(text):
    """Parse a verbalized completion -> (values, problems).

    ``values``: dict outcome -> (mean, lower, upper) floats, with lower/upper
    sorted; or None for that outcome on a structural failure.
    """
    try:
        obj = adapter._extract_json(text)
    except Exception as exc:
        return None, ["unparseable: {}".format(exc)]
    est = obj.get("estimates") if isinstance(obj, dict) else None
    if not isinstance(est, dict):
        return None, ["missing 'estimates' object"]
    values, problems = {}, []
    for label in outcomes.OUTCOME_LABELS:
        cell = est.get(label)
        if not isinstance(cell, dict):
            problems.append("missing:{}".format(label))
            values[label] = None
            continue
        try:
            m = float(cell["mean"]); lo = float(cell["lower"]); hi = float(cell["upper"])
        except (KeyError, TypeError, ValueError):
            problems.append("nonnumeric:{}".format(label))
            values[label] = None
            continue
        lo, hi = min(lo, hi), max(lo, hi)   # tolerate swapped bounds
        values[label] = (m, lo, hi)
    return values, problems


def _parse_estimates(obj):
    """Validate one `{<outcome>: number}` block. Returns (values, problems)."""
    values, problems = {}, []
    for label in outcomes.OUTCOME_LABELS:
        if label not in obj:
            problems.append("missing:{}".format(label))
            values[label] = None
            continue
        try:
            values[label] = float(obj[label])
        except (TypeError, ValueError):
            problems.append("nonnumeric:{}".format(label))
            values[label] = None
    return values, problems


def parse_main(text):
    """Parse a main completion -> (values, problems).

    ``values``: dict outcome -> float (or None). Out-of-range values are kept as-is
    and clipped at aggregation time; only structural failures are problems.
    """
    try:
        obj = adapter._extract_json(text)
    except Exception as exc:  # malformed / unparseable
        return None, ["unparseable: {}".format(exc)]
    if not isinstance(obj, dict) or not isinstance(obj.get("estimates"), dict):
        return None, ["missing 'estimates' object"]
    return _parse_estimates(obj["estimates"])


def parse_moderator(text, levels):
    """Parse a moderator completion -> (values, problems).

    ``values``: dict level -> {outcome -> float|None}.
    """
    try:
        obj = adapter._extract_json(text)
    except Exception as exc:
        return None, ["unparseable: {}".format(exc)]
    groups = obj.get("groups") if isinstance(obj, dict) else None
    if not isinstance(groups, dict):
        return None, ["missing 'groups' object"]
    values, problems = {}, []
    for lvl in levels:
        if not isinstance(groups.get(lvl), dict):
            problems.append("missing-level:{}".format(lvl))
            values[lvl] = {label: None for label in outcomes.OUTCOME_LABELS}
            continue
        vals, probs = _parse_estimates(groups[lvl])
        values[lvl] = vals
        problems.extend("{}/{}".format(lvl, p) for p in probs)
    return values, problems
