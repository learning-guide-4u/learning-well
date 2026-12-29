"""Hides secrets and personal details in text before it is stored."""

import re
from collections.abc import Iterable, Mapping

HIDDEN = "[hidden]"
MIN_SECRET_LENGTH = 8

_SECRET_NAME = re.compile(r"KEY|TOKEN|SECRET|PASSWORD")

# When in doubt we hide. An order number that looks like a card number is hidden too.
_PATTERNS = [
    # Known key formats, and signed tokens
    re.compile(r"\b(?:sk-|gsk_|xai-|ghp_|github_pat_|AIza|xox[abp]-)[\w-]{8,}"),
    re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
    re.compile(r"\beyJ[\w-]+\.[\w-]+\.[\w-]+"),
    # "Bearer abc", "password: abc", "cvv 123"
    re.compile(r"(?i)\bbearer\s+[^\s\"',;]+"),
    re.compile(r"(?i)(?:password|secret|token|api[_-]?key)[\"']?\s*[:=]\s*[\"']?[^\s\"',;]+"),
    re.compile(r"(?i)\bcvv\W{0,3}\d{3,4}\b"),
    # Email addresses
    re.compile(r"(?<![\w.+-])[\w.+-]+@[\w-]+(?:\.[\w-]+)+"),
    # Bank account (IBAN), Indian tax number (PAN) and passport number
    re.compile(r"\b[A-Z]{2}\d{2}(?: ?[A-Z0-9]{4}){3,7}(?: ?[A-Z0-9]{1,3})?\b"),
    re.compile(r"\b[A-Z]{5}\d{4}[A-Z]\b"),
    re.compile(r"\b[A-Z]\d{7}\b"),
    # Ten or more digits in any script: cards, phones and identity numbers, but not dates
    re.compile(r"(?<![\w.,-])(?!\d{4}-\d{2}-\d{2}(?!\d))\+?\d(?:[ \u00a0()-]{0,2}\d){9,}(?!\w)"),
]


def find_secrets(environment: Mapping[str, str]) -> list[str]:
    """Return the values of all variables whose name says they are secret."""
    return [value for name, value in environment.items() if _SECRET_NAME.search(name)]


def without_secrets(environment: Mapping[str, str]) -> dict[str, str]:
    """Return the variables that another program may see."""
    return {
        name: value
        for name, value in environment.items()
        if not _SECRET_NAME.search(name.upper()) and not name.upper().startswith("LUMI_")
    }


class Redactor:
    """Replaces known secrets, and anything that looks sensitive, with [hidden]."""

    def __init__(self, secrets: Iterable[str] = ()) -> None:
        self._secrets: list[str] = []
        self.add(secrets)

    def add(self, secrets: Iterable[str]) -> None:
        """Hide these too, such as a key that was added while Lumi runs."""
        long_enough = {secret for secret in secrets if len(secret) >= MIN_SECRET_LENGTH}
        self._secrets = sorted({*self._secrets, *long_enough}, key=len, reverse=True)

    def redact(self, text: str) -> str:
        for secret in self._secrets:
            text = text.replace(secret, HIDDEN)
        for pattern in _PATTERNS:
            text = pattern.sub(HIDDEN, text)
        return text
