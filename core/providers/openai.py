'''
Author: WR(captain-wangrun-cn)
Date: 2026-12-01 01:38:19
LastEditors: WR(captain-wangrun-cn)
LastEditTime: 2026-12-01 14:28:51
FilePath: \TuringVM\core\providers\openai.py
'''
import httpx
import json
from . import base, tools, model
from ..enum import ModelType
from ..exception import APIError


client = httpx.AsyncClient(timeout=120, headers={"Content-Type": "application/json"})


def chat_parse(response: dict) -> model.Response:
    """
    Parses the ChatCompletion response to a Response object.
    """
    choices = []
    for item in response.get("choices", []):
        message = item.get("message", {})
        tool_calls = []
        for tool_call in message.get("tool_calls", []):
            function = tool_call.get("function", {})
            arguments = function.get("arguments", {})
            if isinstance(arguments, str):
                try:
                    arguments = json.loads(arguments)
                except json.JSONDecodeError as ex:
                    raise ValueError(f"Invalid JSON arguments for tool call {tool_call.get('id')}: {ex}") from ex
            if not isinstance(arguments, dict):
                raise ValueError(f"Tool call {tool_call.get('id')} arguments must be a JSON object")
            tool_calls.append(model.ToolCall(
                id=tool_call.get("id"),
                name=function.get("name", ""),
                arguments=arguments,
            ))
        content = message.get("content")
        if not content:
            content = message.get("text")
        if not content:
            content = message.get("reasoning_content")

        choices.append(model.Choice(
            role=message.get("role", "assistant"),
            content=content,
            tool_calls=tool_calls or None,
            finish_reason="tool_calls" if tool_calls else item.get("finish_reason", "stop"),
            reasoning_content=message.get("reasoning_content"),
        ))
    return model.Response(id=response.get("id", ""), choices=choices, cache_id=response.get("prompt_cache_key", ""))

async def chat_completion(model: ModelType, context: list[model.Choice], prompt_cache_key: str = "") -> dict:
    global client

    try:
        api_config = await base.get_api_config(model)
        messages = []
        for choice in context:
            if isinstance(choice, dict):
                messages.append(choice)
                continue

            if choice.role == "tool":
                messages.append({
                    "role": "tool",
                    "tool_call_id": choice.tool_call_id,
                    "content": choice.content or "",
                })
                continue

            message = {"role": choice.role, "content": choice.content}
            if choice.reasoning_content:
                message["reasoning_content"] = choice.reasoning_content
            if choice.tool_calls:
                message["tool_calls"] = []
                for call in choice.tool_calls:
                    message["tool_calls"].append({
                        "id": call.id,
                        "type": "function",
                        "function": {
                            "name": call.name,
                            "arguments": json.dumps(call.arguments, ensure_ascii=False),
                        },
                    })
            messages.append(message)

        payload = {
            "model": api_config['model'],
            "messages": messages,
            "tools": tools.get_tool_list(model),
            "max_tokens": api_config['max_output_tokens'],
            "temperature": api_config['temperature'],
            "top_p": api_config['top_p'],
            "prompt_cache_key": prompt_cache_key
        }
        if api_config.get("effort"):
            payload["reasoning_effort"] = api_config["effort"]

        response = await client.post(
            f"{api_config['base_url']}/v1/chat/completions",
            headers={"Authorization": f"Bearer {api_config['api_key']}"},
            json=payload
        )

        response.raise_for_status()
        return response.json()
    except httpx.RequestError as ex:
        error_message = str(ex)
        if not error_message:
            error_response = getattr(ex, "response", None)
            if error_response is not None:
                error_message = error_response.text
            else:
                error_message = repr(ex)
        raise APIError(f"{api_config['provider_id']}: {error_message}")
    except httpx.HTTPStatusError as ex:
        error_message = ex.response.text
        if not error_message:
            error_message = repr(ex.response.json())
        raise APIError(f"{api_config['provider_id']}: HTTP {ex.response.status_code}: {error_message}")
        
