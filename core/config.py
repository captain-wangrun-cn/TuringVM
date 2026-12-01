import logging
import aiofiles
import json
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parent.parent
CONFIG_PATH = PROJECT_ROOT / "config.json"


async def __read_config__(file_path: str = CONFIG_PATH) -> str:
    async with aiofiles.open(file_path, mode="r", encoding="utf-8") as f:
        content = await f.read()
    return content

async def get_config() -> dict|None:
    try:
        config_content = await __read_config__()
        return json.loads(config_content)
    except Exception as ex:
        logging.error(f"Failed to read config")
        raise ex

async def write_config(key: str, value) -> None:
    try:
        config_content = await __read_config__()
        config_dict = json.loads(config_content)
        config_dict[key] = value
        async with aiofiles.open(CONFIG_PATH, mode="w", encoding="utf-8") as f:
            await f.write(json.dumps(config_dict, indent=4))
    except Exception as ex:
        logging.error(f"Failed to write config")
        raise ex
