"""The companies that offer language models, their models and prices, and the user's keys.

Nearly every provider understands one of two languages: that of Anthropic or that of OpenAI. So a
provider is only a name, an address and the name of its key. To support one more, add one line.
"""

import re
from collections.abc import Callable, Mapping
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Literal
from urllib.parse import urlsplit

from app.core.settings import load_environment

PRICES_CHECKED = "2026-12-29"
MILLION = 1_000_000


@dataclass(frozen=True)
class Provider:
    id: str
    name: str
    url: str
    key_names: tuple[str, ...]
    """The variables in .env that can hold the key. The first one is the usual name."""
    language: Literal["anthropic", "openai"] = "openai"


@dataclass(frozen=True)
class Price:
    """What a million tokens cost, in millionths of a dollar, so that every sum is exact."""

    input: int
    output: int
    cached: int | None = None
    """For input that the provider still remembers from the call before."""
    long: tuple[int, Price] | None = None
    """Some models cost more for a whole call if its input has more tokens than this."""

    def cost(self, input_tokens: int, output_tokens: int, cached_tokens: int = 0) -> int:
        """Return the cost in millionths of a millionth of a dollar."""
        if self.long and input_tokens > self.long[0]:
            return self.long[1].cost(input_tokens, output_tokens, cached_tokens)
        cached = self.input if self.cached is None else self.cached
        fresh = input_tokens - cached_tokens
        return fresh * self.input + cached_tokens * cached + output_tokens * self.output


def dollars(input: float, output: float, cached: float | None = None) -> Price:
    """A price as the providers write it, in dollars for a million tokens."""
    return Price(
        round(input * MILLION),
        round(output * MILLION),
        None if cached is None else round(cached * MILLION),
    )


def _tiered(short: Price, above: int, long: Price) -> Price:
    return Price(short.input, short.output, short.cached, (above, long))


@dataclass(frozen=True)
class Model:
    id: str
    """The provider and the provider's own name for the model, such as anthropic/claude-opus-5-6."""
    price: Price
    context: int
    """How many tokens it can take in at once."""
    level: int | None = None
    """How strong it is among the models of its provider: 1 is quick and cheap, 3 the strongest."""
    is_on: bool = True
    is_own: bool = False
    """The user added or changed it."""

    @property
    def provider_id(self) -> str:
        return self.id.partition("/")[0]

    @property
    def name(self) -> str:
        return self.id.partition("/")[2]


ANTHROPIC = Provider(
    "anthropic", "Anthropic", "https://api.anthropic.com", ("ANTHROPIC_API_KEY",), "anthropic"
)
GOOGLE_URL = "https://generativelanguage.googleapis.com/v1beta/openai"
# When the user has not chosen a model, Lumi takes the first provider in this order with a key.
PROVIDERS = (
    ANTHROPIC,
    Provider("openai", "OpenAI", "https://api.openai.com/v1", ("OPENAI_API_KEY",)),
    Provider("google", "Google Gemini", GOOGLE_URL, ("GOOGLE_API_KEY", "GEMINI_API_KEY")),
    Provider("mistral", "Mistral", "https://api.mistral.ai/v1", ("MISTRAL_API_KEY",)),
    Provider("xai", "xAI", "https://api.x.ai/v1", ("XAI_API_KEY",)),
    Provider("deepseek", "DeepSeek", "https://api.deepseek.com/v1", ("DEEPSEEK_API_KEY",)),
    Provider("groq", "Groq", "https://api.groq.com/openai/v1", ("GROQ_API_KEY",)),
    Provider("together", "Together AI", "https://api.together.xyz/v1", ("TOGETHER_API_KEY",)),
    Provider("openrouter", "OpenRouter", "https://openrouter.ai/api/v1", ("OPENROUTER_API_KEY",)),
)

