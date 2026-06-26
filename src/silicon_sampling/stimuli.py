"""Stimulus texts: 16 interventions + 3 control fillers (decision #12).

- Interventions: parsed verbatim from ``survey/questionnaire.txt`` by their
  ``### Title`` headers (titles match submission_spec exactly).
- Control fillers: extracted from ``survey/survey.json`` (they are absent from
  questionnaire.txt), HTML stripped to plain text. A control respondent is shown
  a randomly-assigned one of the three, mirroring the instrument's control
  randomizer.
"""

import html
import json
import os
import re

# The 16 intervention titles, in submission_spec order. Used to validate that
# the questionnaire parse found exactly these (no more, no fewer).
INTERVENTION_TITLES = [
    "Corporate reliance", "Social justice", "Interview Prof. Maraun", "Funding",
    "Oil industry misinformation", "Measurement & modeling (1)",
    "Former skeptics", "High public trust", "Measurement & modeling (2)",
    "Peer-review", "Scientist community helpers", "Consensus",
    "Portrait Prof. Cherry", "Model accuracy", "Interview Prof. Sebille",
    "Extreme weather predictions",
]

# Control filler key -> the title string to find inside survey.json QuestionText.
FILLER_TITLES = {
    "control neckties": "The History of Neckties",
    "control baseball": "The Rules of Baseball",
    "control dances": "Different Types of Dances",
}

EXTREME_WEATHER = "Extreme weather predictions"

# State -> Extreme-weather risk case, from the stimulus's own assignment logic.
# (Case 4 is the no-state fallback; unused when a state is set.) Keys match
# personas.STATE_POP_SHARE exactly (note "Washington, D.C." vs the state
# "Washington").
_EW_CASE_STATES = {
    1: ["Alabama", "Arkansas", "Delaware", "Florida", "Georgia", "Illinois",
        "Indiana", "Iowa", "Kansas", "Kentucky", "Louisiana", "Maryland",
        "Mississippi", "Missouri", "Nebraska", "North Carolina", "North Dakota",
        "Ohio", "Oklahoma", "Pennsylvania", "South Carolina", "South Dakota",
        "Tennessee", "Texas", "Virginia", "West Virginia", "Washington, D.C."],
    2: ["Alaska", "Arizona", "California", "Colorado", "Idaho", "Montana",
        "Nevada", "New Mexico", "Oregon", "Utah", "Washington", "Wyoming",
        "Hawaii"],
    3: ["Connecticut", "Maine", "Massachusetts", "Michigan", "Minnesota",
        "New Hampshire", "New Jersey", "New York", "Rhode Island", "Vermont",
        "Wisconsin"],
}
STATE_TO_CASE = {s: c for c, ss in _EW_CASE_STATES.items() for s in ss}
CASE_LABEL = {
    1: "states with high or recurrent flood risk",
    2: "states with high or increasing wildfire risk",
    3: "states with severe cold, snow, ice, or blizzards",
}

# Author / Qualtrics scaffolding to remove from stimulus prose (decision: present
# the respondent-facing message, not the instrument's authoring annotations).
_INLINE_MARKERS = [
    re.compile(r"\[[^\]]*\bslider\b[^\]]*\]", re.I),       # [Slider 0 to 100]
    re.compile(r"\[\s*0\s*-\s*100\s*slider\s*\]", re.I),   # [0-100 slider]
    re.compile(r"\[randomize[^\]]*\]", re.I),
    re.compile(r"\[[^\]]*not displayed to participants[^\]]*\]", re.I),
]
_LINE_MARKERS = [
    re.compile(r"^\s*[—\-–]{0,2}\s*page\s*break\s*[—\-–.]{0,3}\s*$", re.I),
    re.compile(r"^\s*correct answers:\s*$", re.I),
    re.compile(r"^\s*feedback:.*$", re.I),
    re.compile(r"^\s*(?:I{1,3}|IV)\.\s*stimulus.*$", re.I),  # 'II. STIMULUS'
    re.compile(r"^\s*intervention\s+page\s+\d.*$", re.I),
    re.compile(r"^\s*\d{1,3}%\s*$"),                          # isolated answer keys
]


