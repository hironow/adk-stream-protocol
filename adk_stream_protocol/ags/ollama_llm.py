"""
Lets an ADK agent use a model on an Ollama server, through Ollama's own chat API.

https://docs.ollama.com/api/chat
"""

import base64
import json
from collections.abc import AsyncGenerator
from typing import Any

import aiohttp
from google.adk.models import BaseLlm, LlmRequest, LlmResponse
from google.genai import types
from pydantic import Field


_FINISH_REASONS = {"stop": types.FinishReason.STOP, "length": types.FinishReason.MAX_TOKENS}


class OllamaLlm(BaseLlm):
    """
    Asks for one complete answer at a time, also when ADK would accept partial ones.

    Sampling settings and output schemas of the agent are not passed on: no agent here has any.
    """

    api_base: str = Field(repr=False)  # it can hold a password
    # As long as for Gemini. It includes the time that Ollama needs to load the model.
    timeout_seconds: float = 300

    async def generate_content_async(
        self, llm_request: LlmRequest, stream: bool = False
    ) -> AsyncGenerator[LlmResponse]:
        yield _llm_response(await self._chat(_chat_request(self.model, llm_request)))

    async def _chat(self, chat_request: dict[str, Any]) -> dict[str, Any]:
        url = f"{self.api_base.rstrip('/')}/api/chat"
        timeout = aiohttp.ClientTimeout(total=self.timeout_seconds)
        try:
            async with (
                aiohttp.ClientSession(timeout=timeout) as session,
                session.post(url, json=chat_request) as response,
            ):
                body = await response.text()
                if not response.ok:
                    raise RuntimeError(f"Ollama answered with status {response.status}: {body}")
        except TimeoutError as error:
            raise RuntimeError(
                f"Ollama at {url} did not answer within {self.timeout_seconds:g} seconds"
            ) from error
        except aiohttp.ClientError as error:
            raise RuntimeError(f"Ollama at {url} cannot be reached: {error}") from error
        answer: dict[str, Any] = json.loads(body)
        return answer


def _chat_request(model: str, llm_request: LlmRequest) -> dict[str, Any]:
    messages = [message for content in llm_request.contents for message in _messages(content)]
    if instruction := llm_request.config.system_instruction:
        messages.insert(0, {"role": "system", "content": instruction})
    tools = [
        _tool(declaration)
        for tool in llm_request.config.tools or []
        if isinstance(tool, types.Tool)
        for declaration in tool.function_declarations or []
    ]
    return {"model": model, "messages": messages, "tools": tools, "stream": False}


def _messages(content: types.Content) -> list[dict[str, Any]]:
    """
    One message for each tool result, and one for everything else.

    Ollama matches the results with the calls by their order, so no call IDs are sent.
    """
    results: list[dict[str, Any]] = []
    text = ""
    thinking = ""
    images: list[str] = []
    tool_calls: list[dict[str, Any]] = []
    for part in content.parts or []:
        if result := part.function_response:
            output = json.dumps(result.response, ensure_ascii=False)
            results.append({"role": "tool", "tool_name": result.name, "content": output})
        elif call := part.function_call:
            tool_calls.append({"function": {"name": call.name, "arguments": call.args or {}}})
        elif part.inline_data or part.file_data:
            images.append(_image(part))
        elif part.thought:
            thinking += part.text or ""
        else:
            text += part.text or ""

    extras = {"thinking": thinking, "images": images, "tool_calls": tool_calls}
    extras = {name: value for name, value in extras.items() if value}
    if not text and not extras:
        return results
    role = "assistant" if content.role == "model" else "user"
    return [*results, {"role": role, "content": text, **extras}]


def _image(part: types.Part) -> str:
    blob = part.inline_data
    if blob and blob.data and (blob.mime_type or "").startswith("image/"):
        return base64.b64encode(blob.data).decode()
    media = part.inline_data or part.file_data
    raise ValueError(f"Ollama takes only images, not {media and media.mime_type}")


def _tool(declaration: types.FunctionDeclaration) -> dict[str, Any]:
    parameters = declaration.parameters_json_schema
    if parameters is None and declaration.parameters:
        schema = declaration.parameters.json_schema
        parameters = schema.model_dump(mode="json", by_alias=True, exclude_none=True)
    return {
        "type": "function",
        "function": {
            "name": declaration.name,
            "description": declaration.description or "",
            "parameters": parameters or {"type": "object", "properties": {}},
        },
    }


def _llm_response(answer: dict[str, Any]) -> LlmResponse:
    message = answer["message"]
    parts: list[types.Part] = []
    if thinking := message.get("thinking"):
        parts.append(types.Part(text=thinking, thought=True))
    if text := message.get("content"):
        parts.append(types.Part(text=text))
    for tool_call in message.get("tool_calls") or []:
        function = tool_call["function"]
        # ADK gives the call its ID
        call = types.FunctionCall(name=function["name"], args=function["arguments"])
        parts.append(types.Part(function_call=call))

    prompt_tokens = answer.get("prompt_eval_count", 0)
    answer_tokens = answer.get("eval_count", 0)
    return LlmResponse(
        content=types.Content(role="model", parts=parts),
        finish_reason=_FINISH_REASONS.get(answer.get("done_reason", ""), types.FinishReason.OTHER),
        model_version=answer["model"],
        usage_metadata=types.GenerateContentResponseUsageMetadata(
            prompt_token_count=prompt_tokens,
            candidates_token_count=answer_tokens,
            total_token_count=prompt_tokens + answer_tokens,
        ),
    )
