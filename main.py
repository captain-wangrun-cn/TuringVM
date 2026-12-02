import asyncio
from datetime import datetime
import logging
import os
import signal
import sys
from core.exception import APIError
from core.providers import tools


class SystemInterruptError(BaseException):
    def __init__(self, reason: str):
        super().__init__(reason)
        self.reason = reason


async def _record_interrupt(reason: str) -> None:
    from core import db, loop

    await db.init_table()
    content = f"{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n系统运行被中断：{reason}"
    await db.insert_message("smart", "user", content, "")
    if loop.was_agent_interrupted():
        await db.insert_message("agent", "user", content, "")


def _register_interrupt_signals() -> None:
    def _handle_signal(signum, _frame):
        sig_name = signal.Signals(signum).name
        raise SystemInterruptError(f"收到系统终止信号 ({sig_name})。")

    for sig_attr in ("SIGTERM", "SIGBREAK"):
        sig = getattr(signal, sig_attr, None)
        if sig is not None:
            signal.signal(sig, _handle_signal)


async def run():
    import core

    try:
        await core.main()
    except (APIError, KeyboardInterrupt, asyncio.CancelledError, SystemInterruptError):
        raise
    except Exception as ex:
        logging.exception(f"Program crashed: {ex}")
        result, message = await tools.restore_backup()
        if not result:
            logging.error(f"Failed to restore backup: {message}")
            raise
        logging.warning("Backup restored. Restarting...")
        from core import db
        await db.insert_message(
            "smart",
            "user",
            f"系统崩溃后已自动恢复备份并重启。错误信息：{ex}",
            "",
        )
        os.execv(sys.executable, [sys.executable] + sys.argv)


def main():
    _register_interrupt_signals()
    try:
        asyncio.run(run())
    except (KeyboardInterrupt, SystemInterruptError, asyncio.CancelledError) as ex:
        if isinstance(ex, KeyboardInterrupt):
            reason = "用户通过 Ctrl+C 手动关闭了系统。"
        elif isinstance(ex, SystemInterruptError):
            reason = ex.reason
        else:
            reason = "系统任务被取消而中断。"
        logging.warning(f"系统已中断：{reason} 正在记录提示到数据库...")
        asyncio.run(_record_interrupt(reason))


if __name__ == "__main__":
    main()
