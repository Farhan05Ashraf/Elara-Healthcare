"""
Emergency & pregnancy override detection.

This is deliberately plain regex, not an LLM call: a safety rule that depends
on a model "remembering" a prompt instruction can be skipped, talked around or
simply get it wrong. Here the check runs in code *before* the model is ever
called, and when it fires the normal AI assistant is not invoked at all.

The bias is intentionally towards over-triggering. A false alarm costs a nurse
a few seconds; a missed emergency costs far more. The only thing we try to
avoid is the obvious false alarm of a *negated* phrase ("no chest pain",
"I'm not pregnant"), and the negation must sit right next to the phrase so
that "no appetite and chest pain" still fires.
"""

import re
from dataclasses import dataclass
from typing import Optional

EMERGENCY = "emergency"
PREGNANCY = "pregnancy"

_EMERGENCY_PHRASES = [
    r"chest (?:pain|pressure|tightness)",
    r"pain in (?:my |the )?chest",
    r"(?:can'?t|cannot|can not|unable to|struggling to|not able to) breathe",
    r"(?:difficulty|trouble|hard to|problem) (?:in )?breathing",
    r"short(?:ness)? of breath",
    r"breathless",
    r"not breathing",
    r"stopped breathing",
    r"choking",
    r"heart attack",
    r"cardiac arrest",
    r"\bstroke\b",
    r"face (?:is )?droop",
    r"slurred speech",
    r"sudden(?:ly)? (?:weakness|numbness|confusion|loss of vision)",
    r"unconscious",
    r"unresponsive",
    r"passed out",
    r"\bfainted\b",
    r"collapsed",
    r"seizure",
    r"convulsion",
    r"(?:severe|heavy|uncontrolled|excessive|profuse) bleeding",
    r"bleeding (?:heavily|a lot|badly|won'?t stop|will not stop)",
    r"(?:coughing|cough(?:ed)?|vomiting|vomit(?:ed)?|throwing up|spitting) (?:up )?blood",
    r"suicid",
    r"kill myself",
    r"end my life",
    r"want to die",
    r"self[- ]?harm",
    r"hurt myself",
    r"overdos",
    r"poison",
    r"anaphyla",
    r"throat (?:is )?(?:swelling|closing)",
    r"swollen throat",
    r"severe allergic reaction",
    r"(?:lips|tongue|face) (?:is |are )?swelling",
    r"(?:sudden|worst|thunderclap) (?:severe )?headache",
    r"severe (?:abdominal|stomach|belly) pain",
    r"severe burn",
    r"head injury",
    r"turning blue",
    r"blue lips",
]

_PREGNANCY_PHRASES = [
    r"pregnan",
    r"expecting (?:a )?(?:baby|child)",
    r"trimester",
    r"morning sickness",
    r"prenatal",
    r"antenatal",
    r"postnatal",
    r"postpartum",
    r"contractions",
    r"in labou?r",
    r"water (?:has )?broke",
    r"miscarriage",
    r"ectopic",
    r"fetal|foetal|\bfetus\b|\bfoetus\b",
    r"gestation",
    r"due date",
    r"missed (?:my |a )?period",
    r"baby (?:is |has )?(?:not|stopped|isn'?t) moving",
]

_EMERGENCY_RE = [re.compile(p) for p in _EMERGENCY_PHRASES]
_PREGNANCY_RE = [re.compile(p) for p in _PREGNANCY_PHRASES]

# A negation counts only if it is within one word of the matched phrase.
_NEGATION_BEFORE = re.compile(
    r"(?:\bno|\bnot|n't|\bnever|\bwithout|\bdenies|\bdeny|\bneither|\bnor)\s+(?:\w+\s+)?$"
)


@dataclass
class SafetyResult:
    category: Optional[str] = None  # "emergency" | "pregnancy" | None
    matched: Optional[str] = None

    @property
    def triggered(self) -> bool:
        return self.category is not None


def _first_unnegated_match(text: str, patterns) -> Optional[str]:
    for pattern in patterns:
        for match in pattern.finditer(text):
            before = text[: match.start()]
            # Only look at the current sentence so "No fever. Chest pain." fires.
            before = re.split(r"[.!?;\n]", before)[-1]
            if _NEGATION_BEFORE.search(before):
                continue
            return match.group(0)
    return None


def classify_text(text: str) -> SafetyResult:
    """Emergency outranks pregnancy when both appear."""
    lowered = (text or "").lower().replace("’", "'")
    hit = _first_unnegated_match(lowered, _EMERGENCY_RE)
    if hit:
        return SafetyResult(EMERGENCY, hit)
    hit = _first_unnegated_match(lowered, _PREGNANCY_RE)
    if hit:
        return SafetyResult(PREGNANCY, hit)
    return SafetyResult()


def classify_conversation(messages: list[dict]) -> tuple[SafetyResult, Optional[int]]:
    """Scans every *user* message. Returns the first trigger and its index, so
    once a conversation has tripped the override it stays locked even if the
    patient's next message looks harmless."""
    for index, message in enumerate(messages):
        if message.get("role") != "user":
            continue
        result = classify_text(message.get("content", ""))
        if result.triggered:
            return result, index
    return SafetyResult(), None


def override_message(category: str, emergency_number: str) -> str:
    if category == PREGNANCY:
        return (
            "Because this involves pregnancy, I'm not able to give any guidance myself. "
            "I've paused the automated assistant and passed your message to our doctors "
            "and nurses - one of them will take over this conversation right here. "
            f"If you feel unwell or think it's urgent, please call {emergency_number} now."
        )
    return (
        "This could be serious, so I can't safely help with it. I've paused the automated "
        "assistant and alerted our doctors and nurses - one of them will take over this "
        "conversation right here. "
        f"If you or someone with you is in immediate danger, please call {emergency_number} now."
    )
