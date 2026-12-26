"""
The SSE agent with a model on an Ollama server.

The ADK runner and the tools are real. The Ollama server is a small fake that answers from a
script and keeps the requests, so no model has to run.
"""

import asyncio
import base64
from collections.abc import AsyncGenerator, Awaitable, Callable
from typing import Any

import pytest
from aiohttp import web
from aiohttp.test_utils import TestServer
from google.adk.apps import App, ResumabilityConfig
from google.adk.events import Event
from google.adk.runners import InMemoryRunner
from google.genai import types

from adk_stream_protocol.ags.ollama_llm import OllamaLlm
from adk_stream_protocol.ags.runner import sse_agent


MODEL = "gemma4:12b"


def answer(done_reason: str = "stop", **message: Any) -> dict[str, Any]:
    """A complete answer of /api/chat (https://docs.ollama.com/api/chat)."""
    return {
        "model": MODEL,
        "message": {"role": "assistant", "content": "", **message},
        "done": True,
        "done_reason": done_reason,
        "prompt_eval_count": 169,
        "eval_count": 15,
    }


class FakeOllama:
    """Answers each chat request with the next scripted answer, and keeps the request."""

    def __init__(self) -> None:
        self.answers: list[dict[str, Any] | web.Response] = []
        self.requests: list[dict[str, Any]] = []
        self.url = ""
        self.delay_seconds = 0.0

    def llm(self) -> OllamaLlm:
        return OllamaLlm(model=MODEL, api_base=self.url)

    async def chat(self, request: web.Request) -> web.Response:
        self.requests.append(await request.json())
        await asyncio.sleep(self.delay_seconds)
        reply = self.answers.pop(0)
        return reply if isinstance(reply, web.Response) else web.json_response(reply)


@pytest.fixture
async def ollama() -> AsyncGenerator[FakeOllama]:
    fake = FakeOllama()
    app = web.Application()
    app.router.add_post("/api/chat", fake.chat)
    async with TestServer(app) as server:
        fake.url = str(server.make_url("/"))
        yield fake


type Send = Callable[[list[types.Part]], Awaitable[list[Event]]]


async def open_chat(model: OllamaLlm) -> Send:
    """Start a session, and return the function that sends a message and collects the events."""
    agent = sse_agent.model_copy(update={"model": model})
    app = App(
        name="ollama", root_agent=agent, resumability_config=ResumabilityConfig(is_resumable=True)
    )
    runner = InMemoryRunner(app=app)
    session = await runner.session_service.create_session(app_name="ollama", user_id="user")

    async def send(parts: list[types.Part]) -> list[Event]:
        message = types.Content(role="user", parts=parts)
        return [
            event
            async for event in runner.run_async(
                user_id="user", session_id=session.id, new_message=message
            )
        ]

    return send


async def chat(model: OllamaLlm, *messages: list[types.Part]) -> list[Event]:
    """Send the messages one after the other in one session, and return all events."""
    send = await open_chat(model)
    return [event for parts in messages for event in await send(parts)]


def text(value: str) -> list[types.Part]:
    return [types.Part(text=value)]


async def test_answer_becomes_an_event_with_thoughts_usage_and_finish_reason(
    ollama: FakeOllama,
) -> None:
    ollama.answers = [answer(thinking="A greeting.", content="こんにちは！")]

    events = await chat(ollama.llm(), text("こんにちは"))

    (event,) = [event for event in events if event.content]
    assert event.content is not None
    assert event.content.parts == [
        types.Part(text="A greeting.", thought=True),
        types.Part(text="こんにちは！"),
    ]
    assert event.finish_reason == types.FinishReason.STOP
    assert event.model_version == MODEL
    assert event.usage_metadata is not None
    assert event.usage_metadata.prompt_token_count == 169
    assert event.usage_metadata.candidates_token_count == 15
    assert event.usage_metadata.total_token_count == 184


async def test_answer_that_was_cut_off_says_so(ollama: FakeOllama) -> None:
    ollama.answers = [answer(done_reason="length", content="Once upon")]

    events = await chat(ollama.llm(), text("Tell a story"))

    assert [event.finish_reason for event in events if event.content] == [
        types.FinishReason.MAX_TOKENS
    ]


async def test_request_has_the_instruction_and_the_images(ollama: FakeOllama) -> None:
    ollama.answers = [answer(content="A cat.")]
    picture = b"\x89PNG"
    question = [
        types.Part(text="What is this?"),
        types.Part.from_bytes(data=picture, mime_type="image/png"),
    ]

    await chat(ollama.llm(), question)

    (request,) = ollama.requests
    assert request["model"] == MODEL
    assert request["stream"] is False
    system, user = request["messages"]
    assert system["role"] == "system"
    assert "helpful AI assistant" in system["content"]
    assert user == {
        "role": "user",
        "content": "What is this?",
        "images": [base64.b64encode(picture).decode()],
    }


async def test_next_request_has_the_earlier_messages(ollama: FakeOllama) -> None:
    ollama.answers = [answer(thinking="A greeting.", content="Hi"), answer(content="Bye")]

    await chat(ollama.llm(), text("Hello"), text("Goodbye"))

    assert ollama.requests[1]["messages"][1:] == [
        {"role": "user", "content": "Hello"},
        {"role": "assistant", "content": "Hi", "thinking": "A greeting."},
        {"role": "user", "content": "Goodbye"},
    ]


async def test_error_of_the_server_is_reported(ollama: FakeOllama) -> None:
    ollama.answers = [web.json_response({"error": "model 'gemma4:12b' not found"}, status=404)]

    with pytest.raises(RuntimeError, match=r"404.*model 'gemma4:12b' not found"):
        await chat(ollama.llm(), text("Hello"))


async def test_server_that_is_down_is_reported_with_its_address() -> None:
    with pytest.raises(RuntimeError, match=r"127\.0\.0\.1:1\b"):
        await chat(OllamaLlm(model=MODEL, api_base="http://127.0.0.1:1"), text("Hello"))


async def test_answer_that_takes_too_long_is_reported(ollama: FakeOllama) -> None:
    ollama.answers = [answer(content="Too late")]
    ollama.delay_seconds = 5
    model = OllamaLlm(model=MODEL, api_base=ollama.url, timeout_seconds=0.1)

    with pytest.raises(RuntimeError, match=r"did not answer within 0\.1 seconds"):
        await chat(model, text("Hello"))


async def test_file_that_ollama_cannot_take_is_refused(ollama: FakeOllama) -> None:
    with pytest.raises(ValueError, match="application/pdf"):
        await chat(
            ollama.llm(),
            [types.Part.from_bytes(data=b"%PDF", mime_type="application/pdf")],
        )

    assert ollama.requests == []
