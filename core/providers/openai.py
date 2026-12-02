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


client = httpx.AsyncClient(
    timeout=httpx.Timeout(300.0, connect=30.0),
    headers={"Content-Type": "application/json"},
)


async def _collect_stream(response: httpx.Response, provider_id: str) -> dict:
    """将 SSE 流式响应拼接为标准 ChatCompletion 字典，供 chat_parse 统一解析。"""
    response_id = ""
    cache_key = ""
    choices_map: dict[int, dict] = {}

    async for raw_line in response.aiter_lines():
        line = raw_line.strip()
        if not line or not line.startswith("data:"):
            continue

        data = line[5:].strip()
        if data == "[DONE]":
            break

        chunk = json.loads(data)
        if "error" in chunk and not chunk.get("choices"):
            raise APIError(f"{provider_id}: {chunk['error']}")

        response_id = chunk.get("id") or response_id
        cache_key = chunk.get("prompt_cache_key") or cache_key

        for pos, item in enumerate(chunk.get("choices") or []):
            idx = item.get("index", pos)
            state = choices_map.setdefault(
                idx,
                {
                    "role": "assistant",
                    "content": [],
                    "reasoning": [],
                    "tool_calls": {},
                    "finish_reason": None,
                },
            )

            delta = item.get("delta") or item.get("message") or {}
            if delta.get("role"):
                state["role"] = delta["role"]
            if delta.get("content"):
                state["content"].append(delta["content"])
            elif delta.get("text"):
                state["content"].append(delta["text"])

            reasoning = delta.get("reasoning_content") or delta.get("reasoning")
            if reasoning:
                state["reasoning"].append(reasoning)

            if item.get("finish_reason"):
                state["finish_reason"] = item["finish_reason"]

            for tc_pos, tc in enumerate(delta.get("tool_calls") or []):
                tc_idx = tc.get("index", tc_pos)
                call = state["tool_calls"].setdefault(
                    tc_idx,
                    {"id": None, "name": "", "arguments": []},
                )
                if tc.get("id"):
                    call["id"] = tc["id"]
                fn = tc.get("function") or {}
                if fn.get("name"):
                    call["name"] += fn["name"]
                if fn.get("arguments"):
                    call["arguments"].append(fn["arguments"])

    choices = []
    for idx in sorted(choices_map):
        state = choices_map[idx]
        tool_calls = [
            {
                "id": call["id"],
                "type": "function",
                "function": {
                    "name": call["name"],
                    "arguments": "".join(call["arguments"]) or "{}",
                },
            }
            for _, call in sorted(state["tool_calls"].items())
        ]
        message = {
            "role": state["role"],
            "content": "".join(state["content"]),
            "reasoning_content": "".join(state["reasoning"]) or None,
        }
        if tool_calls:
            message["tool_calls"] = tool_calls
        choices.append({
            "message": message,
            "finish_reason": state["finish_reason"] or "stop",
        })

    return {
        "id": response_id,
        "prompt_cache_key": cache_key,
        "choices": choices,
    }


def chat_parse(response: dict) -> model.Response:
    """
    Parses the ChatCompletion response to a Response object.
    """
    choices = []
    for item in response.get("choices") or []:
        message = item.get("message") or {}
        tool_calls = []
        for tool_call in message.get("tool_calls") or []:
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
            content = message.get("text") or content
        if not content and not tool_calls:
            content = message.get("reasoning_content") or content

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
                item = dict(choice)
                if "role" in item and not isinstance(item["role"], str):
                    item["role"] = str(item["role"])
                messages.append(item)
                continue

            role = str(choice.role)
            if role == "tool":
                messages.append({
                    "role": "tool",
                    "tool_call_id": choice.tool_call_id,
                    "content": choice.content or "",
                })
                continue

            message = {"role": role, "content": choice.content}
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

        stream = bool(api_config.get("stream", True))
        payload = {
            "model": api_config['model'],
            "messages": messages,
            "tools": tools.get_tool_list(model),
            "max_tokens": api_config['max_output_tokens'],
            "temperature": api_config['temperature'],
            "top_p": api_config['top_p'],
            "prompt_cache_key": prompt_cache_key,
            "stream": stream,
        }
        if api_config.get("effort"):
            payload["reasoning_effort"] = api_config["effort"]

        url = f"{api_config['base_url']}/v1/chat/completions"
        headers = {"Authorization": f"Bearer {api_config['api_key']}"}

        if not stream:
            response = await client.post(url, headers=headers, json=payload)
            response.raise_for_status()
            return response.json()

        async with client.stream("POST", url, headers=headers, json=payload) as response:
            if response.is_error:
                # stream 模式下必须先读取 body，否则 raise_for_status 后的 ex.response.text 会报 ResponseNotRead
                await response.aread()
                response.raise_for_status()

            content_type = response.headers.get("content-type", "")
            if "text/event-stream" not in content_type.lower():
                await response.aread()
                return response.json()

            return await _collect_stream(response, api_config["provider_id"])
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
        
