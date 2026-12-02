'''
Author: WR(captain-wangrun-cn)
Date: 2026-12-01 12:45:27
LastEditors: WR(captain-wangrun-cn)
LastEditTime: 2026-12-01 21:49:55
FilePath: \TuringVM\core\loop.py
'''
import asyncio
import json
import logging
from . import config, db, prompt
from typing import Tuple
from .enum import ModelType
from .providers import base as llm
from .providers import model, tools
from datetime import datetime

_agent_loop_count = 0
_agent_interrupted = False
_smart_loop_running = False


def is_agent_loop_running() -> bool:
    return _agent_loop_count > 0


def is_smart_loop_running() -> bool:
    return _smart_loop_running


def was_agent_interrupted() -> bool:
    return _agent_interrupted


async def _load_history(model_name: str) -> list[model.Choice]:
    """Load non-system conversation history from the database."""
    context = []
    messages = await db.get_messages(model_name)
    for message in messages:
        if isinstance(message, dict):
            role = message.get("role")
            content = message.get("content")
            reasoning_content = message.get("reasoning_content")
            tool_calls_raw = message.get("tool_calls")
            finish_reason = message.get("finish_reason", "")
        else:
            # Support both (role, content, ...) and (id, role, content, ...) schemas
            offset = 1 if len(message) > 6 or isinstance(message[0], int) else 0
            role = message[offset]
            content = message[offset + 1]
            reasoning_content = message[offset + 2]
            tool_calls_raw = message[offset + 3]
            finish_reason = message[offset + 4]

        if not isinstance(role, str) or role == "system":
            continue

        tool_calls = None
        tool_call_id = None
        if tool_calls_raw:
            saved_calls = json.loads(tool_calls_raw)
            if role == "tool":
                tool_call_id = saved_calls["tool_call_id"]
            else:
                tool_calls = []
                for call in saved_calls:
                    tool_calls.append(model.ToolCall(
                        id=call.get("id"),
                        name=call.get("name", ""),
                        arguments=call.get("arguments", {}),
                    ))
        context.append(
            model.Choice(
                role=role,
                content=content,
                reasoning_content=reasoning_content,
                tool_calls=tool_calls,
                finish_reason=finish_reason,
                tool_call_id=tool_call_id,
            )
        )
    return _repair_tool_history(context)


def _repair_tool_history(context: list[model.Choice]) -> list[model.Choice]:
    """确保历史消息中的 tool_calls 与 tool 响应成对闭合，并保证对话轮次满足模型调用顺序要求。"""
    repaired: list[model.Choice] = []
    pending_ids: list[str] = []

    def _flush_missing_tools() -> None:
        for call_id in pending_ids:
            repaired.append(model.Choice(
                role="tool",
                content="工具调用因系统中断或异常未完成。",
                tool_call_id=call_id,
            ))
        pending_ids.clear()

    for choice in context:
        if choice.role == "tool":
            if choice.tool_call_id and choice.tool_call_id in pending_ids:
                pending_ids.remove(choice.tool_call_id)
                repaired.append(choice)
            continue

        if pending_ids:
            _flush_missing_tools()

        # 避免连续两条 assistant 消息导致 function call 出现在非 user/tool 轮次之后
        if choice.role == "assistant" and repaired and repaired[-1].role == "assistant":
            repaired.append(model.Choice(role="user", content="继续。"))

        repaired.append(choice)
        if choice.role == "assistant" and choice.tool_calls:
            pending_ids = [call.id for call in choice.tool_calls if call.id]

    if pending_ids:
        _flush_missing_tools()

    # 窗口截断后若首条消息为 assistant（含 function call），补一条前置 user 轮次
    if repaired and repaired[0].role != "user":
        repaired.insert(0, model.Choice(role="user", content="（继续历史对话）"))

    return repaired


async def smart_loop():
    global _smart_loop_running
    _smart_loop_running = True
    try:
        await _smart_loop_impl()
    finally:
        _smart_loop_running = False


