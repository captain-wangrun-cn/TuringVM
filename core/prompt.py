from typing import Literal
import aiofiles
from pathlib import Path


PROMPT_ROOT = Path(__file__).resolve().parent.parent / "prompt"


async def get_prompt(type: Literal["prompt", "template"], name: str) -> str:
    """
    Get the prompt or template based on the specified type.
    """
    prompt_path = PROMPT_ROOT / ("template" if type == "template" else "") / f"{name}.{'jinja2' if type == 'template' else 'md'}"
    async with aiofiles.open(prompt_path, mode="r", encoding="utf-8") as f:
        content = await f.read()
    return content


async def get_system_prompt(model_name: Literal["smart", "agent"]) -> str:
    """
    Dynamically load the system prompt from prompt/<model_name>.md and prompt/soul.md.
    """
    main_prompt = await get_prompt("prompt", model_name)
    soul_prompt = await get_prompt("prompt", "soul")
    return "\n".join(part for part in (main_prompt, soul_prompt) if part)