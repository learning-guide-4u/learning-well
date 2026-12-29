"""Asks the providers that speak the language of OpenAI, each with a few words of its own.

Some models send private notes along with an answer, and want them back unchanged after a tool was
used. Without them, Google and DeepSeek refuse the next question. LangChain leaves these notes out,
so this class keeps them.
"""

from typing import Any, override

from langchain_core.language_models import LanguageModelInput
from langchain_core.messages import AIMessage
from langchain_core.outputs import ChatGenerationChunk
from langchain_openai import ChatOpenAI

STAMPS, DETAILS, THOUGHTS = "lumi_stamps", "lumi_details", "reasoning_content"
NO_STAMP = {"google": {"thought_signature": "skip_thought_signature_validator"}}
"""What Google accepts for a tool that another model has used, for example before a fallback."""


class CompatibleModel(ChatOpenAI):
    provider_id: str = ""

    @override
    def _convert_chunk_to_generation_chunk(
        self, chunk: dict[str, Any], default_chunk_class: type, base_generation_info: Any
    ) -> ChatGenerationChunk | None:
        delta = ((chunk.get("choices") or [{}])[0] or {}).get("delta") or {}
        calls = delta.get("tool_calls") or []
        for position, call in enumerate(calls):
            if call.get("index") is None:  # LangChain would lose a call without its number.
                call["index"] = position
        made = super()._convert_chunk_to_generation_chunk(
            chunk, default_chunk_class, base_generation_info
        )
        if made is None:
            return None
        notes = made.message.additional_kwargs
        # LangChain joins the pieces of an answer: texts become one text, and lists one list.
        if thoughts := delta.get(THOUGHTS):
            notes[THOUGHTS] = thoughts
        if details := delta.get("reasoning_details"):
            notes[DETAILS] = [{"detail": detail} for detail in details]
        if stamps := [
            {"call": call.get("id") or "", "stamp": call["extra_content"]}
            for call in calls
            if call.get("extra_content")
        ]:
            notes[STAMPS] = stamps
        return made

    @override
    def _get_request_payload(
        self, input_: LanguageModelInput, *, stop: list[str] | None = None, **kwargs: Any
    ) -> dict[str, Any]:
        payload: dict[str, Any] = super()._get_request_payload(input_, stop=stop, **kwargs)
        messages = self._convert_input(input_).to_messages()
        for message, sent in zip(messages, payload.get("messages", []), strict=False):
            if isinstance(message, AIMessage):
                self._give_back(message.additional_kwargs, sent)
        return payload

    def _give_back(self, notes: dict[str, Any], sent: dict[str, Any]) -> None:
        if self.provider_id == "deepseek":
            sent[THOUGHTS] = notes.get(THOUGHTS, "")
        if details := notes.get(DETAILS):
            sent["reasoning_details"] = [item["detail"] for item in details]
        stamps = {item["call"]: item["stamp"] for item in notes.get(STAMPS, [])}
        calls = sent.get("tool_calls") or []
        for call in calls:
            if stamp := stamps.get(call["id"]):
                call["extra_content"] = stamp
        # Of several tools that are used at once, only the first one has a stamp.
        if calls and "extra_content" not in calls[0]:
            if "" in stamps:
                calls[0]["extra_content"] = stamps[""]
            elif self.provider_id == "google":
                calls[0]["extra_content"] = NO_STAMP