# One line in .env for a key of any provider. Lumi sees by its form whose key it is.
ANY_KEY, ANY_PROVIDER = "LLM_API_KEY", "LLM_PROVIDER"
# Some keys come with an address, such as that of a company, and with the names of their models.
ANY_URL, ANY_MODEL = "LLM_BASE_URL", "LLM_MODEL"
KEY_FORMS = (
    ("anthropic", re.compile(r"sk-ant-")),
    ("openrouter", re.compile(r"sk-or-")),
    ("openai", re.compile(r"sk-(proj|svcacct|admin)-|sk-\w*T3BlbkFJ")),
    ("google", re.compile(r"AIza|AQ\.")),
    ("groq", re.compile(r"gsk_")),
    ("xai", re.compile(r"xai-")),
    ("together", re.compile(r"tgp_v1_")),
)
"""Only forms that a single company uses, so that a key is never sent to another one."""
KEY_NAMES = (
    ANY_KEY,
    ANY_PROVIDER,
    ANY_URL,
    ANY_MODEL,
    *(name for provider in PROVIDERS for name in provider.key_names),
)

# These two have no fixed address. The user writes it into .env, and it may be on this computer.
OLLAMA_URL = "OLLAMA_URL"
CUSTOM_URL, CUSTOM_KEY, CUSTOM_NAME = "CUSTOM_LLM_URL", "CUSTOM_LLM_API_KEY", "CUSTOM_LLM_NAME"

# From the price pages of Anthropic, OpenAI and Google. For the others, from the public price list
# of the LiteLLM project. The user can correct every price on the Models screen.
MODELS = (
    Model("anthropic/claude-opus-5-6", dollars(4, 20, 0.2), 1_000_000, 3),
    Model("anthropic/claude-sonnet-5-6", dollars(2, 10, 0.1), 1_000_000, 2),
    Model(
        "anthropic/claude-haiku-5-5",
        _tiered(dollars(0.1, 0.5, 0.01), 100_000, dollars(0.5, 2.5, 0.05)),
        1_000_000,
        1,
    ),
    Model(
        "openai/gpt-6.2-sol",
        _tiered(dollars(2, 10, 0.1), 272_000, dollars(4, 15, 0.2)),
        922_000,
        2,
    ),
    Model(
        "openai/gpt-6.3-astra",
        _tiered(dollars(8, 40, 0.4), 272_000, dollars(16, 60, 0.8)),
        922_000,
        3,
    ),
    Model(
        "openai/gpt-6-luna",
        _tiered(dollars(0.1, 0.5, 0.01), 272_000, dollars(0.2, 0.75, 0.02)),
        922_000,
        1,
    ),
    Model("google/gemini-4-hydrogen", dollars(1.5, 7.5, 0.075), 1_048_576, 2),
    Model("google/gemini-4-carbon", dollars(4, 20, 0.2), 1_048_576, 3),
    Model("google/gemini-3.5-flash-lite", dollars(0.3, 2.5, 0.03), 1_048_576, 1),
    Model("mistral/mistral-large-4", dollars(0.7, 2.1, 0.07), 1_048_576, 3),
    Model("mistral/mistral-5-flash", dollars(0.21, 0.6, 0.025), 1_048_576, 1),
    Model(
        "xai/grok-4.7",
        _tiered(dollars(2, 6, 0.5), 200_000, dollars(4, 12, 1)),
        500_000,
        3,
    ),
    Model("deepseek/deepseek-v4-pro", dollars(1.32, 3.96, 0.044), 1_000_000, 3),
    Model("deepseek/deepseek-flash", dollars(0.3, 1.2, 0.006), 1_000_000, 1),
    Model("groq/openai/gpt-oss-120b", dollars(0.33, 0.71, 0.165), 131_072, 2),
)


