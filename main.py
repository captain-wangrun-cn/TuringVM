import asyncio
import logging
import os
import sys
from core.exception import APIError
from core.providers import tools


async def run():
    import core

    try:
        await core.main()
    except APIError:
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


if __name__ == "__main__":
    asyncio.run(run())
