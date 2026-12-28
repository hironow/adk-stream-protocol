"""One side of /live is over: the server closes the connection, so the page can open a new one."""

import asyncio
import contextlib
from collections.abc import AsyncIterator

import pytest
from google.adk.models import LlmRequest
from websockets.exceptions import ConnectionClosedOK

from fake.gemini import FakeGemini, FakeLiveConnection
from tests.utils.asgi_page import live, live_page, live_page_that_sends, wait_until_only
from tests.utils.page import Message, user


GREETING = user("こんにちは")
PAYMENT = user("Aliceに50ドル送金して")


@pytest.fixture
def models(monkeypatch: pytest.MonkeyPatch) -> list[FakeLiveConnection]:
    """The sessions with the live model, in the order of their start."""
    sessions: list[FakeLiveConnection] = []
    connect = FakeGemini.connect

    @contextlib.asynccontextmanager
    async def recorded_connect(
        self: FakeGemini, llm_request: LlmRequest
    ) -> AsyncIterator[FakeLiveConnection]:
        async with connect(self, llm_request) as session:
            sessions.append(session)
            yield session

    monkeypatch.setattr(FakeGemini, "connect", recorded_connect)
    return sessions


@pytest.mark.parametrize(
    ("question", "last_event", "end"),
    [
        (GREETING, "[DONE]", ConnectionClosedOK(None, None)),
        (GREETING, "[DONE]", RuntimeError("The model has failed")),
        (PAYMENT, "tool-approval-request", RuntimeError("The model has failed")),
    ],
)
async def test_live_closes_the_connection_when_the_model_is_gone(
    models: list[FakeLiveConnection], question: Message, last_event: str, end: Exception
) -> None:
    # given
    page = live_page(question)
    before = asyncio.all_tasks()

    # when
    async with live(page):
        await page.read_until(last_event)
        models[0].end_session(end)

    # then
    assert page.close_code == 1000
    await wait_until_only(before)


async def test_live_ends_after_a_message_that_is_not_json() -> None:
    # given
    page = live_page_that_sends("{")
    before = asyncio.all_tasks()

    # when
    async with live(page):
        pass

    # then
    assert page.close_code == 1002
    await wait_until_only(before)
