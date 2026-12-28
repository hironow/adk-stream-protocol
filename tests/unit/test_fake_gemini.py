"""The fake Gemini answers the requests of this app in the order in which the real one does."""

import asyncio
import time
from typing import Any

import pytest
from google.adk.models import LlmRequest, LlmResponse
from google.adk.models.base_llm_connection import BaseLlmConnection
from google.genai import types
from websockets.exceptions import ConnectionClosedOK

from fake.gemini import FakeGemini


def user(text: str) -> types.Content:
    return types.Content(role="user", parts=[types.Part(text=text)])


def result(name: str, **response: Any) -> types.Content:
    part = types.Part(function_response=types.FunctionResponse(name=name, response=response))
    return types.Content(role="user", parts=[part])


async def answer(*contents: types.Content) -> types.Content:
    """The answer in SSE mode."""
    request = LlmRequest(contents=list(contents))
    (response,) = [
        response
        async for response in FakeGemini(model="gemini-test").generate_content_async(request)
    ]
    assert response.content is not None
    return response.content


def calls(content: types.Content | None) -> list[tuple[str | None, dict[str, Any] | None]]:
    parts = content.parts or [] if content else []
    return [
        (part.function_call.name, part.function_call.args) for part in parts if part.function_call
    ]


@pytest.mark.parametrize(
    "text,expected",
    [
        ("東京の天気を教えて", [("get_weather", {"location": "Tokyo"})]),
        ("What is the weather in Paris?", [("get_weather", {"location": "Paris"})]),
        ("トラック1に変更して", [("change_bgm", {"track": 1})]),
        ("現在地を教えて", [("get_location", {})]),
        (
            "Aliceに30ドル、Bobに40ドル送金してください",
            [
                ("process_payment", {"amount": 30, "recipient": "Alice", "currency": "USD"}),
                ("process_payment", {"amount": 40, "recipient": "Bob", "currency": "USD"}),
            ],
        ),
        (
            "次郎さんに200ドル送金してください",
            [("process_payment", {"amount": 200, "recipient": "次郎", "currency": "USD"})],
        ),
        (
            "100ドルをAliceに送金して",
            [("process_payment", {"amount": 100, "recipient": "Alice", "currency": "USD"})],
        ),
        (
            "円山さんに10000円送金してください",
            [("process_payment", {"amount": 10000, "recipient": "円山", "currency": "JPY"})],
        ),
        (
            "Process a payment of $100 to Alice",
            [("process_payment", {"amount": 100, "recipient": "Alice", "currency": "USD"})],
        ),
        (
            'mcp_save_note {"text": "milk", "tags": {"shop": 1}} and mcp_list_notes {}',
            [
                ("mcp_save_note", {"text": "milk", "tags": {"shop": 1}}),
                ("mcp_list_notes", {}),
            ],
        ),
        ("10,500円を山田さんに送金して", []),
        ("1.500ドルを山田さんに送金して", []),
        ("What does mcp_save_note do?", []),
        ('mcp_save_note {"text": ', []),
        ("mcp_save_note {milk} mcp_list_notes {}", [("mcp_list_notes", {})]),
    ],
)
async def test_sse_answer_calls_the_tools_that_the_user_asked_for(
    text: str, expected: list[tuple[str, dict[str, Any]]]
) -> None:
    assert calls(await answer(user(text))) == expected


async def test_sse_answer_after_the_tools_reports_their_results() -> None:
    request = user("トラック1に変更して")

    content = await answer(request, await answer(request), result("change_bgm", success=True))

    (part,) = content.parts or []
    assert part.text == '偽モデルの応答です。change_bgm: {"success": true}'


async def test_next_request_starts_from_the_new_message() -> None:
    first = user("トラック1に変更して")
    history = [first, await answer(first), result("change_bgm", success=True)]

    content = await answer(*history, user("現在地を教えて"))

    assert calls(content) == [("get_location", {})]


async def test_request_without_a_tool_gets_a_text() -> None:
    (part,) = (await answer(user("こんにちは"))).parts or []

    assert part.text == "偽モデルの応答です。"


RECALL = "覚えていることは?"


async def test_answer_tells_what_the_model_read_when_the_user_asks_for_it() -> None:
    (part,) = (await answer(user("合言葉は林檎です"), user(RECALL))).parts or []

    assert part.text == f"合言葉は林檎です / {RECALL}"


async def test_live_model_tells_what_it_heard_when_the_user_asks_for_it() -> None:
    async with FakeGemini(model="gemini-live-1").connect(LlmRequest()) as connection:
        await connection.send_content(user("合言葉は林檎です"))
        await receive_turn(connection)
        await connection.send_content(user(RECALL))
        turn = await receive_turn(connection)

    said = [response.output_transcription for response in turn if response.output_transcription]
    assert said[-1].text == f"合言葉は林檎です / {RECALL}"


SLOWLY = "ゆっくり数えて"


async def test_answer_takes_its_time_when_the_user_asks_for_it() -> None:
    with pytest.raises(TimeoutError):
        await asyncio.wait_for(answer(user(SLOWLY)), 0.5)


async def test_live_model_speaks_word_by_word_when_the_user_asks_for_it() -> None:
    async with FakeGemini(model="gemini-live-1").connect(LlmRequest()) as connection:
        # when
        await connection.send_content(user(SLOWLY))
        turn = connection.receive()
        said = [(await anext(turn)).output_transcription for _ in range(2)]

        # then
        assert [words.text for words in said if words] == ["1 "]
        with pytest.raises(TimeoutError):
            await asyncio.wait_for(receive_turn(connection), 0.5)