async def _smart_loop_impl():
    logging.info(f"Starting smart loop...")

    config_data = await config.get_config()
    interval = config_data.get("interval", 60)
    if not isinstance(interval, (int, float)) or interval <= 0:
        interval = 60

    context = await _load_history("smart")

    wakeup_prompt = await prompt.get_prompt("template", "wakeup")
    wakeup_prompt = f"{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n{wakeup_prompt}"
    context.append(model.Choice(role="user", content=wakeup_prompt))
    await db.insert_message("smart", "user", wakeup_prompt, None)

    while True:
        system_prompt = await prompt.get_system_prompt("smart")
        request_context = [model.Choice(role="system", content=system_prompt), *context]
        wait_time = 2
        response = None
        for _ in range((await config.get_config()).get("max_retries", 10)):
            try:
                candidate = await llm.request(ModelType.smart, request_context)
                if not candidate.choices:
                    raise ValueError("Smart model returned empty choices.")
                response = candidate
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
        await db.insert_message("smart", choice.role, choice.content or "", json.dumps([call.__dict__ for call in choice.tool_calls]) if choice.tool_calls else None, choice.finish_reason, choice.reasoning_content)
        if choice.finish_reason == "tool_calls":
            for tool_call in choice.tool_calls or []:
                logging.info(f"🔧Tool call: {tool_call.name}. Args: {json.dumps(tool_call.arguments, ensure_ascii=False)[:200]}...")
                result = await tools.execute_tool(tool_call.name, tool_call.arguments)
                context.append(model.Choice(
                    role="tool",
                    content=str(result),
                    tool_call_id=tool_call.id,
                ))
                await db.insert_message("smart", "tool", str(result), json.dumps({"tool_call_id": tool_call.id}), "")
            if tools.consume_restart_request():
                await tools.perform_restart()
            continue
        elif choice.finish_reason == "stop":
            logging.info(f"Smart said: {(choice.content or '') + (choice.reasoning_content or '')}")
            while True:
                await asyncio.sleep(interval)
                if is_agent_loop_running():
                    logging.info("Agent model is currently looping, ignoring smart interval trigger.")
                    continue
                break
            wakeup_prompt = await prompt.get_prompt("template", "wakeup")
            wakeup_prompt = f"{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n{wakeup_prompt}"
            context.append(model.Choice(role="user", content=wakeup_prompt))
            await db.insert_message("smart", "user", wakeup_prompt, None)
        else:
            logging.warning(f"Smart model finished with unexpected finish_reason: {choice.finish_reason}. PLEASE CHECK!")
            await asyncio.sleep(5)
            context.append(model.Choice(role="user", content="请继续。"))

async def agent_loop(input: str = "") -> Tuple[bool, str]:
    global _agent_loop_count, _agent_interrupted
    _agent_loop_count += 1
    _agent_interrupted = False
    try:
        return await _agent_loop_impl(input)
    except BaseException as ex:
        if not isinstance(ex, Exception):
            _agent_interrupted = True
        raise
    finally:
        _agent_loop_count -= 1


async def _agent_loop_impl(input: str = "") -> Tuple[bool, str]:
    # 开始之前，先手动备份一次源码
    result, ex = await tools.backup()
    if not result:
        logging.error(f"Failed to backup current version of TuringVM: {ex}")
        logging.error("TO PROTECT SYSTEM SAFETY, AGENT LOOP WILL NOT START. PLEASE CHECK THE LOGS FOR MORE DETAILS.")
        logging.error("\"Smart\" model can use `ignore_danger` argument to ignore this error and continue, let me ask it...")
        return (False, ex + "\n" + await prompt.get_prompt("template", "backup_failed"))
    
    logging.info(f"Starting agent loop...")
    context = await _load_history("agent")
    if input:
        context.append(
            model.Choice(
                role="user",
                content=input
            )
        )

    max_rounds = (await config.get_config()).get("agent_model", {}).get("max_loop_rounds", 50)
    if not isinstance(max_rounds, int) or max_rounds <= 0:
        max_rounds = 50

    for round in range(max_rounds):
        system_prompt = await prompt.get_system_prompt("agent")
        request_context = [model.Choice(role="system", content=system_prompt), *context]
        wait_time = 2
        response = None
        for _ in range((await config.get_config()).get("max_retries", 10)):
            try:
                candidate = await llm.request(ModelType.agent, request_context)
                if not candidate.choices:
                    raise ValueError("Agent model returned empty choices.")
                response = candidate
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
        await db.insert_message("agent", choice.role, choice.content or "", json.dumps([call.__dict__ for call in choice.tool_calls]) if choice.tool_calls else None, choice.finish_reason, choice.reasoning_content)
        if choice.finish_reason == "tool_calls":
            for tool_call in choice.tool_calls or []:
                logging.info(f"🔧Tool call: {tool_call.name}. Args: {json.dumps(tool_call.arguments, ensure_ascii=False)[:200]}...")
                result = await tools.execute_tool(tool_call.name, tool_call.arguments)
                context.append(model.Choice(
                    role="tool",
                    content=str(result),
                    tool_call_id=tool_call.id,
                ))
                await db.insert_message("agent", "tool", str(result), json.dumps({"tool_call_id": tool_call.id}), "")
            if tools.is_restart_requested():
                logging.info("Agent requested restart. Exiting agent loop...")
                if not is_smart_loop_running() and tools.consume_restart_request():
                    await tools.perform_restart()
                return (True, "Agent 已触发系统重启。")
            continue
        elif choice.finish_reason == "stop":
            logging.info(f"Agent model finished with content. Returning result to \"Smart\" model...")
            return (True, choice.content)
        else:
            logging.warning(f"Agent model finished with unexpected finish_reason: {choice.finish_reason}. Returning result to \"Smart\" model...")
            return (False, f"I'm sorry to tell you that system failed to get a valid response from the agent model. Finish reason: {choice.finish_reason}.")

    logging.warning(f"Agent model reached max_loop_rounds ({max_rounds}). Returning result to \"Smart\" model...")
    return (False, f"Agent 模型已达到最大循环轮数上限（{max_rounds} 轮），未能完成任务。")
