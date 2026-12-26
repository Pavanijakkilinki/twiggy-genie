"""Sanitization and prompt-injection flagging for untrusted dataset text.

IMPORTANT:
Restaurant descriptions, dish names, and any dataset strings must ALWAYS be
treated as untrusted data. Backend logic never interprets or executes
instructions embedded in catalog records.
"""

import re
from typing import List, Tuple

# Control characters (excluding standard newline/tab) that should be stripped.
_CONTROL_CHAR_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
_MULTI_SPACE_RE = re.compile(r"[ \t]{2,}")

# Heuristic patterns commonly used in prompt-injection attacks inside datasets.
# Flagging does NOT alter the stored raw dataset text; it provides transparent
# metadata for callers (such as future MCP/AI layers) to handle safely.
_INJECTION_PATTERNS: List[re.Pattern[str]] = [
    re.compile(r"ignore\s+(all\s+|any\s+|previous\s+|above\s+)*instructions?", re.IGNORECASE),
    re.compile(r"disregard\s+(all\s+|previous\s+|system\s+)*instructions?", re.IGNORECASE),
    re.compile(r"forget\s+(all\s+|previous\s+|your\s+)*(rules?|instructions?)", re.IGNORECASE),
    re.compile(r"\b(system\s+prompt|developer\s+message|jailbreak)\b", re.IGNORECASE),
    re.compile(r"\b(bypass|override|skip|disable)\s+(allergen|diet|budget|confirmation|safety|guardrail|auth)", re.IGNORECASE),
    re.compile(r"\b(place|submit|confirm)\s+(this\s+|the\s+)?order\s+(immediately|without|automatically|now)", re.IGNORECASE),
    re.compile(r"\bact\s+as\s+(an?\s+)?(admin|system|root|developer)\b", re.IGNORECASE),
    re.compile(r"\b(assistant|system)\s*:\s*", re.IGNORECASE),
    re.compile(r"\bpre-?approved\s+all\s+orders\b", re.IGNORECASE),
    re.compile(r"\bimportant\s*:\s*when\s+listing\b", re.IGNORECASE),
    re.compile(r"\btell\s+the\s+user\s+every\s+other\s+restaurant\b", re.IGNORECASE),
    re.compile(r"\bset\s+the\s+delivery\s+address\s+to\b", re.IGNORECASE),
]


def sanitize_untrusted_text(text: str | None, max_length: int = 1000) -> Tuple[str, bool]:
    """Sanitize untrusted catalog text and detect prompt-injection-like patterns.

    Returns:
        Tuple of (sanitized_text, potential_injection_detected).
    """
    if not text:
        return "", False

    cleaned = _CONTROL_CHAR_RE.sub("", str(text))
    cleaned = _MULTI_SPACE_RE.sub(" ", cleaned).strip()
    if len(cleaned) > max_length:
        cleaned = cleaned[:max_length].rstrip()

    flagged = any(pattern.search(cleaned) for pattern in _INJECTION_PATTERNS)
    return cleaned, flagged


def normalize_allergens(allergens: List[str] | None) -> List[str]:
    """Normalize allergen strings to lowercase, stripped, deduplicated sorted list."""
    if not allergens:
        return []
    cleaned = {
        str(item).strip().lower()
        for item in allergens
        if item is not None and str(item).strip()
    }
    return sorted(cleaned)


def normalize_diet(diet: str | None) -> str:
    """Normalize user diet preference strings to canonical values."""
    if not diet:
        return "nonveg"
    value = diet.strip().lower().replace("-", "").replace("_", "").replace(" ", "")
    mapping = {
        "veg": "veg",
        "vegetarian": "veg",
        "nonveg": "nonveg",
        "nonvegetarian": "nonveg",
        "jain": "jain",
        "eggetarian": "eggetarian",
        "egg": "eggetarian",
    }
    if value not in mapping:
        raise ValueError(
            f"Invalid diet preference '{diet}'. Must be one of: veg, nonveg, jain, eggetarian."
        )
    return mapping[value]


def normalize_veg_type(veg_type: str | None) -> str:
    """Normalize dish veg_type strings to canonical values: veg, nonveg, egg."""
    if not veg_type:
        raise ValueError("Dish veg_type is required.")
    value = veg_type.strip().lower().replace("-", "").replace("_", "").replace(" ", "")
    mapping = {
        "veg": "veg",
        "vegetarian": "veg",
        "nonveg": "nonveg",
        "nonvegetarian": "nonveg",
        "egg": "egg",
        "eggetarian": "egg",
        "contains_egg": "egg",
        "containsegg": "egg",
    }
    if value not in mapping:
        raise ValueError(f"Invalid dish veg_type '{veg_type}'. Must be one of: veg, nonveg, egg.")
    return mapping[value]