def _strip_markers(text):
    """Remove author/Qualtrics scaffolding while preserving respondent-facing
    prose, Sources lists, and interim elicitation prompts."""
    for rx in _INLINE_MARKERS:
        text = rx.sub("", text)
    kept = [ln for ln in text.split("\n") if not any(rx.match(ln) for rx in _LINE_MARKERS)]
    text = "\n".join(kept)
    text = re.sub(r"[ \t]+\n", "\n", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def _strip_html(raw):
    """Qualtrics HTML -> plain text: drop tags, unescape entities, tidy space."""
    text = raw.replace("<br />", "\n").replace("<br/>", "\n").replace("<br>", "\n")
    text = re.sub(r"</p>", "\n\n", text)
    text = re.sub(r"<[^>]+>", "", text)
    text = html.unescape(text)
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def load_interventions(questionnaire_path):
    """Return {title: verbatim stimulus text} for the 16 interventions."""
    with open(questionnaire_path, encoding="utf-8") as fh:
        full = fh.read()
    # The stimulus texts live after the CONDITIONS banner.
    marker = "CONDITIONS — stimulus texts"
    idx = full.find(marker)
    body = full[idx:] if idx != -1 else full
    # Split on lines that are exactly "### Title".
    parts = re.split(r"(?m)^###[ \t]+(.+?)[ \t]*$", body)
    # parts = [pre, title1, text1, title2, text2, ...]
    out = {}
    for i in range(1, len(parts) - 1, 2):
        title = parts[i].strip()
        text = parts[i + 1].strip()
        out[title] = text
    missing = [t for t in INTERVENTION_TITLES if t not in out]
    extra = [t for t in out if t not in INTERVENTION_TITLES]
    if missing or extra:
        raise ValueError(
            "intervention parse mismatch in {}:\n  missing: {}\n  extra: {}"
            .format(questionnaire_path, missing, extra)
        )
    return {t: out[t] for t in INTERVENTION_TITLES}


def load_fillers(survey_json_path):
    """Return {filler_key: plain-text filler} for the 3 control passages."""
    with open(survey_json_path, encoding="utf-8") as fh:
        survey = json.load(fh)
    elements = survey.get("SurveyElements", survey) if isinstance(survey, dict) else survey
    # Collect every QuestionText string in the file.
    found = {}
    def walk(node):
        if isinstance(node, dict):
            qt = node.get("QuestionText")
            if isinstance(qt, str):
                for key, title in FILLER_TITLES.items():
                    if title in qt and key not in found:
                        found[key] = _strip_html(qt)
            for v in node.values():
                walk(v)
        elif isinstance(node, list):
            for v in node:
                walk(v)
    walk(elements)
    missing = [k for k in FILLER_TITLES if k not in found]
    if missing:
        raise ValueError(
            "control filler(s) not found in {}: {}".format(survey_json_path, missing)
        )
    return found


def parse_extreme_weather(raw):
    """Parse the 'Extreme weather predictions' blob into the respondent-facing
    pieces: the Page-2 'ELSE' lead-in template (with [STATE]/[CASE] slots) and the
    four Page-3 case passages. Drops the assignment logic, state picker, and the
    '[not displayed to participants]' reference blocks."""
    after = raw.split("Intervention page 3", 1)
    body = after[1] if len(after) > 1 else raw
    body = re.split(r"References\s*\[not displayed", body, 1)[0]
    body = re.split(r"\[not displayed to participants\]", body, 1)[0]

    parts = re.split(r"(?m)^\s*Case\s+(\d)\s*$", body)
    cases = {}
    for i in range(1, len(parts) - 1, 2):
        cases[int(parts[i])] = _strip_markers(parts[i + 1])

    m = re.search(r"ELSE:\s*(.*?)(?:\n\s*\n|Intervention page 3)", raw, re.S)
    page2 = _strip_markers(m.group(1)) if m else (
        "Please read the text on the following page carefully. It describes a "
        "real project in the U.S. helping communities prepare for extreme weather.")
    return {"page2": page2, "cases": cases}


def build_extreme_weather(state, ew):
    """Build the state-matched Extreme-weather stimulus for a persona's state."""
    case = STATE_TO_CASE[state]
    intro = ew["page2"].replace("[STATE]", state).replace("[CASE]", CASE_LABEL[case])
    return intro.strip() + "\n\n" + ew["cases"][case]


def load_all(survey_dir):
    """Load interventions + fillers, with author/Qualtrics scaffolding stripped.

    Returns a dict ``stimulus_key -> cleaned text`` for the 15 non-state
    interventions + the 3 control fillers, plus ``stim['__ew__']`` holding the
    parsed Extreme-weather pieces (resolved per persona via
    ``resolve_stimulus``). Use ``resolve_stimulus(persona, stim)`` rather than
    indexing directly, so the state-matched Extreme-weather case is built.
    """
    interventions = load_interventions(os.path.join(survey_dir, "questionnaire.txt"))
    fillers = load_fillers(os.path.join(survey_dir, "survey.json"))
    stim = {}
    for title, text in interventions.items():
        if title == EXTREME_WEATHER:
            stim["__ew__"] = parse_extreme_weather(text)
        else:
            stim[title] = _strip_markers(text)
    for key, text in fillers.items():
        stim[key] = _strip_markers(text)
    return stim


def resolve_stimulus(persona, stim):
    """Return the exact stimulus text a persona is shown (state-matched for the
    Extreme-weather arm)."""
    if persona["condition"] == EXTREME_WEATHER:
        return build_extreme_weather(persona["state"], stim["__ew__"])
    return stim[persona["stimulus_key"]]
