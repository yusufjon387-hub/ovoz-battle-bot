import asyncio
import hashlib
import logging
import signal
import time

import aiohttp
from aiohttp import web
from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.exceptions import TelegramRetryAfter
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.types import MenuButtonWebApp, WebAppInfo
from aiogram.webhook.aiohttp_server import SimpleRequestHandler

import config
import db
import helpers as h
import webapp
from middleware import GuardMiddleware
from handlers import user, tools, contests, admin, shop, auction_nft

STARTED_AT = time.time()


async def _handle_root(_request: web.Request) -> web.Response:
    return web.json_response(
        {
            "status": "ok",
            "message": "Men ishlayapman",
            "db": db.backend(),
            "uptime_sec": int(time.time() - STARTED_AT),
        }
    )


async def _handle_ping(_request: web.Request) -> web.Response:
    return web.Response(text="Men ishlayapman")


async def _handle_health(_request: web.Request) -> web.Response:
    ok = await db.ping()
    payload = {
        "ok": ok,
        "message": "Men ishlayapman" if ok else "DB ulanishi uzilgan",
        "db": db.backend(),
        "uptime_sec": int(time.time() - STARTED_AT),
    }
    return web.json_response(payload, status=200 if ok else 503)


def build_web_app(dp: Dispatcher, bot: Bot, webhook_secret: str | None = None) -> web.Application:
    app = web.Application()
    app.router.add_get("/", _handle_root)
    app.router.add_get("/ping", _handle_ping)
    app.router.add_get("/health", _handle_health)
    webapp.register_routes(app, bot)
    if webhook_secret:
        SimpleRequestHandler(
            dispatcher=dp,
            bot=bot,
            handle_in_background=True,
            secret_token=webhook_secret,
        ).register(app, path="/webhook")
    return app


async def start_web(app: web.Application) -> web.AppRunner:
    runner = web.AppRunner(app)
    await runner.setup()
    await web.TCPSite(runner, "0.0.0.0", config.PORT).start()
    logging.info("HTTP server ishga tushdi: 0.0.0.0:%s", config.PORT)
    return runner


async def keep_alive():
    timeout = aiohttp.ClientTimeout(total=15)
    async with aiohttp.ClientSession(timeout=timeout) as session:
        await asyncio.sleep(10)
        while True:
            try:
                db_ok = await db.ping()
                if config.KEEP_ALIVE_URL:
                    url = f"{config.KEEP_ALIVE_URL}/ping?msg=men_ishlayapman"
                    async with session.get(url) as resp:
                        body = await resp.text()
                        logging.info(
                            "Men ishlayapman -> keep-alive so'rov yuborildi (%s): HTTP %s (%s) | DB=%s",
                            url,
                            resp.status,
                            body.strip()[:40],
                            "OK" if db_ok else "ERR",
                        )
                else:
                    logging.info(
                        "Men ishlayapman (uptime: %ss, DB=%s)",
                        int(time.time() - STARTED_AT),
                        "OK" if db_ok else "ERR",
                    )
            except asyncio.CancelledError:
                raise
            except Exception as e:
                logging.warning("Keep-alive xatosi: %s", e)
            await asyncio.sleep(config.KEEP_ALIVE_INTERVAL)


async def setup_webhook(bot: Bot, webhook_url: str, secret: str, allowed_updates: list[str]) -> bool:
    for attempt in range(5):
        try:
            await bot.set_webhook(
                url=webhook_url,
                secret_token=secret,
                allowed_updates=allowed_updates,
                drop_pending_updates=False,
            )
            logging.info("Webhook ulandi: %s", webhook_url)
            return True
        except TelegramRetryAfter as e:
            await asyncio.sleep(e.retry_after + 0.5)
        except Exception as e:
            logging.warning("Webhook ulashda xatolik (%s/5): %s", attempt + 1, e)
            await asyncio.sleep(2)
    return False


async def main():
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(message)s",
    )
    if not config.BOT_TOKEN:
        raise SystemExit("BOT_TOKEN topilmadi (.env yoki Render Environment ni tekshiring)")

    await db.init()

    bot = Bot(
        config.BOT_TOKEN,
        default=DefaultBotProperties(parse_mode=ParseMode.HTML, link_preview_is_disabled=True),
    )
    dp = Dispatcher(storage=MemoryStorage())
    dp.message.outer_middleware(GuardMiddleware())
    dp.callback_query.outer_middleware(GuardMiddleware())
    dp.include_router(user.router)
    dp.include_router(shop.router)
    dp.include_router(auction_nft.router)
    dp.include_router(tools.router)
    dp.include_router(contests.router)
    dp.include_router(admin.router)

    allowed = sorted(set(dp.resolve_used_update_types()) | {"chat_member"})
    base_url = config.WEBHOOK_URL or config.SUGA_URL or config.RENDER_EXTERNAL_URL
    want_webhook = bool(base_url and config.PORT and config.USE_WEBHOOK != "0")
    secret = hashlib.sha256(config.BOT_TOKEN.encode()).hexdigest()[:32] if want_webhook else None

    runner = None
    tasks = []
    try:
        if config.PORT:
            app = build_web_app(dp, bot, webhook_secret=secret)
            runner = await start_web(app)

        tasks.append(asyncio.create_task(contests.scheduler(bot)))
        tasks.append(asyncio.create_task(contests.refresher(bot)))
        tasks.append(asyncio.create_task(auction_nft.extra_scheduler(bot)))
        tasks.append(asyncio.create_task(auction_nft.extra_refresher(bot)))
        tasks.append(asyncio.create_task(h.referral_watcher(bot)))
        tasks.append(asyncio.create_task(keep_alive()))

        me = None
        for attempt in range(3):
            try:
                me = await bot.me()
                break
            except Exception as e:
                if attempt == 2:
                    raise
                logging.warning("Telegram API ulanish qayta urinilmoqda (%s/3): %s", attempt + 1, e)
                await asyncio.sleep(2)
        logging.info("Bot ishga tushdi: @%s | DB: %s", me.username, db.backend())

        if config.WEBAPP_URL:
            try:
                await bot.set_chat_menu_button(
                    menu_button=MenuButtonWebApp(text="🚀 Ilova", web_app=WebAppInfo(url=config.WEBAPP_URL))
                )
                logging.info("Web App menu tugmasi sozlandi: %s", config.WEBAPP_URL)
            except Exception as e:
                logging.warning("Menu tugmasini sozlashda xatolik: %s", e)
            tasks.append(asyncio.create_task(webapp._ensure_emoji_meta(bot)))

        if want_webhook and await setup_webhook(bot, f"{base_url}/webhook", secret, allowed):
            await dp.emit_startup(bot=bot)
            stop_event = asyncio.Event()
            loop = asyncio.get_running_loop()
            for sig in (signal.SIGINT, signal.SIGTERM):
                try:
                    loop.add_signal_handler(sig, stop_event.set)
                except NotImplementedError:
                    pass
            try:
                await stop_event.wait()
            finally:
                await dp.emit_shutdown(bot=bot)
        else:
            await bot.delete_webhook(drop_pending_updates=False)
            await dp.start_polling(bot, allowed_updates=allowed)
    finally:
        for t in tasks:
            t.cancel()
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)
        if runner is not None:
            await runner.cleanup()
        await bot.session.close()
        await db.close()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except (KeyboardInterrupt, SystemExit):
        pass
