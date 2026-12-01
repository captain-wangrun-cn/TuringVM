'''
Author: WR(captain-wangrun-cn)
Date: 2026-12-01 12:45:27
LastEditors: WR(captain-wangrun-cn)
LastEditTime: 2026-12-01 16:51:17
FilePath: \TuringVM\core\loop.py
'''
import asyncio
import json
import logging
import config
import db
import prompt
from typing import Tuple
from .enum import ModelType
from .providers import base as llm
from .providers import model, tools

async def smart_loop():
    logging.info(f"Starting smart loop...")

    context = []
    messages = await db.get_messages("smart")
    for message in messages:
        context.append(
            model.Choice(
                role=message[0],
                content=message[1],
                reasoning_content=message[2],
                tool_calls=message[3],
                finish_reason=message[4]
            )
        )

    while True:
        wait_time = 2
        response = None
        async for _ in range(config.get_config().get("max_retries", 10)):
            try:
                response = await llm.request(ModelType.smart, context)
                break
            except Exception as ex:
                logging.error(f"Error in smart_loop: {ex}.")
                logging.warning(f"Retrying in {wait_time} seconds...")
                await asyncio.sleep(wait_time)
                wait_time *= 1.5
        if not response:
            logging.error(f"Failed to get response from \"Smart\" model after retries. Exiting...")
            return

        choice = response.choices[0]
        context.append(choice)
        await db.insert_message("smart", choice.role, choice.content or "", None, choice.finish_reason, choice.reasoning_content)
        if choice.finish_reason == "tool_calls":
            async for tool_call in choice.tool_calls:
                # Tool calls
                logging.info(f"🔧Tool call: {tool_call.name}. Args: {json.dumps(tool_call.arguments)[:50]}...")
                result = await tools.execute_tool(tool_call.name, tool_call.arguments)
                context.append(
                    model.Choice(
                        role="tool",
                        content=result,
                        tool_calls=[model.ToolCall(id=tool_call.id, name=tool_call.name, arguments=tool_call.arguments)],
                        finish_reason="tool_calls"
                    )
                )
            continue
        elif choice.finish_reason == "stop":
            logging.info(f"Smart said: {choice.content}")
        else:
            logging.warning(f"Smart model finished with unexpected finish_reason: {choice.finish_reason}. PLEASE CHECK!")
            await asyncio.sleep(5)

async def agent_loop(input: str) -> Tuple[bool, str]:
    # 开始之前，先手动备份一次源码
    result, ex = await tools.backup()
    if not result:
        logging.error(f"Failed to backup current version of TuringVM: {ex}")
        logging.error("TO PROTECT SYSTEM SAFETY, AGENT LOOP WILL NOT START. PLEASE CHECK THE LOGS FOR MORE DETAILS.")
        logging.error("\"Smart\" model can use `ignore_danger` argument to ignore this error and continue, let me ask it...")
        return (False, ex+prompt.get_prompt("template", "backup_failed"))
    
    logging.info(f"Starting agent loop...")
    context = []
    messages = await db.get_messages("agent")
    for message in messages:
        context.append(
            model.Choice(
                role=message[0],
                content=message[1],
                reasoning_content=message[2],
                tool_calls=message[3],
                finish_reason=message[4]
            )
        )
    context.append(
        model.Choice(
            role="user",
            content=input
        )
    )

    async for round in range(config.get_config().get("agent_model", {}).get("max_loop_rounds", 50)):
        wait_time = 2
        response = None
        async for _ in range(config.get_config().get("max_retries", 10)):
            try:
                response = await llm.request(ModelType.agent, context)
                break
            except Exception as ex:
                logging.error(f"Error in agent_loop: {ex}.")
                logging.warning(f"Retrying in {wait_time} seconds...")
                await asyncio.sleep(wait_time)
                wait_time *= 1.5
        if not response:
            logging.error(f"Failed to get response from \"Agent\" model after retries. Returning result to \"Smart\" model...")
            return (False, "I'm sorry to tell you that system failed to get a response from the \"Agent\" model after multiple retries.")

        choice = response.choices[0]
        context.append(choice)
        await db.insert_message("agent", choice.role, choice.content or "", None, choice.finish_reason, choice.reasoning_content)
        if choice.finish_reason == "tool_calls":
            async for tool_call in choice.tool_calls:
                # Tool calls
                logging.info(f"🔧Tool call: {tool_call.name}. Args: {json.dumps(tool_call.arguments)[:50]}...")
                result = await tools.execute_tool(tool_call.name, tool_call.arguments)
                context.append(
                    model.Choice(
                        role="tool",
                        content=result,
                        tool_calls=[model.ToolCall(id=tool_call.id, name=tool_call.name, arguments=tool_call.arguments)],
                        finish_reason="tool_calls"
                    )
                )
            continue
        elif choice.finish_reason == "stop":
            logging.info(f"Agent model finished with content. Returning result to \"Smart\" model...")
            return (True, choice.content)
        else:
            logging.warning(f"Agent model finished with unexpected finish_reason: {choice.finish_reason}. Returning result to \"Smart\" model...")
            return (False, f"I'm sorry to tell you that system failed to get a valid response from the agent model. Finish reason: {choice.finish_reason}.")
