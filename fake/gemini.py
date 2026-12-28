"""A Gemini that runs in memory: no network, no cost, and the same answer every time.

It finds the tools to call with a few rules on the text of the request, and answers
in the order of events that the real Gemini uses (see fixtures/frontend/). Asked what it
remembers ("覚えて"), it repeats what it read from the user. Asked to go slowly ("ゆっくり"), it
counts, and takes its time. Told goodbye, the live one answers and then ends its session, as the
Live API does at its time limit.
"""

import asyncio
import contextlib
import json
import re
import uuid
from collections.abc import AsyncGenerator, AsyncIterator, Iterable
from typing import Any

from google.adk.models import BaseLlm, LlmRequest, LlmResponse
from google.adk.models.base_llm_connection import BaseLlmConnection
from google.genai import types
from websockets.exceptions import ConnectionClosedOK


_GREETING = "偽モデルの応答です。"
_COUNT = [f"{number} " for number in range(1, 51)]
_PAUSE = 0.2  # seconds before each word of a slow answer
# Written again, not imported: the package loads this file, so this file cannot load the package
_NEW_MESSAGE_MARK = "The new message of the user:"
_PLACES = {"東京": "Tokyo", "サンフランシスコ": "San Francisco", "パリ": "Paris"}
# Each look-behind starts a word only once: without it a long text takes minutes
_NAME = r"(?P<name>(?<![A-Za-z])[A-Za-z]+|(?<![一-龥])[一-龥]+|(?<![ァ-ヶー])[ァ-ヶー]+)"
_PAYMENTS = [
    rf"{_NAME}(?:さん)?に(?P<amount>\d+)(?P<currency>ドル|円)",
    rf"(?<![\d.,])(?P<amount>\d+)(?P<currency>ドル|円)を{_NAME}(?:さん)?に",
    rf"(?P<currency>\$)(?P<amount>\d+) to {_NAME}",
]
_CURRENCIES = {"ドル": "USD", "$": "USD", "円": "JPY"}


class FakeGemini(BaseLlm):
    """Stands in for the Gemini model with the name `model`, and reports that name as its own."""

    async def generate_content_async(
        self, llm_request: LlmRequest, stream: bool = False
    ) -> AsyncGenerator[LlmResponse]:
        """Ask for all tools at once, and answer with a text when the results are there."""
        contents = llm_request.contents
        asked = max((i for i, content in enumerate(contents) if _user_text(content)), default=0)
        turn = contents[asked:]
        results = [result for content in turn for result in _results(content)]
        asked_text = "".join(map(_user_text, turn))
        calls = [] if results else _requested_calls(asked_text)
        parts = [types.Part(function_call=call) for call in calls]
        text = _recall(map(_user_text, contents)) or _answer(results)
        if _wants_it_slowly(asked_text):
            text = "".join(_COUNT)
            await asyncio.sleep(_PAUSE * len(_COUNT))
        yield LlmResponse(
            content=_model_content(*parts or [types.Part(text=text)]),
            finish_reason=types.FinishReason.STOP,
            usage_metadata=_no_usage(),
            model_version=self.model,
        )

    @contextlib.asynccontextmanager
    async def connect(self, llm_request: LlmRequest) -> AsyncIterator[FakeLiveConnection]:
        """Open a live conversation."""
        yield FakeLiveConnection(self.model)