async def test_next_answer_comes_at_once() -> None:
    told = f"{SLOWLY}\nThe new message of the user:\nこんにちは"

    (part,) = (await asyncio.wait_for(answer(user(told)), 0.5)).parts or []

    assert part.text == "偽モデルの応答です。"


@pytest.mark.parametrize("repeated", ["a", "一", "ア", "1", "mcp_"])
async def test_long_text_does_not_hold_up_the_other_requests(repeated: str) -> None:
    text = repeated * 20_000
    start = time.perf_counter()

    content = await answer(user(text))

    assert calls(content) == []
    assert time.perf_counter() - start < 1  # 2 to 10 seconds when the rules read the text twice


async def test_live_model_ends_its_session_after_a_goodbye() -> None:
    async with FakeGemini(model="gemini-live-1").connect(LlmRequest()) as connection:
        # when
        await connection.send_content(user("さようなら"))

        # then
        assert (await receive_turn(connection))[-1].turn_complete
        with pytest.raises(ConnectionClosedOK):
            await receive_turn(connection)


async def receive_turn(connection: BaseLlmConnection) -> list[LlmResponse]:
    return [response async for response in connection.receive()]


async def receive_call(connection: BaseLlmConnection) -> types.FunctionCall:
    async for response in connection.receive():
        for part in (response.content.parts or []) if response.content else []:
            if part.function_call:
                return part.function_call
    raise AssertionError("The turn ended without a tool call")


async def test_live_model_asks_for_one_tool_at_a_time_and_waits_for_the_result() -> None:
    async with FakeGemini(model="gemini-test").connect(LlmRequest()) as connection:
        # when
        await connection.send_content(user("Aliceに30ドル、Bobに40ドル送金してください"))

        # then
        alice = await receive_call(connection)
        with pytest.raises(TimeoutError):
            await asyncio.wait_for(receive_call(connection), 0.05)

        # when
        await connection.send_content(result("process_payment", success=True))

        # then
        bob = await receive_call(connection)
        assert [call.args and call.args["recipient"] for call in (alice, bob)] == ["Alice", "Bob"]
        assert alice.id != bob.id

        # when
        await connection.send_content(result("process_payment", error="denied"))

        # then
        turn = await receive_turn(connection)
        spoken = [
            response.output_transcription for response in turn if response.output_transcription
        ]
        assert [transcription.finished for transcription in spoken] == [False, True]
        assert spoken[-1].text == (
            '偽モデルの応答です。process_payment: {"success": true}'
            ' process_payment: {"error": "denied"}'
        )
        assert turn[-1].turn_complete


async def test_live_model_never_gives_the_id_of_a_call_in_an_older_connection() -> None:
    # when
    call_ids = []
    for _ in range(2):
        async with FakeGemini(model="gemini-test").connect(LlmRequest()) as connection:
            await connection.send_content(user("東京の天気を教えて"))
            call_ids.append((await receive_call(connection)).id)

    # then
    assert call_ids[0] != call_ids[1]


async def test_new_live_model_asks_for_all_tools_at_once_and_waits_for_every_result() -> None:
    async with FakeGemini(model="gemini-live-1").connect(LlmRequest()) as connection:
        # when
        await connection.send_content(user("Aliceに30ドル、Bobに40ドル送金してください"))

        # then
        alice, bob = await receive_call(connection), await receive_call(connection)
        assert [call.args and call.args["recipient"] for call in (alice, bob)] == ["Alice", "Bob"]
        assert alice.id != bob.id

        # when
        await connection.send_content(result("process_payment", success=True))

        # then
        with pytest.raises(TimeoutError):
            await asyncio.wait_for(receive_turn(connection), 0.05)

        # when
        await connection.send_content(result("process_payment", error="denied"))

        # then
        await receive_turn(connection)
        spoken = [
            response.output_transcription.text
            for response in await receive_turn(connection)
            if response.output_transcription and response.output_transcription.finished
        ]
        assert spoken == ['process_payment: {"success": true} process_payment: {"error": "denied"}']


async def test_live_model_thinks_before_a_call_and_speaks_its_answer() -> None:
    async with FakeGemini(model="gemini-test").connect(LlmRequest()) as connection:
        await connection.send_content(user("東京の天気を教えて"))
        first = await anext(aiter(connection.receive()))
        await receive_call(connection)
        await connection.send_content(result("get_weather", condition="Cloudy"))
        turn = await receive_turn(connection)

    assert first.content is not None
    assert [part.thought for part in first.content.parts or []] == [True]
    audio = [
        part.inline_data
        for response in turn
        if response.content
        for part in response.content.parts or []
        if part.inline_data
    ]
    assert [blob.mime_type for blob in audio] == ["audio/pcm;rate=24000"]


async def test_new_live_model_answers_in_two_turns_and_says_which_is_the_last() -> None:
    async with FakeGemini(model="gemini-live-1").connect(LlmRequest()) as connection:
        await connection.send_content(user("東京の天気を教えて"))
        await receive_call(connection)
        await connection.send_content(result("get_weather", condition="Cloudy"))
        turns = [await receive_turn(connection), await receive_turn(connection)]

    assert [
        [
            response.output_transcription.text
            for response in turn
            if response.output_transcription and response.output_transcription.finished
        ]
        for turn in turns
    ] == [["偽モデルの応答です。"], ['get_weather: {"condition": "Cloudy"}']]
    assert [turn[-1].interaction_status for turn in turns] == [
        types.InteractionStatus.IN_PROGRESS,
        types.InteractionStatus.IDLE,
    ]
