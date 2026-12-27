#!/usr/bin/env python3
"""
Scores how well a model picks the tools of the SSE agent, with ADK's own tool trajectory score.

evals/tool_calls.evalset.json names the calls that each request needs. A case scores 1 when the
model makes exactly these calls, in this order, and 0 otherwise. A call may leave out what the tool
fills in itself, and may describe a payment freely. No tool runs, so nothing is paid and nobody has
to approve.

Usage: just eval-tool-calls
"""

import asyncio
import inspect
from collections import defaultdict
from pathlib import Path
from typing import Any, NamedTuple

from google.adk.agents import Agent
from google.adk.evaluation.eval_case import (
    EvalCase,
    IntermediateData,
    Invocation,
    get_all_tool_calls,
)
from google.adk.evaluation.eval_set import EvalSet
from google.adk.evaluation.evaluation_generator import EvaluationGenerator
from google.adk.evaluation.trajectory_evaluator import TrajectoryEvaluator
from google.adk.runners import InMemoryRunner
from google.adk.tools import BaseTool, FunctionTool
from google.genai import types

from adk_stream_protocol.ags.runner import sse_agent


CASES = Path(__file__).parents[1] / "evals" / "tool_calls.evalset.json"
USER = "eval"
FREE_TEXT = {"description"}


class Score(NamedTuple):
    score: float
    calls: list[str]


def load_cases() -> list[EvalCase]:
    return EvalSet.model_validate_json(CASES.read_text(encoding="utf-8")).eval_cases


async def score(agent: Agent, case: EvalCase) -> Score:
    """Hold the conversation of the case with the agent, and compare the tool calls."""
    runner = InMemoryRunner(agent.clone({"before_tool_callback": _answer_in_place_of_the_tool}))
    session = await runner.session_service.create_session(app_name=runner.app_name, user_id=USER)
    expected = case.conversation or []
    for turn in expected:
        async for _ in runner.run_async(
            user_id=USER, session_id=session.id, new_message=turn.user_content
        ):
            pass
    stored = await runner.session_service.get_session(
        app_name=runner.app_name, user_id=USER, session_id=session.id
    )
    actual = EvaluationGenerator.convert_events_to_eval_invocations(stored.events if stored else [])
    tools = {tool.name: tool for tool in await agent.canonical_tools()}
    result = TrajectoryEvaluator(threshold=1.0).evaluate_invocations(
        _as_the_tools_get_them(actual, tools), _as_the_tools_get_them(expected, tools)
    )
    calls = [call for turn in actual for call in get_all_tool_calls(turn.intermediate_data)]
    return Score(result.overall_score or 0.0, [f"{call.name}({call.args})" for call in calls])


def _as_the_tools_get_them(turns: list[Invocation], tools: dict[str, BaseTool]) -> list[Invocation]:
    return [
        Invocation(
            user_content=turn.user_content,
            intermediate_data=IntermediateData(
                tool_uses=[
                    types.FunctionCall(name=call.name, args=_arguments(call, tools))
                    for call in get_all_tool_calls(turn.intermediate_data)
                ]
            ),
        )
        for turn in turns
    ]


def _arguments(call: types.FunctionCall, tools: dict[str, BaseTool]) -> dict[str, Any]:
    """The arguments with the tool's own defaults, and without free text."""
    tool = tools.get(call.name or "")
    parameters = inspect.signature(tool.func).parameters if isinstance(tool, FunctionTool) else {}
    defaults = {name: p.default for name, p in parameters.items() if p.default is not p.empty}
    return {
        name: _comparable(name, value)
        for name, value in {**defaults, **(call.args or {})}.items()
        if name not in FREE_TEXT
    }


def _comparable(name: str, value: Any) -> Any:
    """The name of a city counts in any case, and true is not 1."""
    if isinstance(value, bool) or name == "location":
        return str(value).lower()
    return value


def _answer_in_place_of_the_tool(**_: Any) -> dict[str, Any]:
    return {"success": True}


async def main(agent: Agent, cases: list[EvalCase]) -> None:
    """Print the score of each case, and then of each tool."""
    scores_of_tools: dict[str, list[float]] = defaultdict(list)
    for case in cases:
        result = await score(agent, case)
        print(f"{result.score:.0f}  {case.eval_id:<20} {', '.join(result.calls) or 'no call'}")
        for tool in _expected_tools(case) or {"no tool"}:
            scores_of_tools[tool].append(result.score)
    print()
    for tool, scores in scores_of_tools.items():
        print(f"{tool:<20} {sum(scores):.0f} of {len(scores)}")


def _expected_tools(case: EvalCase) -> set[str]:
    calls = [
        call
        for turn in case.conversation or []
        for call in get_all_tool_calls(turn.intermediate_data)
    ]
    return {call.name for call in calls if call.name}


if __name__ == "__main__":
    print(f"Model: {sse_agent.model!r}\n")
    asyncio.run(main(sse_agent, load_cases()))
