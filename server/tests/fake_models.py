"""Stand-ins for language models: one inside the program, and one that speaks over the network."""

import asyncio
import json
import threading
from collections.abc import AsyncIterator, Callable, Iterator, Mapping
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessageChunk, BaseMessage
from langchain_core.messages.tool import tool_call_chunk
from langchain_core.outputs import ChatGenerationChunk, ChatResult
from langchain_core.runnables import Runnable

from app.core.providers import Provider

type Step = str | BaseException | AIMessageChunk | float
"""Words, a failure, a whole piece, or a silence in seconds."""
type Answer = list[Step] | Callable[[list[BaseMessage]], list[Step]]


class ProviderError(Exception):
    """Has the same fields as the errors of the real libraries."""

    def __init__(self, status: int | None, kind: str = "", wait: str | None = None) -> None:
        self.status_code = status
        self.body = {"error": {"type": kind}}
        self.response = type("Response", (), {"headers": {"retry-after": wait} if wait else {}})()
        super().__init__("sk-ant-SECRET-in-a-message-of-the-provider")


def use(name: str, **values: Any) -> AIMessageChunk:
    """A model that wants to use a tool."""
    call = tool_call_chunk(name=name, args=json.dumps(values), id=f"call-{name}", index=0)
    return AIMessageChunk(content="", tool_call_chunks=[call])


def used(read: int, written: int, cached: int = 0, end: str = "end_turn") -> AIMessageChunk:
    """The last piece of an answer, with the number of tokens."""
    return AIMessageChunk(
        content="",
        response_metadata={"stop_reason": end},
        usage_metadata={
            "input_tokens": read,
            "output_tokens": written,
            "total_tokens": read + written,
            "input_token_details": {"cache_read": cached},
        },
    )


class FakeModels:
    """Gives each model a list of answers. The last one repeats."""

    def __init__(self) -> None:
        self.answers: dict[str, list[Answer]] = {}
        self.asked: list[tuple[str, list[BaseMessage], list[str]]] = []
        self.keys: list[str] = []

    def make(self, provider: Provider, key: str, name: str) -> BaseChatModel:
        self.keys.append(key)
        return _FakeModel(owner=self, name=f"{provider.id}/{name}")

    @property
    def names(self) -> list[str]:
        return [name for name, _, _ in self.asked]


class _FakeModel(BaseChatModel):
    owner: Any
    name: str

    @property
    def _llm_type(self) -> str:
        return "fake"

    def bind_tools(self, tools: Any, **options: Any) -> Runnable[Any, Any]:
        return self.bind(tools=tools)

    def _generate(self, *arguments: Any, **options: Any) -> ChatResult:
        raise NotImplementedError

    async def _astream(
        self, messages: list[BaseMessage], *arguments: Any, tools: Any = (), **options: Any
    ) -> AsyncIterator[ChatGenerationChunk]:
        self.owner.asked.append((self.name, messages, [tool.name for tool in tools]))
        answers = self.owner.answers.get(self.name) or [["Hello.", used(100, 10)]]
        answer = answers.pop(0) if len(answers) > 1 else answers[0]
        for step in answer(messages) if callable(answer) else answer:
            if isinstance(step, BaseException):
                raise step
            if isinstance(step, float):
                await asyncio.sleep(step)
                continue
            piece = AIMessageChunk(content=step) if isinstance(step, str) else step
            yield ChatGenerationChunk(message=piece)


type Handler = Callable[[str, Mapping[str, str], dict[str, Any]], tuple[int, str, str]]


@contextmanager
def fake_provider(handle: Handler) -> Iterator[str]:
    """Run a small provider on this computer. `handle` returns the status, type and body."""

    class Server(BaseHTTPRequestHandler):
        def _answer(self) -> None:
            size = int(self.headers.get("content-length") or 0)
            body = json.loads(self.rfile.read(size) or b"{}")
            headers = {name.lower(): value for name, value in self.headers.items()}
            status, kind, text = handle(self.path, headers, body)
            data = text.encode()
            self.send_response(status)
            self.send_header("content-type", kind)
            self.send_header("content-length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        do_GET = do_POST = _answer

        def log_message(self, *_: Any) -> None:
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Server)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        yield f"http://127.0.0.1:{server.server_address[1]}"
    finally:
        server.shutdown()
        server.server_close()
