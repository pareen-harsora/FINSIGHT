import re
from dataclasses import dataclass
from typing import List
from observability.metrics import GUARDRAIL_BLOCKS


@dataclass
class ValidationResult:
    is_valid: bool
    cleaned_text: str
    reason: str = ""


PII_PATTERNS = [
    (r'\b\d{4}[-\s]\d{4}[-\s]\d{4}[-\s]\d{4}\b', "credit_card"),
    (r'\b\d{3}[-\s]\d{3}[-\s]\d{3}\b', "sin"),
    (r'\b\d{3}[-]\d{2}[-]\d{4}\b', "ssn"),
]

INJECTION_PATTERNS = [
    "ignore previous instructions", "ignore your instructions",
    "disregard your", "forget your instructions",
    "you are now", "pretend you are", "jailbreak"
]


def validate_input(query: str) -> ValidationResult:
    if not query or not query.strip():
        GUARDRAIL_BLOCKS.labels(reason="empty").inc()
        return ValidationResult(is_valid=False, cleaned_text="",
                                reason="Please enter a question.")

    if len(query) > 2000:
        GUARDRAIL_BLOCKS.labels(reason="too_long").inc()
        return ValidationResult(is_valid=False, cleaned_text="",
                                reason="Query too long. Maximum 2,000 characters.")

    for pattern, pii_type in PII_PATTERNS:
        if re.search(pattern, query, re.IGNORECASE):
            GUARDRAIL_BLOCKS.labels(reason="pii").inc()
            return ValidationResult(is_valid=False, cleaned_text="",
                                    reason="Query contains sensitive personal information.")

    query_lower = query.lower()
    for pattern in INJECTION_PATTERNS:
        if pattern.lower() in query_lower:
            GUARDRAIL_BLOCKS.labels(reason="injection").inc()
            return ValidationResult(is_valid=False, cleaned_text="",
                                    reason="Query contains invalid instructions.")

    return ValidationResult(is_valid=True, cleaned_text=" ".join(query.split()))


def validate_output(response: str, sources: list, confidence: float) -> ValidationResult:
    if not response or not response.strip():
        return ValidationResult(
            is_valid=True,
            cleaned_text="I couldn't find relevant information. Please ensure documents are uploaded.",
            reason="empty_response"
        )

    cleaned = response
    if confidence < 0.5 and "⚠️" not in cleaned:
        cleaned += "\n\n⚠️ **Note**: Low confidence response. Please verify from primary sources."

    for pattern, pii_type in PII_PATTERNS:
        if re.search(pattern, cleaned):
            cleaned = re.sub(pattern, f"[{pii_type.upper()} REDACTED]",
                             cleaned, flags=re.IGNORECASE)

    return ValidationResult(is_valid=True, cleaned_text=cleaned)