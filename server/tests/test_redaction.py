import time

import pytest

from app.core.redaction import HIDDEN, Redactor, find_secrets

# Made-up keys, joined here so that no complete key-like text is in the repository.
FAKE_API_KEY = "sk-" + "FAKE-0a1b2c3d4e5f6a7b"
FAKE_ACCESS_KEY = "AKIA" + "FAKEFAKEFAKE0000"


@pytest.mark.parametrize(
    ("text", "secret"),
    [
        ("Call 90000 11111 today", "90000 11111"),
        ("Call +91 90000 11111 today", "90000 11111"),
        ("Office: 080 5550 0199.", "080 5550 0199"),
        ("Invoice accounts@vendor.example, please", "accounts@vendor.example"),
        ("Card 4111 1111 1111 1111, exp 09/27", "4111 1111 1111 1111"),
        ("Card with a typo 4111 1111 1111 1112", "1111 1112"),
        ("Order 4111111111111111 sent", "4111111111111111"),
        ("cvv 123.", "123"),
        ("Aadhaar: 1234 5678 9012.", "5678"),
        ("PAN: ABCDE1234F.", "ABCDE1234F"),
        ("Passport: Z1234567.", "Z1234567"),
        ("IBAN GB82 WEST 1234 5698 7654 32 here", "5698 7654 32"),
        ("Account १२३४ ५६७८ ९०१२ ३४५६", "५६७८"),
        (f"Use {FAKE_API_KEY}.", FAKE_API_KEY),
        (f"Use {FAKE_ACCESS_KEY}.", FAKE_ACCESS_KEY),
        ('{"password": "hunter2"}', "hunter2"),
        ("Authorization: Bearer abc.def", "abc.def"),
        ("LUMI_API_TOKEN=abc", "=abc"),
    ],
)
def test_sensitive_text_is_hidden(text: str, secret: str) -> None:
    result = Redactor().redact(text)

    assert secret not in result
    assert HIDDEN in result


@pytest.mark.parametrize(
    "text",
    [
        "The build is 3.12.4567.8901 as of Tuesday.",
        "Total 12,34,56,789.00 INR",
        "Started at 2026-03-03 21:10:44 on port 8000",
        "Meeting at 10:30 on 26/03, 388 tokens",
        "Run 019b5a3c-7d21-7c44-9f10-3b2a1c0d9e8f finished",
        "LUMI_API_TOKEN is missing",
        "प्रोजेक्ट अल्फ़ा 🚀",
    ],
)
def test_ordinary_text_is_kept(text: str) -> None:
    assert Redactor().redact(text) == text


def test_known_secrets_are_hidden_in_any_format() -> None:
    environment = {"SOME_API_KEY": "plain-words-here", "PATH": "C:\\Windows"}
    redactor = Redactor(find_secrets(environment))

    assert redactor.redact("Using plain-words-here in C:\\Windows") == (
        f"Using {HIDDEN} in C:\\Windows"
    )


@pytest.mark.parametrize("character", ["a", "1", "A", " ", "1 ", "eyJ", "a."])
def test_very_long_text_is_handled_quickly(character: str) -> None:
    started = time.perf_counter()
    Redactor().redact(character * 100_000)

    assert time.perf_counter() - started < 2
