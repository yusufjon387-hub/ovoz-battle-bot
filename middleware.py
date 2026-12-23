from aiogram import BaseMiddleware
from aiogram.types import Message, CallbackQuery

import db
import helpers as h


class GuardMiddleware(BaseMiddleware):
    async def __call__(self, handler, event, data):
        bot = data["bot"]
        user = event.from_user
        if not user or user.is_bot:
            return await handler(event, data)

        if isinstance(event, Message):
            if event.chat.type != "private":
                return await handler(event, data)
            ref = None
            if event.text and event.text.startswith("/start"):
                parts = event.text.split(maxsplit=1)
                if len(parts) > 1 and parts[1].startswith("ref_") and parts[1][4:].isdigit():
                    ref = int(parts[1][4:])
            row, _ = await db.ensure_user(user, ref)
        else:
            row, _ = await db.ensure_user(user)

        if row["banned"]:
            if isinstance(event, CallbackQuery):
                await event.answer("🚫 Siz bloklangansiz.", show_alert=True)
            else:
                await event.answer("🚫 Siz bloklangansiz.")
            return

        if await h.is_admin(user.id):
            return await handler(event, data)

        is_check = isinstance(event, CallbackQuery) and event.data == "check_sub"
        if not is_check:
            miss = await h.missing_channels(bot, user.id)
            if miss:
                if row["credited"] == 1:
                    await h.clawback_referral(bot, user.id, miss[0]["title"])
                if isinstance(event, CallbackQuery):
                    await event.answer("❗ Avval majburiy kanallarga obuna bo'ling va botga /start bosing.",
                                       show_alert=True)
                else:
                    text, mk = h.sub_prompt(miss)
                    await event.answer(text, reply_markup=mk)
                return
            await h.credit_referral(bot, user.id)
        return await handler(event, data)
