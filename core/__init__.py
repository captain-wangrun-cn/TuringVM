'''
Author: WR(captain-wangrun-cn)
Date: 2026-12-01 01:19:37
LastEditors: WR(captain-wangrun-cn)
LastEditTime: 2026-12-01 17:45:22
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
from curses.ascii import isdigit
import logging
import asyncio
import config
import prompt
import db
import loop
import context_manager as cm
from .providers import base as llm
from .providers import tools
from .enum import ModelType
from providers import model


async def main():
    try:
        logging_level = {
            "debug": logging.DEBUG,
            "info": logging.INFO,
            "warning": logging.WARNING,
            "error": logging.ERROR,
        }.get((await config.get_config())["logging_level"].lower(), logging.INFO)
        logging.basicConfig(
            level=logging_level,
            format="%(asctime)s - %(name)s - %(levelname)s: %(message)s",
            filename="./logs/turingvm.log",
        )
        logging.info("Starting TuringVM...")

        # 检查初始化，是否interval是否配置
        config_data = await config.get_config()
        interval = config_data.get("interval", "")
        if not interval:
            # 初次启动/未配置，请求llm来自己决定
            logging.info("Interval not configured. Requesting model \"Smart\" to determine...")
            messages = cm.new_message(prompt.get_prompt("prompt", "smart"), prompt.get_prompt("template", "set_interval"))
            response = await llm.request(ModelType.smart, messages)
            content = response.choices[0].content

            if content.isdigit():
                interval = int(content)
                logging.info(f"Model \"Smart\" determined interval: {interval}")
                await config.write_config("interval", interval)
                await tools.restart(ensure=True)
            else:
                logging.info(f"Model \"Smart\" decided to customize the rule.")

                await db.insert_message("smart", "system", f'{prompt.get_prompt("prompt", "smart")}\n{prompt.get_prompt("prompt", "soul")}', "")
                await db.insert_message("smart", "user", "assistant已选择自定义唤醒规则", "")
                await db.insert_message("smart", "assistant", content, "")
                await db.insert_message("agent", "system", f'{prompt.get_prompt("prompt", "agent")}\n{prompt.get_prompt("prompt", "soul")}', "")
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
            await db.insert_message("smart", "user", prompt.get_prompt("template", "init"), "")
            await loop.smart_loop()

    except Exception as ex:
        logging.error(f"Failed to run main!!!")
        raise ex


if __name__ == "__main__":
    asyncio.run(main())
