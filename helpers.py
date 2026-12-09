import asyncio
import html
import time
import logging
from datetime import datetime, timezone, timedelta

from aiogram.exceptions import TelegramBadRequest

import db
import config
import kb

TZ = timezone(timedelta(hours=5))  # Toshkent vaqti
_me = None
_cache = {}
_admin_cache = {"ids": None, "exp": 0.0}
_channels_cache = {"rows": None, "exp": 0.0}


def invalidate_admins():
    _admin_cache["exp"] = 0.0


def invalidate_channels():
    _channels_cache["exp"] = 0.0


async def _get_db_admins():
    now = time.time()
    if _admin_cache["ids"] is not None and _admin_cache["exp"] > now:
        return _admin_cache["ids"]
    ids = {r["user_id"] for r in await db.fetchall("SELECT user_id FROM admins")}
    _admin_cache["ids"] = ids
    _admin_cache["exp"] = now + 30
    return ids


async def _get_channels():
    now = time.time()
    if _channels_cache["rows"] is not None and _channels_cache["exp"] > now:
        return _channels_cache["rows"]
    rows = await db.fetchall("SELECT * FROM channels")
    _channels_cache["rows"] = rows
    _channels_cache["exp"] = now + 30
    return rows


def _prune_cache(now: float):
    if len(_cache) <= 5000:
        return
    expired = [k for k, v in _cache.items() if v <= now]
    for k in expired:
        _cache.pop(k, None)
    if len(_cache) > 5000:
        _cache.clear()


async def bot_username(bot):
    global _me
    if not _me:
        _me = (await bot.me()).username
    return _me


def fmt_ts(ts):
    return datetime.fromtimestamp(ts, TZ).strftime("%d.%m.%Y %H:%M")


def esc(s):
    return html.escape(s or "")


def user_link(uid, name):
    return f'<a href="tg://user?id={uid}">{esc(name) or uid}</a>'


def medal(i):
    return ["🥇", "🥈", "🥉"][i] if i < 3 else f"{i + 1}."


async def is_admin(uid):
    if uid in config.ADMIN_IDS:
        return True
    return uid in await _get_db_admins()


async def all_admins():
    ids = set(config.ADMIN_IDS) | await _get_db_admins()
    return list(ids)


async def safe_edit(msg, text, markup=None):
    try:
        await msg.edit_text(text, reply_markup=markup)
    except TelegramBadRequest as e:
        if "not modified" not in str(e):
            logging.warning("edit error: %s", e)


async def base_reward():
    return int(await db.get_setting("ref_reward") or 1)


def boost_active(u):
    return bool(u and u["boost_value"] > 0 and u["boost_until"] > time.time())


async def reward_for(u):
    return u["boost_value"] if boost_active(u) else await base_reward()


async def missing_channels(bot, uid, use_cache=True):
    rows = await _get_channels()
    if not rows:
        return []
    now = time.time()
    _prune_cache(now)
    miss, to_check = [], []
    for r in rows:
        key = (uid, r["chat_id"])
        if use_cache and _cache.get(key, 0) > now:
            continue
        to_check.append(r)

    if not to_check:
        return []

    async def check_one(r):
        try:
            m = await bot.get_chat_member(r["chat_id"], uid)
            ok = m.status in ("creator", "administrator", "member") or (
                m.status == "restricted" and getattr(m, "is_member", False))
        except Exception:
            ok = True  # bot kanalda admin emas bo'lsa — bloklamaymiz
        return r, ok

    results = await asyncio.gather(*(check_one(r) for r in to_check))
    for r, ok in results:
        if ok:
            _cache[(uid, r["chat_id"])] = now + 120
        else:
            miss.append(r)
    return miss


def sub_prompt(miss):
    rows = []
    for r in miss:
        link = r["link"] or (f"https://t.me/{r['username']}" if r["username"] else None)
        if link:
            rows.append([kb.ib(f"📢 {r['title']}", url=link)])
    rows.append([kb.ib("✅ Tekshirish", cb="check_sub", style=kb.SUCCESS)])
    return "❗ <b>Botdan foydalanish uchun quyidagi kanallarga obuna bo'ling:</b>", kb.markup(rows)


async def credit_referral(bot, uid):
    u = await db.get_user(uid)
    if not u or u["credited"] or not u["referred_by"]:
        return
    if not await db.exec_rc("UPDATE users SET credited=1 WHERE id=? AND credited=0", (uid,)):
        return
    r = await db.get_user(u["referred_by"])
    if not r:
        return
    reward = await reward_for(r)
    await db.execute("UPDATE users SET stars=stars+?, earned=earned+?, referrals=referrals+1 WHERE id=?",
                     (reward, reward, r["id"]))
    await db.execute("INSERT INTO referral_log(referrer,referred,reward,ts) VALUES(?,?,?,?)",
                     (r["id"], uid, reward, int(time.time())))
    try:
        await bot.send_message(
            r["id"],
            f"🎉 <b>Yangi do'st qo'shildi!</b>\n\n👤 {user_link(uid, u['full_name'])} sizning havolangiz orqali botga kirdi.\n"
            f"⭐ Hisobingizga <b>+{reward} Stars</b> qo'shildi.")
    except Exception:
        pass


async def menu_for(uid):
    return kb.main_menu(await is_admin(uid))
