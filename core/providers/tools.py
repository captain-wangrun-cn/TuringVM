import aiofiles
import asyncio
import os
import sys
import locale
import inspect
import zipfile
from pathlib import Path
import logging
from typing import Tuple
from ..enum import ModelType
from ..exception import APIError, ToolCallingError


PROJECT_ROOT = Path(__file__).resolve().parents[2]


async def execute_tool(tool_name: str, arguments: dict):
    """
    Executes the specified tool with the given arguments.
    Returns the tool output or error message string on tool failure.
    """
    try:
        # Get the function object from the current module
        func = globals().get(tool_name)
        if not func or not inspect.iscoroutinefunction(func):
            error_msg = f"Tool \"{tool_name}\" is not available or not a coroutine function."
            logging.error(error_msg)
            return error_msg

        if "parameters" in arguments and isinstance(arguments["parameters"], dict):
            arguments = arguments["parameters"]

        # Call the function with the provided arguments
        result = await func(**arguments)
        return result
    except APIError:
        raise
    except ToolCallingError as ex:
        error_msg = str(ex)
        logging.error(error_msg)
        return error_msg
    except Exception as ex:
        error_msg = f"Failed to call \"{tool_name}\" tool: {ex}"
        logging.error(error_msg)
        return error_msg

def get_tool_list(model: ModelType) -> list[dict]:
    """
    Returns a list of available tools.
    """
    smart = [
        {
            "type": "function",
            "function": {
                "name": "run_agent_loop",
                "description": "Run the agent loop, just like the hands of humans, just do anything",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "input": { "type": "string", "description": "The input to the agent loop, what do you want to do, what do you need to accomplish, etc. As detailed as possible!" }
                    },
                    "required": ["input"]
                }
            }
        },
        {
            "type": "function",
            "function": {
                "name": "write_todo",
                "description": "Overwrite the prompt/todo.md file",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "content": { "type": "string", "description": "The full content" }
                    }
                }
            }
        },
        {
            "type": "function",
            "function": {
                "name": "read_todo",
                "description": "Read the prompt/todo.md file",
                "parameters": {
                    "type": "object",
                    "properties": {}
                }
            }
        }
    ]
    agent =  [
        {
            "type": "function",
            "function": {
                "name": "read",
                "description": "Reads a file and returns its content as a string",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "file_path": { "type": "string", "description": "Path of file" },
                        "start_line": { "type": "integer", "description": "Line number to start reading from (0-indexed). If 0, reads from the beginning of the file." },
                        "end_line": { "type": "integer", "description": "Line number to stop reading at (0-indexed). Same effect as start_line if 0." }
                    },
                    "required": ["file_path"]
                }
            }
        },
        {
            "type": "function",
            "function": {
                "name": "write",
                "description": "Writes content to a file",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "file_path": { "type": "string", "description": "Path of file" },
                        "content": { "type": "string", "description": "Content to write to the file" }
                    },
                    "required": ["file_path", "content"]
                }
            }
        },
        {
            "type": "function",
            "function": {
                "name": "bash",
                "description": "Executes a bash command and returns its output",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "command": { "type": "string", "description": "The bash command to execute" }
                    },
                    "required": ["command"]
                }
            }
        },
        {
            "type": "function",
            "function": {
                "name": "restart",
                "description": """
RESTART YOURSELF, DANGEROUS!
SYSTEM HAS A FALLBACK MECHANISM, IF NEW VERSION IS BROKEN, IT WILL RESTART OLD RUNNABLE VERSION.
BUT STILL DO NOT CALL THIS FUNCTION UNLESS YOU KNOW WHAT YOU ARE DOING!
                """,
                "parameters": {
                    "type": "object",
                    "properties": {
                        "ensure": { "type": "boolean", "description": "Ensure to execute the restart" }
                    },
                    "required": ["ensure"]
                }
            }
        }
    ]
    return {ModelType.smart: smart, ModelType.agent: agent}.get(model, [])

async def run_agent_loop(input: str) -> Tuple[bool, str]:
    """
    Executes the agent loop with the given input.
    """
    from ..loop import agent_loop
    return await agent_loop(input)

