import asyncio, logging, os
from aiohttp import web
from aiogram import Bot, Dispatcher
import backup, config, limits
from extras import x
from pro import p
from control import c as control_router
import ai
from menu import mn
from member import mb
from more import mo
from project_tools import pt
from studio import st
from aiogram.types import BotCommand
from flow import f as flow_router
from handlers import r
from apphandlers import router

async def daily_backup(bot):
    while True:
        try:
            backup.create()
        except Exception:
            logging.exception("backup failed")
            try:
                await bot.send_message(config.OWNER_ID, "⚠️ Backup ব্যর্থ। Render log দেখুন।")
            except Exception:
                logging.exception("alert failed")
        await asyncio.sleep(86400)

async def health_server():
    """A Render Web Service must listen on $PORT. A Background Worker has no PORT."""
    port = os.getenv("PORT")
    if not port:
        return None
    app = web.Application()
    app.router.add_get("/", lambda request: web.Response(text="OK"))
    runner = web.AppRunner(app)
    await runner.setup()
    await web.TCPSite(runner, "0.0.0.0", int(port)).start()
    return runner

async def main():
    logging.basicConfig(level=logging.INFO)
    if not (config.BOT_TOKEN and config.OWNER_ID and len(config.MASTER_KEY) == 32):
        raise SystemExit("BOT_TOKEN ও OWNER_ID দিন (MASTER_KEY দিলে 32 byte base64 হতে হবে)")
    dp = Dispatcher()
    dp.include_router(control_router)
    dp.include_router(mn)
    dp.include_router(mb)
    dp.include_router(mo)
    dp.include_router(pt)
    dp.include_router(st)
    dp.include_router(flow_router)
    dp.include_router(p)
    dp.include_router(x)
    dp.include_router(router)
    dp.include_router(r)
    dp.message.outer_middleware(limits.Gate())
    dp.callback_query.outer_middleware(limits.Gate())
    await health_server()
    bot = Bot(config.BOT_TOKEN)
    async def invalid_key(name):
        try:
            await bot.send_message(config.OWNER_ID, f"⚠️ {name} API key কাজ করছে না। Key বদলান।")
        except Exception:
            logging.exception("owner alert failed")

    ai.on_invalid_key = invalid_key
    try:
        await bot.set_my_commands([BotCommand(command="start", description="শুরু"),
                                   BotCommand(command="apps", description="আমার অ্যাপ"),
                                   BotCommand(command="help", description="সাহায্য")])
    except Exception:
        logging.exception("could not set commands")
    task = asyncio.create_task(daily_backup(bot))
    await dp.start_polling(bot)

if __name__ == "__main__":
    asyncio.run(main())
