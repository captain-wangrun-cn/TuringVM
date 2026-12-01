'''
Author: WR(captain-wangrun-cn)
Date: 2026-12-01 01:38:19
LastEditors: WR(captain-wangrun-cn)
LastEditTime: 2026-12-01 14:28:51
FilePath: \TuringVM\core\providers\openai.py
'''
import httpx
import base
import config
import tools
import model
from ..enum import ModelType


client = httpx.AsyncClient(timeout=120, headers={"Content-Type": "application/json"})


def chat_parse(response: dict) -> model.Response:
    """
    Parses the ChatCompletion response to a Response object.
    """
    choices = []
    for choice in response.get("choices", []):
        tool_calls = []
        for tool_call in choice.get("tool_calls", []):
            tool_calls.append(model.ToolCall(id=tool_call.get("id"), name=tool_call["name"], arguments=tool_call["arguments"]))
        choices.append(model.Choice(
            role=choice["role"],
            content=choice.get("content"),
            tool_calls=tool_calls,
            finish_reason=choice.get("finish_reason", "stop"),
            reasoning_content=choice.get("reasoning_content")
        ))
    return model.Response(id=response["id"], choices=choices, cache_id=response.get("prompt_cache_key", ""))

async def chat_completion(model: ModelType, context: list[model.Choice], prompt_cache_key: str = "") -> dict:
    global client

    try:
        api_config = await base.get_api_config(model)
        messages = []
        for choice in context:
            messages.append({
                "role": choice.role,
                "content": choice.content
            })
            if choice.reasoning_content:
                messages[-1]["reasoning_content"] = choice.reasoning_content
        if context[-1].finish_reason == "tool_calls":
            # If the last choice is a tool call result, we need to include the tool call id
            messages[-1]["tool_call_id"] = context[-1].tool_calls[0].id if context[-1].tool_calls else None

        response = await client.post(
            f"{api_config['base_url']}/v1/chat/completions",
            headers={"Authorization": f"Bearer {api_config['api_key']}"},
            json={
                "model": api_config['model'],
                "messages": messages,
                "tools": tools.get_tool_list(model),
                "max_tokens": api_config['max_output_tokens'],
                "temperature": api_config['temperature'],
                "top_p": api_config['top_p'],
                "prompt_cache_key": prompt_cache_key
            }
        )

        response.raise_for_status()
        return response.json()
    except httpx.RequestError as ex:
        raise Exception(f"An error occurred while requesting provider {api_config['base_url']}.{ex}")
        
