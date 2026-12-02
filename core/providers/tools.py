import aiofiles
import asyncio
import hashlib
import json
import os
import subprocess
import sys
import locale
import inspect
import time
import zipfile
from pathlib import Path
import logging
from typing import Tuple
from ..enum import ModelType
from ..exception import APIError, ToolCallingError


PROJECT_ROOT = Path(__file__).resolve().parents[2]
_restart_requested = False
_session_baseline_root: Path | None = None
_last_snapshot_digest: str | None = None
_MAX_BACKUP_HISTORY = 5


def is_restart_requested() -> bool:
    return _restart_requested


def consume_restart_request() -> bool:
    global _restart_requested
    requested = _restart_requested
    _restart_requested = False
    return requested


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


def _collect_backup_files(source_dir: Path) -> list[Path]:
    excluded_dirs = {".venv", "venv", "__pycache__", ".git", "logs", "backup", ".pytest_cache"}
    excluded_files = {"turingvm.db", "turingvm.db-wal", "turingvm.db-shm", "turingvm.db-journal", ".startup_guard.json"}
    files = []
    for file_path in sorted(source_dir.rglob("*")):
        if not file_path.is_file():
            continue
        rel_parts = file_path.relative_to(source_dir).parts
        if any(part in excluded_dirs for part in rel_parts):
            continue
        if file_path.name in excluded_files or file_path.name.endswith((".db-wal", ".db-shm")):
            continue
        files.append(file_path)
    return files


def _compute_backup_digest(source_dir: Path, files: list[Path]) -> str:
    hasher = hashlib.sha256()
    for file_path in files:
        rel_posix = file_path.relative_to(source_dir).as_posix()
        hasher.update(rel_posix.encode("utf-8"))
        hasher.update(b"\0")
        hasher.update(file_path.read_bytes())
        hasher.update(b"\0")
    return hasher.hexdigest()


def _write_verified_zip(source_dir: Path, files: list[Path], output_zip: Path) -> None:
    output_zip.parent.mkdir(parents=True, exist_ok=True)
    temp_zip = output_zip.with_suffix(".zip.tmp")
    try:
        with zipfile.ZipFile(temp_zip, mode="w", compression=zipfile.ZIP_DEFLATED) as zf:
            for file_path in files:
                zf.write(file_path, arcname=file_path.relative_to(source_dir))
        with zipfile.ZipFile(temp_zip, mode="r") as archive:
            corrupt_member = archive.testzip()
            if corrupt_member:
                raise zipfile.BadZipFile(f"Corrupt archive member: {corrupt_member}")
        temp_zip.replace(output_zip)
    except Exception:
        if temp_zip.exists():
            temp_zip.unlink(missing_ok=True)
        raise


def _prune_history(history_dir: Path, limit: int = _MAX_BACKUP_HISTORY) -> None:
    archives = sorted(history_dir.glob("*.zip"), key=lambda p: (p.stat().st_mtime, p.name))
    for old_archive in archives[:-limit]:
        old_archive.unlink(missing_ok=True)


def _archive_to_history(history_dir: Path, source_zip: Path, prefix: str) -> None:
    history_dir.mkdir(parents=True, exist_ok=True)
    stamp = time.strftime("%Y%m%d_%H%M%S")
    target = history_dir / f"{prefix}_{stamp}.zip"
    counter = 1
    while target.exists():
        target = history_dir / f"{prefix}_{stamp}_{counter}.zip"
        counter += 1
    target.write_bytes(source_zip.read_bytes())
    _prune_history(history_dir)