async def write_todo(content: str):
    """
    Overwrites the prompt/todo.md file with the given content.
    """
    try:
        async with aiofiles.open(PROJECT_ROOT / "prompt" / "todo.md", mode="w", encoding="utf-8") as f:
            await f.write(content)
    except Exception as ex:
        raise ToolCallingError(f"Failed to call \"write_todo\" tool: {ex}")

async def read_todo() -> str:
    """
    Reads the content of the prompt/todo.md file.
    """
    try:
        async with aiofiles.open(PROJECT_ROOT / "prompt" / "todo.md", mode="r", encoding="utf-8") as f:
            content = await f.read()
        return content
    except Exception as ex:
        raise ToolCallingError(f"Failed to call \"read_todo\" tool: {ex}")

async def read(file_path: str, start_line: int = 0, end_line: int = 0) -> str:
    try:
        async with aiofiles.open(file_path, mode="r", encoding="utf-8") as f:
            if start_line == 0 and end_line == 0:
                content = await f.read()
            else:
                lines = await f.readlines()
                content = "".join(lines[start_line:end_line])
        return content
    except Exception as ex:
        raise ToolCallingError(f"Failed to call \"read\" tool: {ex}")

async def write(file_path: str, content: str) -> None:
    try:
        async with aiofiles.open(file_path, mode="w", encoding="utf-8") as f:
            await f.write(content)
    except Exception as ex:
        raise ToolCallingError(f"Failed to call \"write\" tool: {ex}")

async def bash(command: str) -> Tuple[int, str]:
    try:
        process = await asyncio.create_subprocess_shell(
            command,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        stdout, stderr = await process.communicate()
        if process.returncode != 0:
            return (process.returncode, stderr.decode(locale.getpreferredencoding(False), errors="replace").strip())
        return (process.returncode, stdout.decode(locale.getpreferredencoding(False), errors="replace").strip())
    except Exception as ex:
        raise ToolCallingError(f"Failed to call \"bash\" tool: {ex}")

async def restore_backup() -> Tuple[bool, str]:
    try:
        backup_path = PROJECT_ROOT / "backup" / "turingvm_backup.zip"
        if not backup_path.is_file():
            return (False, "Backup file not found")

        def _restore_zip_sync():
            with zipfile.ZipFile(backup_path, "r") as zf:
                zf.extractall(PROJECT_ROOT)

        await asyncio.to_thread(_restore_zip_sync)
        return (True, "Backup restored successfully")
    except Exception as ex:
        logging.error(f"Failed to restore backup: {ex}")
        return (False, str(ex))


async def backup() -> Tuple[bool, str]:
    try:
        def _create_zip_sync(source_dir: str, output_zip: str) -> Path:
            root = Path(source_dir)
            out = Path(output_zip)
            out.parent.mkdir(parents=True, exist_ok=True)
            with zipfile.ZipFile(out, mode="w", compression=zipfile.ZIP_DEFLATED) as zf:
                for file_path in root.rglob("*"):
                    if not file_path.is_file():
                        continue
                    if file_path.resolve() == out.resolve():
                        # 避免把正在生成的目标 zip 打包进自己（当 output_zip 在 source_dir 内时）
                        continue
                    if ".venv" in file_path.parts or "__pycache__" in file_path.parts:
                        # 不打包无用文件夹
                        continue
                    zf.write(file_path, arcname=file_path.relative_to(root))
            return out

        # 备份当前版本
        logging.info("Backuping current version of TuringVM...")
        await asyncio.to_thread(_create_zip_sync, source_dir=".", output_zip="./backup/turingvm_backup.zip")
        return (True, "Backup completed successfully")
    except Exception as ex:
        logging.error(f"Failed to backup current version of TuringVM: {ex}")
        return (False, f"{ex}")

async def restart(ensure: bool):
    if not ensure:
        logging.info("Wanted to restart, but seems like didn't make up it's mind. Skip.")
        return

    logging.warning("Restarting...")
    await asyncio.sleep(1)
    logging.info("In case I don't see you, good afternoon, good evening and good night.")
    os.execv(sys.executable, [sys.executable] + sys.argv)

