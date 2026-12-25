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


def invalidate_channel_user(uid: int, chat_id: int):
    _cache.pop((uid, chat_id), None)


def pe(emoji: str) -> str:
    cid = kb._EMOJI.get(emoji.replace("\ufe0f", ""))
    if cid:
        return f'<tg-emoji emoji-id="{cid}">{emoji}</tg-emoji>'
    return emoji


async def is_mandatory_channel(chat_id: int) -> str | None:
    for r in await _get_channels():
        if r["chat_id"] == chat_id:
            return r["title"]
    return None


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
    nums = ["1️⃣", "2️⃣", "3️⃣", "4️⃣", "5️⃣", "6️⃣", "7️⃣", "8️⃣", "9️⃣", "🔟"]
    ch_lines = []
    for i, r in enumerate(miss):
        num = nums[i] if i < len(nums) else f"{i + 1}."
        uname = f" (@{r['username']})" if r["username"] else ""
        ch_lines.append(f"{num} <b>{esc(r['title'])}</b>{esc(uname)}")
        link = r["link"] or (f"https://t.me/{r['username']}" if r["username"] else None)
        if link:
            rows.append([kb.ib(f"📢 {r['title']}", url=link, style=kb.PRIMARY)])
    rows.append([kb.ib("✅ Obunani tekshirish", cb="check_sub", style=kb.SUCCESS)])
    text = (
        f"<blockquote>{pe('🔒')} <b>Majburiy obuna</b>\n\n"
        f"Bot va Web Ilovaning barcha imkoniyatlaridan foydalanish uchun quyidagi <b>{len(miss)} ta</b> kanalga obuna bo'ling:</blockquote>\n\n"
        + "\n".join(ch_lines)
        + "\n\n<blockquote>✅ Obuna bo'lgach, pastdagi <b>«Obunani tekshirish»</b> tugmasini bosing.</blockquote>"
    )
    return text, kb.markup(rows)


async def credit_referral(bot, uid):
    u = await db.get_user(uid)
    if not u or u["credited"] == 1 or not u["referred_by"]:
        return
    if not await db.exec_rc("UPDATE users SET credited=1, left_channel='', left_at=0 WHERE id=? AND credited IN (0, -1)", (uid,)):
        return
    r = await db.get_user(u["referred_by"])
    if not r:
        return
    reward = await reward_for(r)
    await db.execute("UPDATE users SET stars=stars+?, earned=earned+?, referrals=referrals+1 WHERE id=?",
                     (reward, reward, r["id"]))
    await db.execute("INSERT INTO referral_log(referrer,referred,reward,ts) VALUES(?,?,?,?)",
                     (r["id"], uid, reward, int(time.time())))
    uname = f" (@{u['username']})" if u["username"] else ""
    try:
        await bot.send_message(
            r["id"],
            f"{pe('🎉')} <b>Yangi do'st qo'shildi!</b>\n\n"
            f"{pe('👤')} {user_link(uid, u['full_name'])}{uname} sizning havolangiz orqali botga kirdi.\n"
            f"{pe('⭐')} Hisobingizga <b>+{reward} Stars</b> qo'shildi.")
    except Exception:
        pass


async def clawback_referral(bot, uid: int, channel_title: str = "") -> bool:
    """Deduct previously credited referral reward when referred user leaves a mandatory channel/group."""
    now = int(time.time())
    if not await db.exec_rc(
        "UPDATE users SET credited=-1, left_channel=?, left_at=? WHERE id=? AND credited=1",
        (channel_title or "", now, uid),
    ):
        return False
    u = await db.get_user(uid)
    rlog = await db.fetchone(
        "SELECT id, referrer, reward FROM referral_log WHERE referred=? ORDER BY id DESC LIMIT 1",
        (uid,),
    )
    referrer_id = rlog["referrer"] if rlog else (u["referred_by"] if u else None)
    reward = int(rlog["reward"]) if rlog else await base_reward()
    if rlog:
        await db.execute("DELETE FROM referral_log WHERE id=?", (rlog["id"],))
    if not referrer_id:
        return True
    await db.execute(
        "UPDATE users SET "
        "stars = CASE WHEN stars >= ? THEN stars - ? ELSE 0 END, "
        "earned = CASE WHEN earned >= ? THEN earned - ? ELSE 0 END, "
        "referrals = CASE WHEN referrals >= 1 THEN referrals - 1 ELSE 0 END "
        "WHERE id=?",
        (reward, reward, reward, reward, referrer_id),
    )
    ch_txt = f" (<b>{esc(channel_title)}</b>)" if channel_title else ""
    uname = f" (@{u['username']})" if u and u["username"] else ""
    try:
        await bot.send_message(
            referrer_id,
            f"{pe('🚫')} <b>Referal majburiy kanaldan chiqib ketdi!</b>\n\n"
            f"{pe('👤')} {user_link(uid, u['full_name'] if u else str(uid))}{uname} majburiy kanal/guruhdan{ch_txt} chiqib ketgani uchun "
            f"hisobingizdan <b>-{reward} Stars</b> yechildi.",
        )
    except Exception:
        pass
    return True


async def get_referral_summary(uid: int) -> dict:
    """Return full referral breakdown for a user: totals, invited list with @username, and left-channel details."""
    rows = await db.fetchall(
        "SELECT id, username, full_name, credited, left_channel, left_at, created_at "
        "FROM users WHERE referred_by=? ORDER BY created_at DESC LIMIT 100",
        (uid,),
    )
    active, left, pending = [], [], []
    all_list = []
    for r in rows:
        item = {
            "id": r["id"],
            "username": r["username"] or "",
            "full_name": r["full_name"] or str(r["id"]),
            "credited": int(r["credited"] or 0),
            "left_channel": r["left_channel"] or "",
            "left_at": int(r["left_at"] or 0),
            "created_at": int(r["created_at"] or 0),
        }
        all_list.append(item)
        if item["credited"] == 1:
            active.append(item)
        elif item["credited"] == -1:
            left.append(item)
        else:
            pending.append(item)
    return {
        "total": len(all_list),
        "active_count": len(active),
        "left_count": len(left),
        "pending_count": len(pending),
        "all": all_list,
        "active": active,
        "left": left,
        "pending": pending,
    }


async def referral_watcher(bot):
    """Periodically verify credited referrals remain subscribed to mandatory channels."""
    cursor_uid = 0
    while True:
        try:
            chans = await _get_channels()
            if chans:
                rows = await db.fetchall(
                    "SELECT id FROM users WHERE credited=1 AND referred_by IS NOT NULL AND id>? ORDER BY id ASC LIMIT 25",
                    (cursor_uid,),
                )
                if not rows and cursor_uid > 0:
                    cursor_uid = 0
                    rows = await db.fetchall(
                        "SELECT id FROM users WHERE credited=1 AND referred_by IS NOT NULL ORDER BY id ASC LIMIT 25"
                    )
                for r in rows:
                    uid = r["id"]
                    cursor_uid = uid
                    miss = await missing_channels(bot, uid, use_cache=False)
                    if miss:
                        await clawback_referral(bot, uid, miss[0]["title"])
                    await asyncio.sleep(0.05)
        except asyncio.CancelledError:
            raise
        except Exception:
            logging.exception("referral_watcher error")
        await asyncio.sleep(180)


async def menu_for(uid):
    return kb.main_menu(await is_admin(uid))
