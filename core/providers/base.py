'''
Author: WR(captain-wangrun-cn)
Date: 2026-12-01 01:47:08
LastEditors: WR(captain-wangrun-cn)
LastEditTime: 2026-12-01 12:17:58
FilePath: \TuringVM\core\providers\base.py
'''
import logging
from .. import config
from ..exception import ProviderConfigError
from ..enum import ModelType
from . import openai, model



async def request(model: ModelType, messages: list[dict]) -> model.Response:
    """
    Sends llm request.
    """
    api_config = await get_api_config(model)
    if api_config["provider_type"] == "openai-chat":
        return openai.chat_parse(await openai.chat_completion(model, messages))
    raise ProviderConfigError(f"Provider type {api_config['provider_type']} not supported.")

async def get_api_config(model: ModelType) -> dict:
    """
    Returns:
        dict:
            {
                "base_url": str,
                "api_key": str,
                "model": str
                "context": int,
                "max_output_tokens": int,
                "temperature": float,
                "top_p": float,
            }
    """
    config_content = await config.get_config()
    api_config = {}

    model_config = config_content.get(f"{model.value}_config", {})
    provider_config = config_content.get("provider_config", {})

    for provider in provider_config:
        if provider.get("id") == model_config.get("provider_id"):
            api_config["provider_type"] = provider.get("type")
            api_config["base_url"] = provider.get("base_url")
            api_config["api_key"] = provider.get("api_key")
            api_config["model"] = model_config.get("model")
            api_config["max_output_tokens"] = model_config.get("max_output_tokens")
            api_config["temperature"] = model_config.get("temperature")
            api_config["top_p"] = model_config.get("top_p")
            break

    logging.error(f"Provider config for model {model.value} not found.")
    raise ProviderConfigError(f"Provider config for model {model.value} not found.")
