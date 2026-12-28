"""The page stops an answer: it closes its connection, and the model has to stop, too."""

import asyncio
import uuid
from collections.abc import Callable
from typing import Any

import pytest
from google.adk.models import LlmRequest

import server
from adk_stream_protocol.adk import _session_store
from adk_stream_protocol.ags._internal import _REGISTRY
from fake.gemini import FakeGemini
from tests.utils.asgi_page import Page, live, live_page, stream, stream_page
from tests.utils.page import Message, answered_in_the_page, spoken, tool_results, user


SLOWLY = user("ゆっくり数えて")
PAYMENT = user("Aliceに50ドル送金して")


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
