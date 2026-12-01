'''
Author: WR(captain-wangrun-cn)
Date: 2026-12-01 01:19:37
LastEditors: WR(captain-wangrun-cn)
LastEditTime: 2026-12-01 21:19:05
FilePath: \TuringVM\core\__init__.py
'''
'''
Author: WR(captain-wangrun-cn)
Date: 2026-12-01 01:19:37
LastEditors: WR(captain-wangrun-cn)
LastEditTime: 2026-12-01 11:35:46
FilePath: \TuringVM\core\__init__.py
'''
'''
Author: WR(captain-wangrun-cn)
Date: 2026-12-01 01:19:37
LastEditors: WR(captain-wangrun-cn)
LastEditTime: 2026-12-01 02:44:47
FilePath: \TuringVM\core\__init__.py
'''
import logging
import asyncio
from . import config, prompt, db, loop
from . import context_manager as cm
from .providers import base as llm, tools, model
from .enum import ModelType


async def main():
    try:
        logging_level = {
            "debug": logging.DEBUG,
            "info": logging.INFO,
            "warning": logging.WARNING,
            "error": logging.ERROR,
        }.get((await config.get_config())["logging_level"].lower(), logging.INFO)
        log_path = config.CONFIG_PATH.parent / "logs" / "turingvm.log"
        log_path.parent.mkdir(parents=True, exist_ok=True)
        logging.basicConfig(
            level=logging_level,
            format="%(asctime)s - %(name)s - %(levelname)s: %(message)s",
            handlers=[
                logging.FileHandler(log_path, encoding="utf-8"),
                logging.StreamHandler(),
            ],
        )
        logging.info("Starting TuringVM...")

        # 检查初始化，是否interval是否配置
        config_data = await config.get_config()
        interval = config_data.get("interval", "")
        if not interval:
            # 初次启动/未配置，请求llm来自己决定
            await db.init_table()
            logging.info("Interval not configured. Requesting model \"Smart\" to determine...")
            messages = await cm.new_message(
                await prompt.get_prompt("prompt", "smart"),
                await prompt.get_prompt("template", "set_interval"),
            )
            response = await llm.request(ModelType.smart, messages)
            content = response.choices[0].content or ""

            if content.isdigit() and int(content) > 0:
                interval = int(content)
                logging.info(f"Model \"Smart\" determined interval: {interval}")
                await config.write_config("interval", interval)
                await db.insert_message("smart", "system", await prompt.get_prompt("prompt", "smart"), "")
                await db.insert_message("smart", "user", await prompt.get_prompt("template", "set_interval"), "")
                await db.insert_message("smart", "assistant", content, "")
                await db.insert_message("smart", "user", await prompt.get_prompt("template", "init"), "")
                await loop.smart_loop()
            else:
                logging.info(f"Model \"Smart\" decided to customize the rule.")

                await db.insert_message("smart", "system", f'{await prompt.get_prompt("prompt", "smart")}\n{await prompt.get_prompt("prompt", "soul")}', "")
                await db.insert_message("smart", "user", "assistant已选择自定义唤醒规则", "")
                await db.insert_message("smart", "assistant", content, "")
                await db.insert_message("agent", "system", f'{await prompt.get_prompt("prompt", "agent")}\n{await prompt.get_prompt("prompt", "soul")}', "")
                await db.insert_message("agent", "user", content, "")

                result, content = await loop.agent_loop()
                if not result:
                    logging.error(f"Agent loop failed: {content}")
                    logging.error(f"Please check the logs for more details. Exiting...")
                    return
                logging.info(f"First agent loop completed successfully. Trying to restart the system to apply changes...")
                await tools.restart(ensure=True)
        else:
            # 启动
            await db.insert_message("smart", "user", await prompt.get_prompt("template", "init"), "")
            await loop.smart_loop()

    except Exception as ex:
        logging.error(f"Failed to run main!!!")
        raise ex