class KeyRing:
    """Knows the user's keys. It reads .env again when the file changes, so no restart is needed.

    Keys stay inside this object and the calls to their provider. Nothing else may show them.
    """

    def __init__(self, environment: Mapping[str, str], home: Path | None = None) -> None:
        self._environment = environment
        self._home = home
        self._stamp = self._read_stamp()
        self.listeners: list[Callable[[Mapping[str, str]], None]] = []

    def __repr__(self) -> str:
        return "KeyRing()"

    def refresh(self) -> bool:
        """Read .env again if it was changed. Return whether it was."""
        stamp = self._read_stamp()
        if self._home is None or stamp == self._stamp:
            return False
        try:
            self._environment = load_environment(self._home)
        except OSError, UnicodeDecodeError:
            return False  # An editor is writing the file. Try again next time.
        self._stamp = stamp
        for listener in self.listeners:
            listener(self._environment)
        return True

    def providers(self) -> list[Provider]:
        """List all providers, also those without a key."""
        extra = []
        if url := _checked_url(self._environment.get(OLLAMA_URL, "")):
            extra.append(Provider("ollama", "Ollama, on this computer", url, ()))
        if url := _checked_url(self._read(ANY_URL) or self._read(CUSTOM_URL)):
            name = self._environment.get(CUSTOM_NAME, "Your own provider")
            extra.append(Provider("custom", name, url, (CUSTOM_KEY,)))
        return [*PROVIDERS, *extra]

    def provider(self, provider_id: str) -> Provider | None:
        return next((p for p in self.providers() if p.id == provider_id), None)

    def main(self) -> str:
        """Return the id of the provider whose key is in the line for any key, or nothing."""
        if url := self._read(ANY_URL):  # The key belongs to this address and to no other.
            return "custom" if _checked_url(url) else ""
        key = self._read(ANY_KEY)
        if not key:
            return ""
        if named := self._read(ANY_PROVIDER).lower():
            return named if self.provider(named) else ""
        return next((provider_id for provider_id, form in KEY_FORMS if form.match(key)), "")

    def problem(self) -> str:
        """Say why the key in the line for any key cannot be used, or return nothing."""
        if (url := self._read(ANY_URL)) and not _checked_url(url):
            return f"The address in {ANY_URL} must begin with https://, so the key was not sent."
        if not self._read(ANY_KEY) or self.main():
            return ""
        known = ", ".join(provider.id for provider in self.providers())
        return (
            f"Lumi cannot tell whose key is in {ANY_KEY}, so it has not sent it anywhere. "
            f"If you got an address (base URL) with the key, add the line {ANY_URL}= with it. "
            f"Otherwise add a line such as {ANY_PROVIDER}=mistral. Possible names: {known}."
        )

    def named_models(self) -> list[Model]:
        """The models that the user wrote into .env, the first one is the default.

        If Lumi knows a model under this name, it takes its price. Otherwise the price is 0 until
        the user enters it on the Models screen.
        """
        provider_id = self.main()
        names = [name.strip() for name in self._read(ANY_MODEL).split(",")]
        if not provider_id:
            return []
        found = []
        for name in dict.fromkeys(filter(None, names)):
            short = name.rpartition("/")[2]
            known = next((m for m in MODELS if m.name.rpartition("/")[2] == short), None)
            model = known or Model("", Price(0, 0), 200_000)
            found.append(replace(model, id=f"{provider_id}/{name}"))
        return found

    def key(self, provider: Provider) -> str | None:
        """Return the key, or None if it is missing. A provider without key names needs none."""
        if provider.id == self.main():
            return self._read(ANY_KEY) or "none"
        found = (self._read(name) for name in provider.key_names)
        key = next((value for value in found if value), None)
        return key or (None if provider.key_names and provider.id != "custom" else "none")

    def ready(self) -> list[Provider]:
        """List the providers that can be used now."""
        return [provider for provider in self.providers() if self.key(provider)]

    def _read(self, name: str) -> str:
        return self._environment.get(name, "").strip()

    def _read_stamp(self) -> tuple[int, int] | None:
        try:
            info = (self._home / ".env").stat() if self._home else None
        except OSError:
            return None
        return (info.st_mtime_ns, info.st_size) if info else None


def _checked_url(text: str) -> str | None:
    """A key and the user's words may only travel encrypted, or stay on this computer."""
    url = urlsplit(text.strip())
    is_here = url.hostname in ("127.0.0.1", "localhost", "::1")
    if url.scheme == "https" or (url.scheme == "http" and is_here):
        return text.strip().rstrip("/")
    return None
