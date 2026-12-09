import asyncio
import gzip
import hashlib
import hmac
import io
import json
import logging
import os
import re
import time
from types import SimpleNamespace
from urllib.parse import parse_qsl, quote

from aiohttp import web
from aiogram import Bot

import config
import db
import helpers as h
import kb
from handlers import contests

WEBAPP_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "webapp")
_VALID_STATIC = {"styles.css": "text/css; charset=utf-8", "app.js": "application/javascript; charset=utf-8"}

_emoji_meta = {}
_emoji_meta_loaded = False
_emoji_meta_lock = asyncio.Lock()
_emoji_assets = {}
_emoji_asset_locks = {}


def verify_init_data(raw: str) -> dict | None:
    if not raw or not config.BOT_TOKEN:
        return None
    pairs = parse_qsl(raw, keep_blank_values=True)
    data = dict(pairs)
    provided_hash = data.pop("hash", None)
    if not provided_hash:
        return None
    try:
        auth_date = int(data.get("auth_date", "0"))
    except ValueError:
        return None
    if time.time() - auth_date > 86400:
        return None
    check_str = "\n".join(f"{k}={v}" for k, v in sorted(data.items()))
    secret_key = hmac.new(b"WebAppData", config.BOT_TOKEN.encode(), hashlib.sha256).digest()
    expected = hmac.new(secret_key, check_str.encode(), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(expected, provided_hash):
        return None
    user_raw = data.get("user")
    if not user_raw:
        return None
    try:
        return json.loads(user_raw)
    except Exception:
        return None


async def _auth(request: web.Request):
    raw = request.headers.get("X-Telegram-Init-Data", "")
    tg_user = verify_init_data(raw)
    if not tg_user or not tg_user.get("id"):
        raise web.HTTPUnauthorized(
            text=json.dumps({"ok": False, "error": "Ilovani Telegram bot ichidan oching."}),
            content_type="application/json",
        )
    full_name = " ".join(p for p in (tg_user.get("first_name"), tg_user.get("last_name")) if p) or "Foydalanuvchi"
    u_ns = SimpleNamespace(
        id=int(tg_user["id"]),
        username=tg_user.get("username"),
        full_name=full_name,
    )
    row, _ = await db.ensure_user(u_ns)
    if row["banned"]:
        raise web.HTTPForbidden(
            text=json.dumps({"ok": False, "error": "🚫 Siz bloklangansiz."}),
            content_type="application/json",
        )
    return row, tg_user


async def _ensure_emoji_meta(bot: Bot):
    global _emoji_meta_loaded
    if _emoji_meta_loaded:
        return
    async with _emoji_meta_lock:
        if _emoji_meta_loaded:
            return
        ids = sorted(set(kb._EMOJI.values()))
        if ids:
            try:
                stickers = await bot.get_custom_emoji_stickers(ids)
                for s in stickers:
                    _emoji_meta[str(s.custom_emoji_id)] = s
            except Exception as e:
                logging.warning("Custom emoji metadata olishda xatolik: %s", e)
        _emoji_meta_loaded = True


async def _get_emoji_asset(bot: Bot, eid: str):
    if eid in _emoji_assets:
        return _emoji_assets[eid]
    lock = _emoji_asset_locks.setdefault(eid, asyncio.Lock())
    async with lock:
        if eid in _emoji_assets:
            return _emoji_assets[eid]
        await _ensure_emoji_meta(bot)
        st = _emoji_meta.get(eid)
        if not st:
            return None
        try:
            f = await bot.get_file(st.file_id)
            buf = io.BytesIO()
            await bot.download_file(f.file_path, destination=buf)
            raw = buf.getvalue()
            if st.is_animated:
                data = gzip.decompress(raw)
                res = ("application/json; charset=utf-8", data, "lottie")
            elif st.is_video:
                res = ("video/webm", raw, "webm")
            else:
                res = ("image/webp", raw, "webp")
            _emoji_assets[eid] = res
            return res
        except Exception as e:
            logging.warning("Emoji yuklashda xatolik (%s): %s", eid, e)
            return None


def _channel_dict(r):
    return {
        "chat_id": r["chat_id"],
        "title": r["title"],
        "username": r["username"],
        "url": r["link"] or (f"https://t.me/{r['username']}" if r["username"] else None),
    }


async def _battle_channel_ok(bot: Bot, chat_id: int, uid: int) -> tuple[bool, dict | None]:
    try:
        mem = await bot.get_chat_member(chat_id, uid)
        ok = mem.status in contests.MEMBER or (mem.status == "restricted" and getattr(mem, "is_member", False))
    except Exception:
        ok = True
    if ok:
        return True, None
    ch = await db.fetchone("SELECT * FROM bot_channels WHERE chat_id=?", (chat_id,))
    info = None
    if ch:
        info = {
            "title": ch["title"],
            "username": ch["username"],
            "url": f"https://t.me/{ch['username']}" if ch["username"] else None,
        }
    return False, info


async def _build_bootstrap(bot: Bot, user_row, tg_user: dict) -> dict:
    uid = user_row["id"]
    is_adm = await h.is_admin(uid)
    miss = [] if is_adm else await h.missing_channels(bot, uid)
    if not miss and not is_adm:
        await h.credit_referral(bot, uid)
        user_row = await db.get_user(uid)

    me = await h.bot_username(bot)
    ref_link = f"https://t.me/{me}?start=ref_{uid}"
    share_url = f"https://t.me/share/url?url={quote(ref_link)}&text={quote('⭐ Telegram Stars ishlash uchun botga qo`shiling!')}"

    ref_reward = int(await db.get_setting("ref_reward") or 1)
    min_withdraw = int(await db.get_setting("min_withdraw") or 15)
    battle_hours = int(await db.get_setting("battle_hours") or 24)
    pay_channel = (await db.get_setting("pay_channel") or "").strip()

    boost_active = h.boost_active(user_row)
    boost_days = max(1, int((user_row["boost_until"] - time.time()) // 86400) + 1) if boost_active else 0

    # Battles
    b_rows = await db.fetchall(
        "SELECT b.*, bc.title AS ch_title, bc.username AS ch_username "
        "FROM battles b LEFT JOIN bot_channels bc ON bc.chat_id=b.chat_id "
        "ORDER BY CASE WHEN b.status='active' THEN 0 ELSE 1 END, b.id DESC LIMIT 25"
    )
    battles = []
    for b in b_rows:
        opts = await contests.get_opts(b["id"])
        uv = await db.fetchone("SELECT choice FROM votes WHERE battle_id=? AND user_id=?", (b["id"], uid))
        uj = await db.fetchone("SELECT 1 FROM battle_options WHERE battle_id=? AND owner_id=?", (b["id"], uid))
        total_votes = sum(o["votes"] for o in opts)
        battles.append(
            {
                "id": b["id"],
                "title": re.sub(r"<[^>]+>", "", b["title"] or "OVOZ BATTLE"),
                "status": "done" if (b["status"] != "active" or b["ends_at"] <= time.time()) else "active",
                "ends_at": b["ends_at"],
                "max_part": b["max_part"] or contests.MAX_OPTIONS,
                "channel_title": b["ch_title"] or "",
                "channel_username": b["ch_username"] or "",
                "total_votes": total_votes,
                "user_vote": uv["choice"] if uv else None,
                "user_joined": bool(uj),
                "options": [
                    {
                        "idx": o["idx"],
                        "name": o["name"],
                        "votes": o["votes"],
                        "pct": round((o["votes"] * 100 / total_votes), 1) if total_votes else 0,
                    }
                    for o in opts
                ],
            }
        )

    # Contests
    c_rows = await db.fetchall(
        "SELECT * FROM contests ORDER BY CASE WHEN status='active' THEN 0 ELSE 1 END, id DESC LIMIT 25"
    )
    contests_out = []
    for c in c_rows:
        uj = await db.fetchone("SELECT 1 FROM participants WHERE contest_id=? AND user_id=?", (c["id"], uid))
        req = await contests.required_channels(c)
        contests_out.append(
            {
                "id": c["id"],
                "title": c["title"],
                "prize": c["prize"],
                "winners": c["winners"],
                "participants": c["participants"],
                "max_part": c["max_part"],
                "status": c["status"],
                "user_joined": bool(uj),
                "required_channels": [
                    {
                        "title": ch["title"],
                        "username": ch.get("username"),
                        "url": f"https://t.me/{ch['username']}" if ch.get("username") else None,
                    }
                    for ch in req
                ],
            }
        )

    # 7-day Rating
    r_rows = await db.fetchall(
        "SELECT r.referrer, COUNT(*) c, u.full_name, u.username "
        "FROM referral_log r LEFT JOIN users u ON u.id=r.referrer "
        "WHERE r.ts>=? GROUP BY r.referrer, u.full_name, u.username ORDER BY c DESC LIMIT 10",
        (int(time.time()) - 7 * 86400,),
    )
    rating = [
        {
            "user_id": r["referrer"],
            "name": r["full_name"] or str(r["referrer"]),
            "username": r["username"] or "",
            "count": r["c"],
        }
        for r in r_rows
    ]

    # Top Battle Channels
    tc_rows = await db.fetchall(
        "SELECT bc.chat_id, bc.title, bc.username, COUNT(b.id) c FROM battles b "
        "JOIN bot_channels bc ON bc.chat_id=b.chat_id "
        "GROUP BY bc.chat_id, bc.title, bc.username ORDER BY c DESC LIMIT 10"
    )
    top_channels = [
        {
            "chat_id": r["chat_id"],
            "title": r["title"],
            "username": r["username"] or "",
            "count": r["c"],
            "url": f"https://t.me/{r['username']}" if r["username"] else None,
        }
        for r in tc_rows
    ]

    admin_data = None
    if is_adm:
        day = int(time.time()) - 86400
        pend_rows = await db.fetchall(
            "SELECT w.*, u.full_name, u.username FROM withdrawals w "
            "LEFT JOIN users u ON u.id=w.user_id WHERE w.status='pending' ORDER BY w.id LIMIT 15"
        )
        admin_data = {
            "stats": {
                "users": (await db.fetchone("SELECT COUNT(*) c FROM users"))["c"],
                "today": (await db.fetchone("SELECT COUNT(*) c FROM users WHERE created_at>=?", (day,)))["c"],
                "refs": (await db.fetchone("SELECT COUNT(*) c FROM referral_log"))["c"],
                "stars": (await db.fetchone("SELECT COALESCE(SUM(stars),0) c FROM users"))["c"],
                "paid": (await db.fetchone("SELECT COALESCE(SUM(amount),0) c FROM withdrawals WHERE status='paid'"))["c"],
                "pend": (await db.fetchone("SELECT COUNT(*) c FROM withdrawals WHERE status='pending'"))["c"],
                "battles": (await db.fetchone("SELECT COUNT(*) c FROM battles"))["c"],
                "contests": (await db.fetchone("SELECT COUNT(*) c FROM contests"))["c"],
            },
            "withdrawals": [
                {
                    "id": w["id"],
                    "user_id": w["user_id"],
                    "full_name": w["full_name"] or str(w["user_id"]),
                    "username": w["username"] or "",
                    "amount": w["amount"],
                    "created_at": w["created_at"],
                }
                for w in pend_rows
            ],
        }

    return {
        "ok": True,
        "bot_username": me,
        "emoji_map": kb._EMOJI,
        "user": {
            "id": uid,
            "username": user_row["username"] or "",
            "full_name": user_row["full_name"] or "Foydalanuvchi",
            "photo_url": tg_user.get("photo_url") or "",
            "stars": user_row["stars"],
            "earned": user_row["earned"],
            "referrals": user_row["referrals"],
            "boost_active": boost_active,
            "boost_value": user_row["boost_value"],
            "boost_days": boost_days,
            "reward": user_row["boost_value"] if boost_active else ref_reward,
            "ref_link": ref_link,
            "share_url": share_url,
            "is_admin": is_adm,
            "missing_channels": [_channel_dict(c) for c in miss],
        },
        "settings": {
            "ref_reward": ref_reward,
            "min_withdraw": min_withdraw,
            "battle_hours": battle_hours,
            "pay_channel": pay_channel,
        },
        "battles": battles,
        "contests": contests_out,
        "rating": rating,
        "top_channels": top_channels,
        "admin": admin_data,
    }


def register_routes(app: web.Application, bot: Bot):
    async def index(_request: web.Request) -> web.Response:
        path = os.path.join(WEBAPP_DIR, "index.html")
        return web.FileResponse(path, headers={"Cache-Control": "no-cache, no-store, must-revalidate"})

    async def static_file(request: web.Request) -> web.Response:
        name = request.match_info["name"]
        ctype = _VALID_STATIC.get(name)
        if not ctype:
            raise web.HTTPNotFound()
        path = os.path.join(WEBAPP_DIR, name)
        if not os.path.isfile(path):
            raise web.HTTPNotFound()
        with open(path, "rb") as f:
            return web.Response(
                body=f.read(),
                content_type=ctype.split(";")[0],
                charset="utf-8",
                headers={"Cache-Control": "no-cache"},
            )

    async def emoji_map(_request: web.Request) -> web.Response:
        return web.json_response({"ok": True, "emojis": kb._EMOJI})

    async def emoji_asset(request: web.Request) -> web.Response:
        eid = request.match_info["eid"]
        if eid not in set(kb._EMOJI.values()):
            raise web.HTTPNotFound()
        res = await _get_emoji_asset(bot, eid)
        if not res:
            raise web.HTTPNotFound()
        ctype, payload, kind = res
        return web.Response(
            body=payload,
            content_type=ctype.split(";")[0],
            headers={
                "X-Emoji-Type": kind,
                "Cache-Control": "public, max-age=604800",
            },
        )

    async def api_bootstrap(request: web.Request) -> web.Response:
        user_row, tg_user = await _auth(request)
        return web.json_response(await _build_bootstrap(bot, user_row, tg_user))

    async def api_check_sub(request: web.Request) -> web.Response:
        user_row, _ = await _auth(request)
        uid = user_row["id"]
        miss = [] if await h.is_admin(uid) else await h.missing_channels(bot, uid, use_cache=False)
        if miss:
            return web.json_response(
                {
                    "ok": False,
                    "error": "Hali hamma majburiy kanalga obuna bo'lmadingiz.",
                    "missing_channels": [_channel_dict(c) for c in miss],
                }
            )
        await h.credit_referral(bot, uid)
        return web.json_response({"ok": True})

    async def api_withdraw(request: web.Request) -> web.Response:
        user_row, _ = await _auth(request)
        min_w = int(await db.get_setting("min_withdraw") or 15)
        if user_row["stars"] < min_w:
            return web.json_response(
                {"ok": False, "error": f"Minimal yechib olish: {min_w} Stars. Sizda: {user_row['stars']} Stars"},
                status=400,
            )
        amount = user_row["stars"]
        if not await db.exec_rc("UPDATE users SET stars=stars-? WHERE id=? AND stars>=?", (amount, user_row["id"], amount)):
            return web.json_response({"ok": False, "error": "Balans yetarli emas, qayta urinib ko'ring."}, status=409)
        wid = await db.execute(
            "INSERT INTO withdrawals(user_id,amount,created_at) VALUES(?,?,?)",
            (user_row["id"], amount, int(time.time())),
        )
        text = (
            f"💸 <b>Yangi yechib olish so'rovi #{wid}</b> (Web Ilova)\n\n"
            f"👤 {h.user_link(user_row['id'], user_row['full_name'])}"
            f"{' (@' + user_row['username'] + ')' if user_row['username'] else ''}\n"
            f"🆔 <code>{user_row['id']}</code>\n⭐ <b>{amount} Stars</b>"
        )
        mk = kb.markup([[
            kb.ib("✅ To'landi", cb=f"wd_ok:{wid}", style=kb.SUCCESS),
            kb.ib("❌ Rad etish", cb=f"wd_no:{wid}", style=kb.DANGER),
        ]])
        for aid in await h.all_admins():
            try:
                await bot.send_message(aid, text, reply_markup=mk)
            except Exception:
                pass
        return web.json_response({"ok": True, "wid": wid, "amount": amount})

    async def api_battle_vote(request: web.Request) -> web.Response:
        user_row, _ = await _auth(request)
        bid = int(request.match_info["bid"])
        body = await request.json()
        idx = int(body.get("idx", 0))
        b = await db.fetchone("SELECT * FROM battles WHERE id=?", (bid,))
        if not b or b["status"] != "active" or b["ends_at"] <= time.time():
            return web.json_response({"ok": False, "error": "Bu batl yakunlangan."}, status=400)
        opt = await db.fetchone("SELECT * FROM battle_options WHERE battle_id=? AND idx=?", (bid, idx))
        if not opt:
            return web.json_response({"ok": False, "error": "Ishtirokchi topilmadi."}, status=404)
        ok_ch, ch_info = await _battle_channel_ok(bot, b["chat_id"], user_row["id"])
        if not ok_ch:
            return web.json_response(
                {"ok": False, "error": "Avval batl o'tayotgan kanalga obuna bo'ling.", "channel": ch_info},
                status=403,
            )
        if not await db.exec_rc(
            "INSERT INTO votes(battle_id,user_id,choice) VALUES(?,?,?) ON CONFLICT(battle_id,user_id) DO NOTHING",
            (bid, user_row["id"], idx),
        ):
            return web.json_response({"ok": False, "error": "Siz allaqachon ovoz bergansiz!"}, status=409)
        await db.execute("UPDATE battle_options SET votes=votes+1 WHERE battle_id=? AND idx=?", (bid, idx))
        contests._dirty.add(bid)
        return web.json_response({"ok": True})

    async def api_battle_join(request: web.Request) -> web.Response:
        user_row, _ = await _auth(request)
        bid = int(request.match_info["bid"])
        b = await db.fetchone("SELECT * FROM battles WHERE id=?", (bid,))
        if not b or b["status"] != "active" or b["ends_at"] <= time.time():
            return web.json_response({"ok": False, "error": "Bu batl yakunlangan."}, status=400)
        ok_ch, ch_info = await _battle_channel_ok(bot, b["chat_id"], user_row["id"])
        if not ok_ch:
            return web.json_response(
                {"ok": False, "error": "Avval batl o'tayotgan kanalga obuna bo'ling.", "channel": ch_info},
                status=403,
            )
        uid = user_row["id"]
        name = f"@{user_row['username']}" if user_row["username"] else (user_row["full_name"] or "Ishtirokchi")[:30]
        async with contests._get_battle_lock(bid):
            if await db.fetchone("SELECT 1 FROM battle_options WHERE battle_id=? AND owner_id=?", (bid, uid)):
                return web.json_response({"ok": False, "error": "Siz allaqachon batlda qatnashyapsiz."}, status=409)
            cnt = await db.fetchone("SELECT COUNT(*) c, COALESCE(MAX(idx),0) mx FROM battle_options WHERE battle_id=?", (bid,))
            if cnt["c"] >= (b["max_part"] or contests.MAX_OPTIONS):
                return web.json_response({"ok": False, "error": "Ishtirokchilar soni to'lgan."}, status=400)
            await db.execute(
                "INSERT INTO battle_options(battle_id,idx,name,owner_id) VALUES(?,?,?,?)",
                (bid, cnt["mx"] + 1, name, uid),
            )
        contests._dirty.add(bid)
        return web.json_response({"ok": True, "name": name})

    async def api_contest_join(request: web.Request) -> web.Response:
        user_row, _ = await _auth(request)
        cid = int(request.match_info["cid"])
        c = await db.fetchone("SELECT * FROM contests WHERE id=?", (cid,))
        if not c or c["status"] != "active":
            return web.json_response({"ok": False, "error": "Konkurs yakunlangan."}, status=400)
        if c["participants"] >= c["max_part"]:
            return web.json_response({"ok": False, "error": "Ishtirokchilar soni to'lgan."}, status=400)

        req_chans = await contests.required_channels(c)

        async def check_ch(ch):
            try:
                mem = await bot.get_chat_member(ch["id"], user_row["id"])
                ok = mem.status in contests.MEMBER or (mem.status == "restricted" and getattr(mem, "is_member", False))
            except Exception:
                ok = True
            return None if ok else (f"@{ch['username']}" if ch.get("username") else ch["title"])

        miss = [r for r in await asyncio.gather(*(check_ch(ch) for ch in req_chans)) if r]
        if miss:
            return web.json_response(
                {"ok": False, "error": "Avval kanallarga obuna bo'ling: " + ", ".join(miss)},
                status=403,
            )
        if not await db.exec_rc(
            "INSERT INTO participants(contest_id,user_id) VALUES(?,?) ON CONFLICT(contest_id,user_id) DO NOTHING",
            (c["id"], user_row["id"]),
        ):
            return web.json_response({"ok": False, "error": "Siz allaqachon qatnashyapsiz."}, status=409)
        await db.execute("UPDATE contests SET participants=participants+1 WHERE id=?", (c["id"],))
        c = await db.fetchone("SELECT * FROM contests WHERE id=?", (c["id"],))
        if c["participants"] >= c["max_part"]:
            await contests.finish_contest(bot, c)
        else:
            try:
                await bot.edit_message_reply_markup(
                    chat_id=c["chat_id"], message_id=c["message_id"], reply_markup=contests.contest_kb(c)
                )
            except Exception:
                pass
        return web.json_response({"ok": True})

    async def api_admin_withdraw(request: web.Request) -> web.Response:
        user_row, _ = await _auth(request)
        if not await h.is_admin(user_row["id"]):
            raise web.HTTPForbidden(text=json.dumps({"ok": False, "error": "Ruxsat yo'q"}), content_type="application/json")
        wid = int(request.match_info["wid"])
        body = await request.json()
        action = body.get("action")
        if action not in ("paid", "rejected"):
            return web.json_response({"ok": False, "error": "Noto'g'ri amal"}, status=400)
        w = await db.fetchone("SELECT * FROM withdrawals WHERE id=?", (wid,))
        if not w or w["status"] != "pending":
            return web.json_response({"ok": False, "error": "Bu so'rov allaqachon ko'rib chiqilgan."}, status=409)
        u = await db.get_user(w["user_id"])
        if action == "paid":
            await db.execute("UPDATE withdrawals SET status='paid' WHERE id=?", (wid,))
            msg = f"✅ <b>To'lov amalga oshirildi!</b>\n\n⭐ {w['amount']} Stars (#{wid})"
            pay_ch = (await db.get_setting("pay_channel") or "").strip()
            if pay_ch:
                try:
                    await bot.send_message(
                        pay_ch,
                        f"✅ <b>To'lov amalga oshirildi</b>\n\n👤 {h.esc(u['full_name'] if u else '')}\n⭐ <b>{w['amount']} Stars</b>",
                    )
                except Exception:
                    pass
        else:
            await db.execute("UPDATE withdrawals SET status='rejected' WHERE id=?", (wid,))
            await db.execute("UPDATE users SET stars=stars+? WHERE id=?", (w["amount"], w["user_id"]))
            msg = f"❌ <b>So'rovingiz rad etildi.</b>\n\n⭐ {w['amount']} Stars balansingizga qaytarildi (#{wid})."
        try:
            await bot.send_message(w["user_id"], msg)
        except Exception:
            pass
        return web.json_response({"ok": True})

    async def api_admin_settings(request: web.Request) -> web.Response:
        user_row, _ = await _auth(request)
        if not await h.is_admin(user_row["id"]):
            raise web.HTTPForbidden(text=json.dumps({"ok": False, "error": "Ruxsat yo'q"}), content_type="application/json")
        body = await request.json()
        for key in ("ref_reward", "min_withdraw", "battle_hours"):
            if key in body:
                val = int(body[key])
                if val < 1:
                    return web.json_response({"ok": False, "error": f"{key} musbat son bo'lishi kerak"}, status=400)
                await db.set_setting(key, val)
        return web.json_response({"ok": True})

    app.router.add_get("/webapp", index)
    app.router.add_get("/webapp/", index)
    app.router.add_get("/webapp/static/{name}", static_file)
    app.router.add_get("/api/emoji-map", emoji_map)
    app.router.add_get("/api/emoji/{eid}", emoji_asset)
    app.router.add_get("/api/bootstrap", api_bootstrap)
    app.router.add_post("/api/check-sub", api_check_sub)
    app.router.add_post("/api/withdraw", api_withdraw)
    app.router.add_post("/api/battles/{bid}/vote", api_battle_vote)
    app.router.add_post("/api/battles/{bid}/join", api_battle_join)
    app.router.add_post("/api/contests/{cid}/join", api_contest_join)
    app.router.add_post("/api/admin/withdraw/{wid}", api_admin_withdraw)
    app.router.add_post("/api/admin/settings", api_admin_settings)
