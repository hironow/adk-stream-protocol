"""The page stops an answer: it closes its connection, and the model has to stop, too."""

import asyncio
import contextlib
import json
import uuid
from collections.abc import AsyncIterator, Callable, MutableMapping
from typing import Any

import pytest
from google.adk.models import LlmRequest

import server
from adk_stream_protocol.adk import _session_store
from adk_stream_protocol.ags._internal import _REGISTRY
from fake.gemini import FakeGemini
from tests.utils.page import Message, answered_in_the_page, spoken, tool_results, user


SLOWLY = user("ゆっくり数えて")
PAYMENT = user("Aliceに50ドル送金して")


class Page:
    """Talks to the server as a browser does, and can go away before the answer ends."""

    def __init__(self, *sent: dict[str, Any], farewell: str) -> None:
        self._sent = list(sent)
        self._farewell = farewell
        self._left = asyncio.Event()
        self._is_lost = False
        self._received = ""
        self._news = asyncio.Condition()

    async def receive(self) -> dict[str, Any]:
        if self._sent:
            return self._sent.pop(0)
        await self._left.wait()
        return {"type": self._farewell}

    async def send(self, message: MutableMapping[str, Any]) -> None:
        if self._is_lost:
            self.leave()
        if self._left.is_set():  # as uvicorn does it
            if self._farewell == "http.disconnect":
                return
            raise OSError("The page is gone")
        async with self._news:
            self._received += message.get("text") or message.get("body", b"").decode()
            self._news.notify_all()

    async def read_until(self, text: str) -> None:
        async with self._news:
            await self._news.wait_for(lambda: text in self._received)

    def leave(self) -> None:
        self._left.set()

    def lose_connection(self) -> None:
        """The server notices it only when it sends the next event."""
        self._is_lost = True

    @property
    def events(self) -> list[dict[str, Any]]:
        lines = [line.removeprefix("data: ") for line in self._received.splitlines() if line]
        return [json.loads(line) for line in lines if line != "[DONE]"]


@contextlib.asynccontextmanager
async def request(page: Page, **scope: Any) -> AsyncIterator[None]:
    """A request of the page, which the server has to end soon after the block."""
    headers = [(b"content-type", b"application/json"), (b"x-api-key", server.API_KEY.encode())]
    asgi = {"version": "3.0", "spec_version": "2.3"}  # the version of uvicorn
    common = {"asgi": asgi, "query_string": b"", "root_path": "", "headers": headers}
    async with asyncio.timeout(5):
        answer = asyncio.create_task(server.app(common | scope, page.receive, page.send))
        yield
        await answer


def live(page: Page) -> contextlib.AbstractAsyncContextManager[None]:
    return request(page, type="websocket", scheme="ws", path="/live")


def live_page(message: Message) -> Page:
    text = json.dumps({"type": "message", "messages": [message]})
    connect = {"type": "websocket.connect"}
    sent = {"type": "websocket.receive", "text": text}
    return Page(connect, sent, farewell="websocket.disconnect")


def stream(page: Page) -> contextlib.AbstractAsyncContextManager[None]:
    return request(page, type="http", scheme="http", method="POST", path="/stream")


def stream_page(chat: str, *messages: Message) -> Page:
    body = json.dumps({"id": chat, "messages": messages}).encode()
    return Page({"type": "http.request", "body": body}, farewell="http.disconnect")


@pytest.mark.parametrize(
    ("question", "last_event", "end"),
    [
        (SLOWLY, "text-delta", Page.leave),
        (SLOWLY, "text-delta", Page.lose_connection),
        (PAYMENT, "tool-approval-request", Page.leave),
    ],
)
async def test_live_model_stops_when_the_page_goes_away(
    question: Message, last_event: str, end: Callable[[Page], None]
) -> None:
    # given
    page = live_page(question)
    before = asyncio.all_tasks()

    # when
    async with live(page):
        await page.read_until(last_event)
        end(page)

    # then
    async with asyncio.timeout(1):
        while asyncio.all_tasks() != before:
            await asyncio.sleep(0)


async def kept_for_connections() -> list[set[str]]:
    """The IDs of the sessions that the server still knows, in each of its three stores."""
    stored = await server.bidi_agent_runner.session_service.list_sessions(app_name="agents")
    return [
        {session.id for session in stored.sessions},
        set(_session_store._sessions),
        set(_REGISTRY),
    ]


async def test_the_server_forgets_the_session_of_a_closed_connection() -> None:
    # given
    page = live_page(SLOWLY)
    before = await kept_for_connections()

    # when
    async with live(page):
        await page.read_until("text-delta")
        during = await kept_for_connections()
        page.leave()

    # then
    assert [len(now - then) for now, then in zip(during, before, strict=True)] == [1, 1, 1]
    assert await kept_for_connections() == before


@pytest.fixture
def chat() -> str:
    return str(uuid.uuid4())


async def test_sse_mode_stops_the_model_and_answers_the_next_message(
    monkeypatch: pytest.MonkeyPatch, chat: str
) -> None:
    # given
    works, ended = asyncio.Event(), asyncio.Event()
    answer = FakeGemini.generate_content_async

    async def watched_answer(self: FakeGemini, llm_request: LlmRequest, stream: bool) -> Any:
        works.set()
        try:
            async for response in answer(self, llm_request, stream):
                yield response
        finally:
            ended.set()

    monkeypatch.setattr(FakeGemini, "generate_content_async", watched_answer)
    page = stream_page(chat, SLOWLY)

    # when
    async with stream(page):
        await works.wait()
        page.leave()

    # then
    assert ended.is_set()

    # when
    next_page = stream_page(chat, SLOWLY, user("2+2は?"))
    async with stream(next_page):
        pass

    # then
    assert spoken(next_page.events) == "偽モデルの応答です。"


async def test_sse_mode_takes_an_approval_after_the_page_stopped_the_answer(chat: str) -> None:
    # given
    page = stream_page(chat, PAYMENT)
    async with stream(page):
        await page.read_until("tool-approval-request")
        page.leave()

    # when
    approval = answered_in_the_page(page.events, {})
    next_page = stream_page(chat, PAYMENT, approval)
    async with stream(next_page):
        pass

    # then
    assert [result["success"] for result in tool_results(next_page.events)] == [True]