class FakeLiveConnection(BaseLlmConnection):
    """Asks for one tool, waits for its result, and only then goes on, as the Live API does.

    From gemini-live-1 on, a model asks for all tools at once, can answer in several turns, and
    says after each one whether it is done.
    """

    def __init__(self, model: str) -> None:
        self._model = model
        self._heard: list[str] = []
        self._is_gemini_live_1_or_newer = model.startswith("gemini-live-")
        self._responses: asyncio.Queue[tuple[float, LlmResponse | Exception]] = asyncio.Queue()
        self._open_calls: list[types.FunctionCall] = []
        self._results: list[types.FunctionResponse] = []
        self._awaited_results = 0

    async def send_history(self, history: list[types.Content]) -> None:
        if history and history[-1].role == "user":
            await self.send_content(history[-1])

    async def send_content(self, content: types.Content) -> None:
        if text := _user_text(content):
            self._heard.append(text)
            self._open_calls = _requested_calls(text)
            self._results = []
            self._awaited_results = 0
        results = _results(content)
        self._results += results
        self._awaited_results -= len(results)
        if self._awaited_results > 0:
            return
        if not self._open_calls:
            self._speak_answer()
            if self._heard and _says_goodbye(self._heard[-1]):
                self.end_session(ConnectionClosedOK(None, None))
            return
        for _ in self._open_calls[: None if self._is_gemini_live_1_or_newer else 1]:
            self._call_next_tool()

    async def send_realtime(self, blob: types.Blob) -> None:
        """Take audio and images without an answer: the fake neither hears nor sees."""

    async def send_context_update(
        self, *, system_instruction: Any = None, tools: Any = None
    ) -> None:
        """Take a changed context: the rules of the fake do not depend on it."""

    async def receive(self) -> AsyncGenerator[LlmResponse]:
        while True:
            pause, response = await self._responses.get()
            await asyncio.sleep(pause)
            if isinstance(response, Exception):
                raise response
            yield response
            if response.turn_complete:
                return

    async def close(self) -> None:
        pass

    def end_session(self, end: Exception) -> None:
        """Close the connection from the side of the model, after what it has said so far."""
        self._responses.put_nowait((0, end))

    def _call_next_tool(self) -> None:
        call = self._open_calls.pop(0)
        self._awaited_results += 1
        call.id = f"function-call-{uuid.uuid4().int}"
        thought = types.Part(text=f"Calling {call.name}", thought=True)
        self._send(content=_model_content(thought), partial=True)
        self._send(content=_model_content(types.Part(function_call=call)))

    def _speak_answer(self) -> None:
        if self._heard and _wants_it_slowly(self._heard[-1]):
            self._speak(*_COUNT, status=types.InteractionStatus.IDLE, pause=_PAUSE)
            return
        if not self._is_gemini_live_1_or_newer:
            self._speak(_answer(self._results))
            return
        if self._results:
            self._speak(_GREETING, status=types.InteractionStatus.IN_PROGRESS)
        answer = _recall(self._heard) or _report(self._results) or _GREETING
        self._speak(answer, status=types.InteractionStatus.IDLE)

    def _speak(
        self, *words: str, status: types.InteractionStatus | None = None, pause: float = 0
    ) -> None:
        silence = types.Blob(data=bytes(4800), mime_type="audio/pcm;rate=24000")
        for word in words:
            self._send(pause, content=_model_content(types.Part(inline_data=silence)))
            said = types.Transcription(text=word, finished=False)
            self._send(output_transcription=said, partial=True)
        said = types.Transcription(text="".join(words), finished=True)
        self._send(output_transcription=said, partial=False)
        self._send(usage_metadata=_no_usage())
        self._send(turn_complete=True, interaction_status=status)

    def _send(self, pause: float = 0, **response: Any) -> None:
        self._responses.put_nowait((pause, LlmResponse(model_version=self._model, **response)))


def _new_message(prompt: str) -> str:
    return prompt.partition(f"\n{_NEW_MESSAGE_MARK}\n")[2] or prompt


def _wants_it_slowly(prompt: str) -> bool:
    return re.search(r"ゆっくり|slowly", _new_message(prompt), re.IGNORECASE) is not None


def _says_goodbye(prompt: str) -> bool:
    return re.search(r"さようなら|goodbye", _new_message(prompt), re.IGNORECASE) is not None


def _requested_calls(prompt: str) -> list[types.FunctionCall]:
    text = _new_message(prompt)
    calls: list[tuple[str, dict[str, Any]]] = []
    if re.search(r"天気|weather", text, re.IGNORECASE):
        places = [en for ja, en in _PLACES.items() if ja in text or en in text]
        calls += [("get_weather", {"location": place}) for place in places or ["Tokyo"]]
    for payment in _PAYMENTS:
        calls += [
            (
                "process_payment",
                {
                    "amount": int(found["amount"]),
                    "recipient": found["name"],
                    "currency": _CURRENCIES[found["currency"]],
                },
            )
            for found in re.finditer(payment, text)
        ]
    if track := re.search(r"(?:トラック|track )(\d+)", text, re.IGNORECASE):
        calls.append(("change_bgm", {"track": int(track[1])}))
    if re.search(r"現在地|my location|where am I", text, re.IGNORECASE):
        calls.append(("get_location", {}))
    # A tool of a remote MCP server: its name, then its arguments as JSON
    for remote in re.finditer(r"(?<![A-Za-z0-9_])(mcp_\w+) (?=\{)", text):
        with contextlib.suppress(json.JSONDecodeError):  # then it is only text
            arguments, _ = json.JSONDecoder().raw_decode(text, remote.end())
            calls.append((remote[1], arguments))
    return [types.FunctionCall(name=name, args=args) for name, args in calls]


def _recall(read: Iterable[str]) -> str:
    """Everything that the model read from the user, if the last text asks for it."""
    texts = [text for text in read if text]
    return " / ".join(texts) if texts and "覚えて" in texts[-1] else ""


def _answer(results: list[types.FunctionResponse]) -> str:
    return _GREETING + _report(results)


def _report(results: list[types.FunctionResponse]) -> str:
    return " ".join(
        f"{result.name}: {json.dumps(result.response, ensure_ascii=False, default=str)}"
        for result in results
    )


def _user_text(content: types.Content) -> str:
    return "".join(part.text or "" for part in content.parts or [] if content.role == "user")


def _results(content: types.Content) -> list[types.FunctionResponse]:
    return [part.function_response for part in content.parts or [] if part.function_response]


def _model_content(*parts: types.Part) -> types.Content:
    return types.Content(role="model", parts=list(parts))


def _no_usage() -> types.GenerateContentResponseUsageMetadata:
    return types.GenerateContentResponseUsageMetadata(
        prompt_token_count=0, candidates_token_count=0, total_token_count=0
    )
