'''
Author: WR(captain-wangrun-cn)
Date: 2026-12-01 01:47:08
LastEditors: WR(captain-wangrun-cn)
LastEditTime: 2026-12-01 20:26:34
FilePath: \TuringVM\core\providers\base.py
'''
import logging
from .. import config
from ..exception import ProviderConfigError
from ..enum import ModelType
from . import openai, model



async def request(model: ModelType, messages: list[model.Choice]) -> model.Response:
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
                "effort": str | None,
                "stream": bool,
            }
    """
    config_content = await config.get_config()
    api_config = {}

    model_config = config_content.get(f"{model.value}_model", {})
    provider_config = config_content.get("providers", [])

    for provider in provider_config:
        if provider.get("id") == model_config.get("provider_id"):
            model_name = model_config.get("model_name")
            model_info = provider.get("models", {}).get(model_name, {})
            return {
                "provider_id": provider.get("id"),
                "provider_type": provider.get("type"),
                "base_url": provider.get("base_url"),
                "api_key": provider.get("api_key"),
                "model": model_name,
                "max_output_tokens": model_config.get("max_output_tokens", model_info.get("max_output_tokens")),
                "temperature": model_config.get("temperature"),
                "top_p": model_config.get("top_p"),
                "effort": model_config.get("effort", model_info.get("effort")),
                "stream": model_config.get("stream", model_info.get("stream", True)),
            }

    logging.error(f"Provider config for model {model.value} not found.")
    raise ProviderConfigError(f"Provider config for model {model.value} not found.")
