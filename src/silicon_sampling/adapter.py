"""Layer 3 — prompt build, guided-JSON schema, response parse (Tier 1).

The item battery and its response schema are derived from ``codebook.csv`` (the
single source of truth) so they never drift from the instrument. Tier 1 targets
the **raw Qualtrics items** (decision #9/#12); `make clean` builds the composites.

Schema (decision #12): slider items -> integer 0-100; ``donation`` -> number
0-10; ``newsletter`` -> enum {1,2}. A leading free-text ``reasoning`` field is
generated first so the numbers are conditioned on it; for Tier 1 the reasoning is
brief, in-character immersion (not analysis).
"""

import csv
import json
import re

# Demographic rows in codebook are supplied by the persona, not asked of the LLM.
_DEMOGRAPHICS = {"gender", "year_birth", "race", "education", "income", "party"}
_MEASURED_SECTION = "A. Measured items"

SYSTEM_PROMPT = (
    "You are simulating one individual human respondent in a U.S. public-opinion "
    "survey about climate scientists. Fully adopt the persona you are given and "
    "answer every survey item exactly as that specific person would — quickly and "
    "intuitively, the way a real respondent moves through an online survey, not as "
    "an analyst. Different people answer very differently; stay true to this "
    "person's background and views.\n\n"
    "Respond with a SINGLE JSON object and nothing else. Start with a brief "
    "first-person \"reasoning\" field (one or two sentences, in character), then "
    "give a value for every other field. Sliders are integers 0-100."
)


def load_items(codebook_path):
    """Return the ordered list of measured (non-demographic) survey items.

    Each item: {label, text, options, kind} where kind in
    {'slider','donation','newsletter'}.
    """
    items = []
    with open(codebook_path, encoding="utf-8") as fh:
        for row in csv.DictReader(fh):
            if row["section"] != _MEASURED_SECTION:
                continue
            label = row["qualtrics_label"]
            if label in _DEMOGRAPHICS or label == "NA":
                continue
            if label == "donation":
                kind = "donation"
            elif label == "newsletter":
                kind = "newsletter"
            else:
                kind = "slider"
            items.append({
                "label": label,
                "text": _strip_pipeline_notes(row["question_text"]),
                "options": row["response_options"],
                "kind": kind,
            })
    return items


def _strip_pipeline_notes(text):
    """Drop analyst-facing parentheticals (e.g. "(reverse-coded in cleaning)").

    The codebook documents post-processing inline; a real respondent never sees
    it, so strip any "(… in cleaning)" note from the item text shown to the model
    while leaving legitimate parentheticals (e.g. "(e.g., gas, oil, coal)") intact.
    """
    return re.sub(r"\s*\([^)]*\bin cleaning\b[^)]*\)", "", text).strip()


def build_schema(items):
    """Build the structured-output JSON schema for one respondent.

    Numeric ``minimum``/``maximum`` bounds are intentionally NOT encoded in the
    grammar: some structured-output backends (notably XGrammar) don't support
    integer range constraints and crash the engine core on them. Ranges are
    enforced downstream in ``parse_response`` -> retry -> ``clip_values``; the
    grammar only fixes the JSON shape, field types, and the newsletter enum. The
    prompt/battery still state the 0-100 / 0-10 ranges textually.
    """
    props = {"reasoning": {"type": "string"}}
    required = ["reasoning"]
    for it in items:
        if it["kind"] == "slider":
            props[it["label"]] = {"type": "integer"}
        elif it["kind"] == "donation":
            props[it["label"]] = {"type": "number"}
        elif it["kind"] == "newsletter":
            props[it["label"]] = {"type": "integer", "enum": [1, 2]}
        required.append(it["label"])
    return {
        "type": "object",
        "properties": props,
        "required": required,
        "additionalProperties": False,
    }


def _battery_text(items):
    lines = []
    for it in items:
        opts = it["options"]
        if it["kind"] == "donation":
            hint = "number from 0 to 10 (the dollars donated)"
        elif it["kind"] == "newsletter":
            hint = "1 = Yes (subscribe), 2 = No"
        else:
            hint = "{} (integer 0-100)".format(opts)
        lines.append("- {label}: {q}\n    [{hint}]".format(
            label=it["label"], q=it["text"], hint=hint))
    return "\n".join(lines)


def build_messages(persona, stimulus_text, items):
    """Return the [system, user] chat messages for one persona (Tier 1)."""
    user = (
        "This is you:\n{narrative}\n\n"
        "Please read the following text carefully, as a survey respondent would:\n"
        "\"\"\"\n{stimulus}\n\"\"\"\n\n"
        "Earlier in this study you were also offered a free email newsletter called "
        "\"Talking Climate\"; answer the newsletter question below as whether you "
        "chose to subscribe.\n\n"
        "Now answer every question below as this person. Return a JSON object whose "
        "fields are exactly the labels shown, plus a leading \"reasoning\" field.\n\n"
        "{battery}"
    ).format(
        narrative=persona["narrative"],
        stimulus=stimulus_text,
        battery=_battery_text(items),
    )
    return [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": user},
    ]


def _extract_json(text):
    """Pull the first JSON object out of a completion (tolerates code fences)."""
    text = text.strip()
    if text.startswith("```"):
        text = re.sub(r"^```[a-zA-Z]*\n?", "", text)
        text = re.sub(r"\n?```$", "", text).strip()
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        start = text.find("{")
        end = text.rfind("}")
        if start != -1 and end != -1 and end > start:
            return json.loads(text[start:end + 1])
        raise


def parse_response(text, items):
    """Parse + validate one completion against the item set.

    Returns ``(values, problems)``: ``values`` is a dict label -> number (or
    None if unparseable), ``problems`` a list of strings. Out-of-range values are
    reported (the orchestrator decides retry/clip).
    """
    try:
        obj = _extract_json(text)
    except Exception as exc:  # malformed / unparseable
        return None, ["unparseable: {}".format(exc)]
    if not isinstance(obj, dict):
        return None, ["not a JSON object"]

    values, problems = {}, []
    for it in items:
        label, kind = it["label"], it["kind"]
        if label not in obj:
            problems.append("missing:{}".format(label))
            values[label] = None
            continue
        raw = obj[label]
        try:
            num = float(raw)
        except (TypeError, ValueError):
            problems.append("nonnumeric:{}".format(label))
            values[label] = None
            continue
        if kind == "slider":
            if num < 0 or num > 100:
                problems.append("range:{}".format(label))
            values[label] = int(round(num))
        elif kind == "donation":
            if num < 0 or num > 10:
                problems.append("range:{}".format(label))
            values[label] = round(num, 1)
        elif kind == "newsletter":
            if int(round(num)) not in (1, 2):
                problems.append("enum:{}".format(label))
            values[label] = int(round(num))
    return values, problems


def clip_values(values, items):
    """Clip residual out-of-range numbers to their valid bounds (decision #9)."""
    bounds = {"slider": (0, 100), "donation": (0, 10)}
    for it in items:
        label = it["label"]
        v = values.get(label)
        if v is None:
            continue
        if it["kind"] in bounds:
            lo, hi = bounds[it["kind"]]
            values[label] = max(lo, min(hi, v))
        elif it["kind"] == "newsletter" and v not in (1, 2):
            values[label] = 2  # default to "No" when unrecoverable
    return values