async def backup(session_once: bool = False) -> Tuple[bool, str]:
    """
    Create or preserve the recovery baseline backup.
    When session_once=True, the main recovery zip (turingvm_backup.zip) is only
    written once per process so repeated agent_loop calls cannot overwrite the
    last known-good baseline; subsequent calls only record deduplicated
    incremental snapshots into backup/history/ when files actually change.
    """
    global _session_baseline_root, _last_snapshot_digest
    try:
        source_dir = PROJECT_ROOT.resolve()
        backup_dir = source_dir / "backup"
        backup_path = backup_dir / "turingvm_backup.zip"
        state_path = backup_dir / ".backup_state.json"
        history_dir = backup_dir / "history"

        def _backup_sync() -> Tuple[str, str]:
            files = _collect_backup_files(source_dir)
            digest = _compute_backup_digest(source_dir, files)

            already_has_session_baseline = (
                session_once
                and _session_baseline_root == source_dir
                and backup_path.is_file()
            )
            if already_has_session_baseline:
                if digest == _last_snapshot_digest:
                    return digest, "Session baseline backup already exists; no file changes detected"
                snapshot_path = history_dir / f"snapshot_{time.strftime('%Y%m%d_%H%M%S')}.zip"
                counter = 1
                while snapshot_path.exists():
                    snapshot_path = history_dir / f"snapshot_{time.strftime('%Y%m%d_%H%M%S')}_{counter}.zip"
                    counter += 1
                _write_verified_zip(source_dir, files, snapshot_path)
                _prune_history(history_dir)
                return digest, f"Session baseline preserved; saved incremental snapshot {snapshot_path.name}"

            saved_digest = None
            if state_path.is_file():
                try:
                    saved_digest = json.loads(state_path.read_text(encoding="utf-8")).get("digest")
                except (OSError, json.JSONDecodeError):
                    saved_digest = None
            if backup_path.is_file() and saved_digest == digest:
                with zipfile.ZipFile(backup_path, mode="r") as archive:
                    if archive.testzip() is None:
                        return digest, "Baseline backup is already up to date"

            if backup_path.is_file():
                _archive_to_history(history_dir, backup_path, "baseline")

            _write_verified_zip(source_dir, files, backup_path)
            state_path.write_text(json.dumps({"digest": digest, "updated_at": time.time()}, indent=2), encoding="utf-8")
            return digest, "Backup completed successfully"

        digest, message = await asyncio.to_thread(_backup_sync)
        _session_baseline_root = source_dir
        _last_snapshot_digest = digest
        logging.info(message)
        return (True, message)
    except Exception as ex:
        logging.error(f"Failed to backup current version of TuringVM: {ex}")
        return (False, f"{ex}")

async def _cleanup_before_restart() -> None:
    """重启前释放 HTTP 客户端、数据库连接与日志句柄，避免 Windows 文件锁冲突。"""
    try:
        from . import openai
        await openai.client.aclose()
    except Exception:
        pass

    try:
        from .. import db
        if getattr(db, "conn", None) is not None:
            db.conn.close()
    except Exception:
        pass

    logging.shutdown()


async def perform_restart() -> None:
    logging.warning("Restarting...")
    await asyncio.sleep(1)
    logging.info("In case I don't see you, good afternoon, good evening and good night.")
    await _cleanup_before_restart()

    script = str(Path(sys.argv[0]).resolve()) if sys.argv and sys.argv[0] else str(PROJECT_ROOT / "main.py")
    cmd = [sys.executable, script, *sys.argv[1:]]

    if os.name == "nt":
        # Windows 下 os.execv 不处理含空格路径且行为异常，改用 Popen 启动新进程后退出当前进程
        subprocess.Popen(cmd, cwd=str(PROJECT_ROOT))
        sys.exit(0)

    os.chdir(PROJECT_ROOT)
    os.execv(sys.executable, cmd)


async def restart(ensure: bool) -> str:
    global _restart_requested

    if isinstance(ensure, str):
        ensure = ensure.strip().lower() in ("true", "1", "yes")

    if not ensure:
        logging.info("Wanted to restart, but seems like didn't make up it's mind. Skip.")
        return "已跳过重启（ensure 为 False）。"

    from ..loop import is_agent_loop_running, is_smart_loop_running

    if is_agent_loop_running() or is_smart_loop_running():
        # 延迟到当前轮工具调用全部写入数据库后再重启，避免留下未闭合的 tool_calls
        _restart_requested = True
        logging.warning("Restart requested. Waiting for current tool calls to finish...")
        return "已安排系统重启，将在保存当前工具调用结果后立即执行。"

    await perform_restart()
    return "正在重启..."

