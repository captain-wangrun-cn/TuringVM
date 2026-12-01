from dataclasses import dataclass, field
from typing import Literal

FinishReason = Literal["stop", "length", "content_filter", "tool_calls", ""]

@dataclass
class ToolCall:
    id: str|None
    name: str
    arguments: dict

@dataclass
class Choice:
    role: str
    content: str|None
    tool_calls: list[ToolCall]|None = None
    finish_reason: FinishReason = ""
    reasoning_content: str|None = None
    tool_call_id: str|None = None

@dataclass
class Response:
    id: str
    choices: list[Choice]
    cache_id: str|None  # 控制缓存和上游渠道的一致，如OpenAI的prompt_cache_key，Anthropic的metadata.user_id