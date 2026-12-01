from typing import Literal
import aiofiles


async def get_prompt(type: Literal["prompt", "template"], name: str) -> str:
    """
    Get the prompt or template based on the specified type.
    """
    async with aiofiles.open(f"../prompt{"/template/" if type == "template" else "/"}{name}.txt", mode="r", encoding="utf-8") as f:
        content = await f.read()
    return content