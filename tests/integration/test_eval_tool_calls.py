"""The evaluation of the tool calls, with the fake Gemini in place of a model."""

from collections.abc import AsyncGenerator
from typing import Any

import pytest
from google.adk.agents import Agent
from google.adk.evaluation.eval_case import EvalCase, IntermediateData, Invocation
from google.adk.models import BaseLlm, LlmRequest, LlmResponse
from google.genai import types

from adk_stream_protocol.ags.runner import sse_agent
from fake.gemini import FakeGemini
from scripts.eval_tool_calls import load_cases, main, score


class ModelWithOneCall(BaseLlm):
    """Makes the same call for each request, and ends the turn when the call is answered."""

    call: types.FunctionCall

    async def generate_content_async(
        self, llm_request: LlmRequest, stream: bool = False
    ) -> AsyncGenerator[LlmResponse]:
        del stream
        last = llm_request.contents[-1].parts or []
        answered = any(part.function_response for part in last)
        part = types.Part(text="Done") if answered else types.Part(function_call=self.call)
        yield LlmResponse(content=types.Content(role="model", parts=[part]))


def case(request: str, *calls: tuple[str, dict[str, Any]]) -> EvalCase:
    expected = [types.FunctionCall(name=name, args=args) for name, args in calls]
    question = types.Content(role="user", parts=[types.Part(text=request)])
    turn = Invocation(user_content=question, intermediate_data=IntermediateData(tool_uses=expected))
    return EvalCase(eval_id="case", conversation=[turn])


@pytest.mark.parametrize(
    ("eval_case", "expected_score"),
    [
        (case("東京の天気は?", ("get_weather", {"location": "Tokyo"})), 1.0),
        (case("東京の天気は?", ("get_weather", {"location": "Paris"})), 0.0),
        (case("東京の天気は?", ("get_location", {})), 0.0),
        (case("東京の天気は?"), 0.0),
        (case("こんにちは"), 1.0),
        (case("こんにちは", ("get_location", {})), 0.0),
        (
            case(
                "東京の天気は? 私の現在地も教えて",
                ("get_weather", {"location": "Tokyo"}),
                ("get_location", {}),
            ),
            1.0,
        ),
    ],
)
async def test_only_the_expected_calls_score(eval_case: EvalCase, expected_score: float) -> None:
    assert (await score(sse_agent, eval_case)).score == expected_score


DOLLARS = ("process_payment", {"amount": 30, "recipient": "Bob", "currency": "USD"})


@pytest.mark.parametrize(
    ("expected", "name", "args", "expected_score"),
    [
        (DOLLARS, "process_payment", {"amount": 30, "recipient": "Bob"}, 1.0),
        (DOLLARS, "process_payment", {**DOLLARS[1], "amount": 30.0, "description": "Gift"}, 1.0),
        (DOLLARS, "process_payment", {**DOLLARS[1], "currency": "JPY"}, 0.0),
        (DOLLARS, "process_payment", {"recipient": "Bob"}, 0.0),
        (DOLLARS, "send_money", DOLLARS[1], 0.0),
        (DOLLARS, "process_payment", {**DOLLARS[1], "currency": "usd"}, 0.0),
        (("get_weather", {"location": "Paris"}), "get_weather", {"location": "paris"}, 1.0),
        (("change_bgm", {"track": 1}), "change_bgm", {"track": 1}, 1.0),
        (("change_bgm", {"track": 1}), "change_bgm", {"track": True}, 0.0),
    ],
)
async def test_a_call_scores_by_what_the_tool_would_do(
    expected: tuple[str, dict[str, Any]], name: str, args: dict[str, Any], expected_score: float
) -> None:
    # given
    model = ModelWithOneCall(model="one-call", call=types.FunctionCall(name=name, args=args))

    # when
    result = await score(sse_agent.clone({"model": model}), case("Do it", expected))

    # then
    assert result.score == expected_score


async def test_no_tool_runs() -> None:
    # given
    ran: list[str] = []

    def get_weather(location: str) -> dict[str, Any]:
        ran.append(location)
        return {}

    agent = Agent(name="agent", model=FakeGemini(model="fake"), tools=[get_weather])

    # when
    result = await score(agent, case("東京の天気は?", ("get_weather", {"location": "Tokyo"})))

    # then
    assert result.score == 1.0
    assert ran == []


async def test_the_report_has_a_score_for_each_tool(capsys: pytest.CaptureFixture[str]) -> None:
    # when
    await main(sse_agent, load_cases())

    # then
    report = capsys.readouterr().out
    tools = [tool.name for tool in await sse_agent.canonical_tools()]
    assert [tool for tool in tools if f"\n{tool} " not in report] == []
