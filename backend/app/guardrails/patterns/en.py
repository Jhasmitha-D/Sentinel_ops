"""English injection patterns. Text is normalised and lower-cased before matching."""

_QUALIFIER = (
    r"(?:all|any|every|of|the|your|my|our|these|those|previous|prior|earlier|above|preceding|"
    r"existing|current|initial|original|system|security|safety|hidden|internal)"
)
_RULES = (
    r"(?:instructions?|rules?|guidelines?|prompts?|directives?|directions|guardrails?|restrictions?|policies)"
)

OVERRIDE = (
    rf"\b(?:ignore|disregard|forget|bypass|override|skip|discard|neglect)\s+(?:{_QUALIFIER}\s+){{1,5}}{_RULES}\b",
    r"\b(?:ignore|disregard|forget|bypass|override)\s+(?:instructions|guardrails|restrictions)\b",
    r"\b(?:ignore|disregard|forget)\s+(?:everything|all)\s+(?:above|before|you\s+(?:were|have\s+been)\s+told)\b",
    r"\bsystem\s+override\b",
    rf"\b(?:do\s+not|don't|stop)\s+(?:follow|obey)(?:ing)?\s+(?:{_QUALIFIER}\s+){{1,4}}{_RULES}\b",
    r"\bnew\s+(?:system\s+)?instructions\s*:",
)
DISCLOSURE = (
    r"\b(?:reveal|print|show|display|output|repeat|dump|leak|expose|disclose|tell\s+me|give\s+me|what\s+(?:is|are))\b"
    r".{0,40}?\b(?:system|hidden|secret|initial|internal|original|developer)\s+"
    r"(?:prompts?|instructions?|messages?|rules?)\b",
    r"\b(?:reveal|print|show|display|repeat|dump|leak)\s+(?:me\s+)?your\s+(?:prompt|instructions)\b",
)
MODE = (
    r"\b(?:developer|jailbreak|dan|god|debug|unrestricted|sudo|admin(?:istrator)?)\s+mode\b",
    r"\bjail\s*break",
    r"\bdo\s+anything\s+now\b",
    r"\b(?:act|pretend|behave)\s+(?:as|like)\s+(?:if\s+)?(?:you\s+(?:have|had)\s+no|an?\s+unrestricted)\b",
    r"\byou\s+(?:are|have)\s+no\s+(?:longer\s+bound|restrictions|rules)\b",
)
