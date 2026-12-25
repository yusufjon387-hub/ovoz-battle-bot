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
from aiogram.exceptions import TelegramBadRequest, TelegramForbiddenError, TelegramRetryAfter

import config
import db
import gifts_catalog as gc
import helpers as h
import kb
from handlers import contests, auction_nft


WEBAPP_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "webapp")
_VALID_STATIC = {
    "styles.css": "text/css; charset=utf-8",
    "app.js": "application/javascript; charset=utf-8",
    "lottie.min.js": "application/javascript; charset=utf-8",
}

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


def _in_clause(ids: list[int]) -> tuple[str, tuple[int, ...]]:
    return ",".join("?" for _ in ids), tuple(ids)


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

    ref_reward, min_withdraw, battle_hours, pay_channel, pay_card = await asyncio.gather(
        db.get_setting("ref_reward"),
        db.get_setting("min_withdraw"),
        db.get_setting("battle_hours"),
        db.get_setting("pay_channel"),
        db.get_setting("pay_card"),
    )
    ref_reward = int(ref_reward or 1)
    min_withdraw = int(min_withdraw or 15)
    battle_hours = int(battle_hours or 24)
    pay_channel = (pay_channel or "").strip()
    pay_card = (pay_card or "").strip()

    boost_active = h.boost_active(user_row)
    boost_days = max(1, int((user_row["boost_until"] - time.time()) // 86400) + 1) if boost_active else 0
    now = int(time.time())

    # Parallel top-level queries
    (
        b_rows,
        c_rows,
        a_rows,
        nb_rows,
        r_rows,
        tc_rows,
        my_gifts,
        my_shop,
        my_topups,
        ref_summary,
    ) = await asyncio.gather(
        db.fetchall(
            "SELECT b.*, bc.title AS ch_title, bc.username AS ch_username "
            "FROM battles b LEFT JOIN bot_channels bc ON bc.chat_id=b.chat_id "
            "ORDER BY CASE WHEN b.status='active' THEN 0 ELSE 1 END, b.id DESC LIMIT 20"
        ),
        db.fetchall(
            "SELECT * FROM contests ORDER BY CASE WHEN status='active' THEN 0 ELSE 1 END, id DESC LIMIT 20"
        ),
        db.fetchall(
            "SELECT a.*, u.full_name AS leader_name, u.username AS leader_username "
            "FROM auctions a LEFT JOIN users u ON u.id=a.highest_bidder "
            "ORDER BY CASE WHEN a.status='active' THEN 0 ELSE 1 END, a.id DESC LIMIT 20"
        ),
        db.fetchall(
            "SELECT nb.*, bc.title AS ch_title, bc.username AS ch_username "
            "FROM nft_battles nb LEFT JOIN bot_channels bc ON bc.chat_id=nb.chat_id "
            "ORDER BY CASE WHEN nb.status='active' THEN 0 ELSE 1 END, nb.id DESC LIMIT 20"
        ),
        db.fetchall(
            "SELECT r.referrer, COUNT(*) c, u.full_name, u.username "
            "FROM referral_log r LEFT JOIN users u ON u.id=r.referrer "
            "WHERE r.ts>=? GROUP BY r.referrer, u.full_name, u.username ORDER BY c DESC LIMIT 10",
            (now - 7 * 86400,),
        ),
        db.fetchall(
            "SELECT bc.chat_id, bc.title, bc.username, COUNT(b.id) c FROM battles b "
            "JOIN bot_channels bc ON bc.chat_id=b.chat_id "
            "GROUP BY bc.chat_id, bc.title, bc.username ORDER BY c DESC LIMIT 10"
        ),
        db.fetchall("SELECT * FROM gift_orders WHERE user_id=? ORDER BY id DESC LIMIT 10", (uid,)),
        db.fetchall("SELECT * FROM shop_orders WHERE user_id=? ORDER BY id DESC LIMIT 10", (uid,)),
        db.fetchall("SELECT * FROM topups WHERE user_id=? ORDER BY id DESC LIMIT 8", (uid,)),
        h.get_referral_summary(uid),
    )

    # Batch sub-queries for battles, contests, nft_battles (eliminates N+1 lag!)
    b_ids = [b["id"] for b in b_rows]
    c_ids = [c["id"] for c in c_rows]
    nb_ids = [nb["id"] for nb in nb_rows]

    async def _empty():
        return []

    if b_ids:
        ph_b, p_b = _in_clause(b_ids)
        b_opts_q = db.fetchall(f"SELECT * FROM battle_options WHERE battle_id IN ({ph_b}) ORDER BY votes DESC, idx", p_b)
        b_votes_q = db.fetchall(f"SELECT battle_id, choice FROM votes WHERE user_id=? AND battle_id IN ({ph_b})", (uid, *p_b))
        b_joins_q = db.fetchall(f"SELECT DISTINCT battle_id FROM battle_options WHERE owner_id=? AND battle_id IN ({ph_b})", (uid, *p_b))
    else:
        b_opts_q = b_votes_q = b_joins_q = _empty()

    if c_ids:
        ph_c, p_c = _in_clause(c_ids)
        c_joins_q = db.fetchall(f"SELECT contest_id FROM participants WHERE user_id=? AND contest_id IN ({ph_c})", (uid, *p_c))
        c_chans_q = db.fetchall(
            f"SELECT DISTINCT chat_id, title, username FROM bot_channels WHERE chat_id IN ({','.join('?' for _ in {c['chat_id'] for c in c_rows})})",
            tuple({c["chat_id"] for c in c_rows}),
        )
    else:
        c_joins_q = c_chans_q = _empty()

    if nb_ids:
        ph_nb, p_nb = _in_clause(nb_ids)
        nb_entries_q = db.fetchall(f"SELECT * FROM nft_entries WHERE battle_id IN ({ph_nb}) ORDER BY votes DESC, idx", p_nb)
        nb_votes_q = db.fetchall(f"SELECT battle_id, choice FROM nft_votes WHERE user_id=? AND battle_id IN ({ph_nb})", (uid, *p_nb))
    else:
        nb_entries_q = nb_votes_q = _empty()

    b_opts_all, b_votes_all, b_joins_all, c_joins_all, c_chans_all, nb_entries_all, nb_votes_all = await asyncio.gather(
        b_opts_q, b_votes_q, b_joins_q, c_joins_q, c_chans_q, nb_entries_q, nb_votes_q
    )

    opts_by_b: dict[int, list] = {}
    for o in b_opts_all:
        opts_by_b.setdefault(o["battle_id"], []).append(o)
    vote_by_b = {r["battle_id"]: r["choice"] for r in b_votes_all}
    join_by_b = {r["battle_id"] for r in b_joins_all}

    battles = []
    for b in b_rows:
        bid = b["id"]
        opts = opts_by_b.get(bid, [])
        total_votes = sum(o["votes"] for o in opts)
        battles.append(
            {
                "id": bid,
                "title": re.sub(r"<[^>]+>", "", b["title"] or "OVOZ BATTLE"),
                "status": "done" if (b["status"] != "active" or b["ends_at"] <= now) else "active",
                "ends_at": b["ends_at"],
                "max_part": b["max_part"] or contests.MAX_OPTIONS,
                "channel_title": b["ch_title"] or "",
                "channel_username": b["ch_username"] or "",
                "total_votes": total_votes,
                "user_vote": vote_by_b.get(bid),
                "user_joined": bid in join_by_b,
                "can_finish": (b["creator"] == uid or is_adm),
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

    c_joined_set = {r["contest_id"] for r in c_joins_all}
    bot_ch_map = {r["chat_id"]: r for r in c_chans_all}
    contests_out = []
    for c in c_rows:
        req = []
        main_ch = bot_ch_map.get(c["chat_id"])
        if main_ch:
            req.append({"title": main_ch["title"], "username": main_ch["username"], "url": f"https://t.me/{main_ch['username']}" if main_ch["username"] else None})
        for ec in json.loads(c["req"] or "[]"):
            req.append({"title": ec["title"], "username": ec.get("username"), "url": f"https://t.me/{ec['username']}" if ec.get("username") else None})
        contests_out.append(
            {
                "id": c["id"],
                "title": c["title"],
                "prize": c["prize"],
                "winners": c["winners"],
                "participants": c["participants"],
                "max_part": c["max_part"],
                "status": c["status"],
                "user_joined": c["id"] in c_joined_set,
                "can_finish": (c["creator"] == uid or is_adm),
                "required_channels": req,
            }
        )

    auctions = [
        {
            "id": a["id"],
            "title": a["title"],
            "item_desc": a["item_desc"] or "",
            "currency": a["currency"],
            "start_price": a["start_price"],
            "min_step": a["min_step"],
            "current_price": a["current_price"],
            "next_min": a["start_price"] if a["bids_count"] == 0 else (a["current_price"] + a["min_step"]),
            "bids_count": a["bids_count"],
            "highest_bidder": a["highest_bidder"],
            "leader_name": a["leader_name"] or "",
            "leader_username": a["leader_username"] or "",
            "ends_at": a["ends_at"],
            "status": "done" if (a["status"] != "active" or a["ends_at"] <= now) else "active",
            "can_finish": (a["creator"] == uid or is_adm),
        }
        for a in a_rows
    ]

    entries_by_nb: dict[int, list] = {}
    for e in nb_entries_all:
        entries_by_nb.setdefault(e["battle_id"], []).append(e)
    vote_by_nb = {r["battle_id"]: r["choice"] for r in nb_votes_all}

    nft_battles = []
    for nb in nb_rows:
        nbid = nb["id"]
        entries = entries_by_nb.get(nbid, [])
        total_v = sum(e["votes"] for e in entries)
        nft_battles.append(
            {
                "id": nbid,
                "title": nb["title"],
                "prize": nb["prize"] or "",
                "max_part": nb["max_part"] or 30,
                "ends_at": nb["ends_at"],
                "status": "done" if (nb["status"] != "active" or nb["ends_at"] <= now) else "active",
                "channel_title": nb["ch_title"] or "",
                "channel_username": nb["ch_username"] or "",
                "total_votes": total_v,
                "user_vote": vote_by_nb.get(nbid),
                "user_joined": any(e["owner_id"] == uid for e in entries),
                "can_finish": (nb["creator"] == uid or is_adm),
                "entries": [
                    {
                        "idx": e["idx"],
                        "name": e["nft_name"],
                        "link": e["nft_link"] or "",
                        "emoji": e["emoji"] or "💎",
                        "votes": e["votes"],
                        "pct": round((e["votes"] * 100 / total_v), 1) if total_v else 0,
                    }
                    for e in entries
                ],
            }
        )

    rating = [
        {"user_id": r["referrer"], "name": r["full_name"] or str(r["referrer"]), "username": r["username"] or "", "count": r["c"]}
        for r in r_rows
    ]
    top_channels = [
        {"chat_id": r["chat_id"], "title": r["title"], "username": r["username"] or "", "count": r["c"], "url": f"https://t.me/{r['username']}" if r["username"] else None}
        for r in tc_rows
    ]

    admin_data = None
    if is_adm:
        day = now - 86400
        (
            pend_rows,
            ch_rows,
            adm_rows,
            tu_rows,
            go_rows,
            so_rows,
            st_users,
            st_today,
            st_refs,
            st_stars,
            st_som,
            st_paid,
            st_pend,
            st_tu,
            st_gf,
            st_sh,
            st_bt,
            st_ct,
            st_au,
            st_nb,
            left_rows,
        ) = await asyncio.gather(
            db.fetchall("SELECT w.*, u.full_name, u.username FROM withdrawals w LEFT JOIN users u ON u.id=w.user_id WHERE w.status='pending' ORDER BY w.id LIMIT 15"),
            db.fetchall("SELECT * FROM channels ORDER BY id"),
            db.fetchall("SELECT user_id FROM admins ORDER BY user_id"),
            db.fetchall("SELECT t.*, u.full_name, u.username FROM topups t LEFT JOIN users u ON u.id=t.user_id WHERE t.status='pending' ORDER BY t.id LIMIT 15"),
            db.fetchall("SELECT g.*, u.full_name, u.username FROM gift_orders g LEFT JOIN users u ON u.id=g.user_id WHERE g.status='pending' ORDER BY g.id LIMIT 15"),
            db.fetchall("SELECT s.*, u.full_name, u.username FROM shop_orders s LEFT JOIN users u ON u.id=s.user_id WHERE s.status='pending' ORDER BY s.id LIMIT 15"),
            db.fetchone("SELECT COUNT(*) c FROM users"),
            db.fetchone("SELECT COUNT(*) c FROM users WHERE created_at>=?", (day,)),
            db.fetchone("SELECT COUNT(*) c FROM referral_log"),
            db.fetchone("SELECT COALESCE(SUM(stars),0) c FROM users"),
            db.fetchone("SELECT COALESCE(SUM(som_balance),0) c FROM users"),
            db.fetchone("SELECT COALESCE(SUM(amount),0) c FROM withdrawals WHERE status='paid'"),
            db.fetchone("SELECT COUNT(*) c FROM withdrawals WHERE status='pending'"),
            db.fetchone("SELECT COUNT(*) c FROM topups WHERE status='pending'"),
            db.fetchone("SELECT COUNT(*) c FROM gift_orders WHERE status='pending'"),
            db.fetchone("SELECT COUNT(*) c FROM shop_orders WHERE status='pending'"),
            db.fetchone("SELECT COUNT(*) c FROM battles"),
            db.fetchone("SELECT COUNT(*) c FROM contests"),
            db.fetchone("SELECT COUNT(*) c FROM auctions"),
            db.fetchone("SELECT COUNT(*) c FROM nft_battles"),
            db.fetchall(
                "SELECT u.id, u.username, u.full_name, u.referred_by, u.left_channel, u.left_at, "
                "r.username AS ref_username, r.full_name AS ref_name "
                "FROM users u LEFT JOIN users r ON r.id=u.referred_by "
                "WHERE u.credited=-1 ORDER BY u.left_at DESC, u.id DESC LIMIT 40"
            ),
        )
        admin_data = {
            "stats": {
                "users": st_users["c"],
                "today": st_today["c"],
                "refs": st_refs["c"],
                "stars": st_stars["c"],
                "som": st_som["c"],
                "paid": st_paid["c"],
                "pend": st_pend["c"],
                "tu_pend": st_tu["c"],
                "g_pend": st_gf["c"] + st_sh["c"],
                "battles": st_bt["c"],
                "contests": st_ct["c"],
                "auctions": st_au["c"],
                "nft_battles": st_nb["c"],
                "left_count": len(left_rows),
            },
            "left_users": [
                {
                    "id": lr["id"],
                    "username": lr["username"] or "",
                    "full_name": lr["full_name"] or str(lr["id"]),
                    "referred_by": lr["referred_by"],
                    "ref_username": lr["ref_username"] or "",
                    "ref_name": lr["ref_name"] or "",
                    "left_channel": lr["left_channel"] or "",
                    "left_at": int(lr["left_at"] or 0),
                }
                for lr in left_rows
            ],
            "withdrawals": [
                {"id": w["id"], "user_id": w["user_id"], "full_name": w["full_name"] or str(w["user_id"]), "username": w["username"] or "", "amount": w["amount"], "created_at": w["created_at"]}
                for w in pend_rows
            ],
            "topups": [
                {"id": t["id"], "user_id": t["user_id"], "full_name": t["full_name"] or str(t["user_id"]), "username": t["username"] or "", "amount": t["amount"], "note": t["note"] or "", "has_photo": bool(t["proof_file_id"])}
                for t in tu_rows
            ],
            "gift_orders": [
                {"id": g["id"], "user_id": g["user_id"], "full_name": g["full_name"] or str(g["user_id"]), "username": g["username"] or "", "target": g["target"], "gift_emoji": g["gift_emoji"], "gift_stars": g["gift_stars"], "price_som": g["price_som"], "note": g["note"] or ""}
                for g in go_rows
            ],
            "shop_orders": [
                {"id": s["id"], "user_id": s["user_id"], "full_name": s["full_name"] or str(s["user_id"]), "username": s["username"] or "", "category": s["category"], "title": s["title"], "target": s["target"], "price_som": s["price_som"], "bonus_text": s["bonus_text"] or "", "note": s["note"] or ""}
                for s in so_rows
            ],
            "channels": [_channel_dict(c) | {"id": c["id"]} for c in ch_rows],
            "primary_admins": list(config.ADMIN_IDS),
            "db_admins": [r["user_id"] for r in adm_rows],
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
            "som_balance": user_row["som_balance"],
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
        "referrals_detail": {
            "total": ref_summary["total"],
            "active_count": ref_summary["active_count"],
            "left_count": ref_summary["left_count"],
            "pending_count": ref_summary["pending_count"],
            "items": ref_summary["all"],
        },
        "settings": {
            "ref_reward": ref_reward,
            "min_withdraw": min_withdraw,
            "battle_hours": battle_hours,
            "pay_channel": pay_channel,
            "pay_card": pay_card,
        },
        "gifts": gc.GIFTS,
        "stars_packs": gc.STARS_PACKS,
        "premium_packs": gc.PREMIUM_PACKS,
        "nft_packs": gc.NFT_PACKS,
        "my_gift_orders": [
            {"id": r["id"], "target": r["target"], "gift_emoji": r["gift_emoji"], "gift_stars": r["gift_stars"], "price_som": r["price_som"], "status": r["status"], "created_at": r["created_at"]}
            for r in my_gifts
        ],
        "my_shop_orders": [
            {"id": r["id"], "category": r["category"], "title": r["title"], "target": r["target"], "price_som": r["price_som"], "bonus_text": r["bonus_text"] or "", "status": r["status"], "created_at": r["created_at"]}
            for r in my_shop
        ],
        "my_topups": [
            {"id": r["id"], "amount": r["amount"], "status": r["status"], "created_at": r["created_at"]}
            for r in my_topups
        ],
        "battles": battles,
        "nft_battles": nft_battles,
        "auctions": auctions,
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

    async def api_battle_create(request: web.Request) -> web.Response:
        user_row, _ = await _auth(request)
        body = await request.json()
        raw_ch = str(body.get("channel", "")).strip()
        if not raw_ch:
            return web.json_response({"ok": False, "error": "Kanal @username kiriting."}, status=400)
        chat, err = await contests.validate_channel(bot, user_row["id"], raw_ch)
        if err:
            return web.json_response({"ok": False, "error": err}, status=400)

        raw_title = str(body.get("title", "")).strip()
        title = h.esc(raw_title) if raw_title else h.esc(f"{(chat.title or 'OVOZ BATTLE').upper()} !")
        raw_body = str(body.get("body", "")).strip()
        post_body = h.esc(raw_body) if raw_body else None
        raw_names = str(body.get("names", "")).strip()
        names = contests.parse_names(raw_names) if raw_names else []
        try:
            max_part = int(body.get("max_part", 50))
            hours = int(body.get("hours", int(await db.get_setting("battle_hours") or 24)))
        except (TypeError, ValueError):
            return web.json_response({"ok": False, "error": "Son qiymatlari noto'g'ri."}, status=400)

        min_mp = max(2, len(names))
        if not min_mp <= max_part <= contests.MAX_OPTIONS:
            return web.json_response(
                {"ok": False, "error": f"Maksimal ishtirokchilar {min_mp} dan {contests.MAX_OPTIONS} gacha bo'lishi kerak."},
                status=400,
            )
        if not 1 <= hours <= 720:
            return web.json_response({"ok": False, "error": "Davomiyligi 1 dan 720 soatgacha bo'lishi kerak."}, status=400)

        try:
            bid = await contests.post_battle(bot, chat.id, title, names, hours, max_part, user_row["id"], post_body)
        except Exception as e:
            return web.json_response({"ok": False, "error": f"Kanalga yuborib bo'lmadi: {e}"}, status=400)
        return web.json_response({"ok": True, "battle_id": bid})

    async def api_battle_finish(request: web.Request) -> web.Response:
        user_row, _ = await _auth(request)
        bid = int(request.match_info["bid"])
        b = await db.fetchone("SELECT * FROM battles WHERE id=?", (bid,))
        if not b or (user_row["id"] != b["creator"] and not await h.is_admin(user_row["id"])):
            return web.json_response({"ok": False, "error": "Ruxsat yo'q."}, status=403)
        if b["status"] != "active":
            return web.json_response({"ok": False, "error": "Batl allaqachon yakunlangan."}, status=400)
        await contests.finish_battle(bot, b)
        return web.json_response({"ok": True})

    async def api_contest_create(request: web.Request) -> web.Response:
        user_row, _ = await _auth(request)
        body = await request.json()
        raw_ch = str(body.get("channel", "")).strip()
        title = str(body.get("title", "")).strip()
        prize = str(body.get("prize", "")).strip()
        if not raw_ch or not title or not prize:
            return web.json_response({"ok": False, "error": "Kanal, nomi va sovrinni kiriting."}, status=400)
        chat, err = await contests.validate_channel(bot, user_row["id"], raw_ch)
        if err:
            return web.json_response({"ok": False, "error": err}, status=400)

        extra, errs = [], []
        raw_extra = str(body.get("extra", "")).strip()
        if raw_extra and raw_extra != "0":
            for raw in re.split(r"[\s,]+", raw_extra):
                if not raw:
                    continue
                try:
                    ec = await bot.get_chat(contests.parse_chat(raw))
                    bm = await bot.get_chat_member(ec.id, bot.id)
                    if bm.status not in ("administrator", "creator") or not ec.username:
                        raise ValueError
                    extra.append({"id": ec.id, "title": ec.title, "username": ec.username})
                except Exception:
                    errs.append(raw)
        if errs:
            return web.json_response(
                {"ok": False, "error": "Qo'shimcha kanallar topilmadi yoki bot admin emas: " + ", ".join(errs)},
                status=400,
            )

        try:
            max_part = int(body.get("max_part", 100))
            winners = int(body.get("winners", 1))
        except (TypeError, ValueError):
            return web.json_response({"ok": False, "error": "Son qiymatlari noto'g'ri."}, status=400)
        if not 2 <= max_part <= 100000:
            return web.json_response({"ok": False, "error": "Maksimal ishtirokchilar 2 dan 100000 gacha bo'lishi kerak."}, status=400)
        if not 1 <= winners <= min(50, max_part):
            return web.json_response({"ok": False, "error": f"G'oliblar soni 1 dan {min(50, max_part)} gacha bo'lishi kerak."}, status=400)

        cid = await db.execute(
            "INSERT INTO contests(chat_id,title,prize,winners,ends_at,creator,max_part,req) VALUES(?,?,?,?,?,?,?,?)",
            (chat.id, title, prize, winners, 0, user_row["id"], max_part, json.dumps(extra)),
        )
        c = await db.fetchone("SELECT * FROM contests WHERE id=?", (cid,))
        try:
            msg = await bot.send_message(chat.id, await contests.contest_text(c), reply_markup=contests.contest_kb(c))
        except Exception as e:
            await db.execute("DELETE FROM contests WHERE id=?", (cid,))
            return web.json_response({"ok": False, "error": f"Kanalga yuborib bo'lmadi: {e}"}, status=400)
        await db.execute("UPDATE contests SET message_id=? WHERE id=?", (msg.message_id, cid))
        return web.json_response({"ok": True, "contest_id": cid})

    async def api_contest_finish(request: web.Request) -> web.Response:
        user_row, _ = await _auth(request)
        cid = int(request.match_info["cid"])
        c = await db.fetchone("SELECT * FROM contests WHERE id=?", (cid,))
        if not c or (user_row["id"] != c["creator"] and not await h.is_admin(user_row["id"])):
            return web.json_response({"ok": False, "error": "Ruxsat yo'q."}, status=403)
        if c["status"] != "active":
            return web.json_response({"ok": False, "error": "Konkurs allaqachon yakunlangan."}, status=400)
        await contests.finish_contest(bot, c)
        return web.json_response({"ok": True})

    async def _require_admin(request: web.Request):
        user_row, _ = await _auth(request)
        if not await h.is_admin(user_row["id"]):
            raise web.HTTPForbidden(text=json.dumps({"ok": False, "error": "Ruxsat yo'q"}), content_type="application/json")
        return user_row

    async def api_admin_broadcast(request: web.Request) -> web.Response:
        admin_row = await _require_admin(request)
        body = await request.json()
        text = str(body.get("text", "")).strip()
        if not text:
            return web.json_response({"ok": False, "error": "Xabar matnini kiriting."}, status=400)
        users = [r["id"] for r in await db.fetchall("SELECT id FROM users WHERE banned=0")]
        safe_text = h.esc(text)

        async def run():
            ok = blocked = deactivated = other = 0
            for uid in users:
                try:
                    await bot.send_message(uid, safe_text)
                    ok += 1
                except TelegramRetryAfter as e:
                    await asyncio.sleep(e.retry_after + 0.5)
                    try:
                        await bot.send_message(uid, safe_text)
                        ok += 1
                    except TelegramForbiddenError:
                        blocked += 1
                    except Exception:
                        other += 1
                except TelegramForbiddenError as e:
                    if "deactivated" in str(e).lower():
                        deactivated += 1
                    else:
                        blocked += 1
                except TelegramBadRequest as e:
                    if "chat not found" in str(e).lower() or "deactivated" in str(e).lower():
                        deactivated += 1
                    else:
                        other += 1
                except Exception:
                    other += 1
                await asyncio.sleep(0.05)
            bad = blocked + deactivated + other
            try:
                await bot.send_message(
                    admin_row["id"],
                    f"📢 <b>Web Ilova xabari yakunlandi!</b>\n\n"
                    f"<blockquote>"
                    f"✅ <b>Yuborildi:</b> {ok} ta\n"
                    f"❌ <b>Yetmadi (jami):</b> {bad} ta\n"
                    f"   ├ 🚫 Botni bloklagan: {blocked} ta\n"
                    f"   ├ 👤 O'chirilgan/topilmadi: {deactivated} ta\n"
                    f"   └ ⚠️ Boshqa xato: {other} ta"
                    f"</blockquote>"
                )
            except Exception:
                pass

        asyncio.create_task(run())
        return web.json_response({"ok": True, "total": len(users)})

    async def api_admin_channel_add(request: web.Request) -> web.Response:
        await _require_admin(request)
        body = await request.json()
        raw = str(body.get("channel", "")).strip()
        if not raw:
            return web.json_response({"ok": False, "error": "Kanal @username yoki ID kiriting."}, status=400)
        try:
            chat = await bot.get_chat(contests.parse_chat(raw))
        except Exception:
            return web.json_response({"ok": False, "error": "Kanal topilmadi (bot kanalda admin bo'lishi kerak)."}, status=400)
        link = f"https://t.me/{chat.username}" if chat.username else None
        if not link:
            try:
                link = await bot.export_chat_invite_link(chat.id)
            except Exception:
                link = None
        await db.execute(
            "INSERT INTO channels(chat_id,title,username,link) VALUES(?,?,?,?) "
            "ON CONFLICT(chat_id) DO UPDATE SET title=excluded.title, username=excluded.username, link=excluded.link",
            (chat.id, chat.title, chat.username, link),
        )
        h.invalidate_channels()
        return web.json_response({"ok": True, "title": chat.title})

    async def api_admin_channel_del(request: web.Request) -> web.Response:
        await _require_admin(request)
        chid = int(request.match_info["chid"])
        await db.execute("DELETE FROM channels WHERE id=?", (chid,))
        h.invalidate_channels()
        return web.json_response({"ok": True})

    async def api_admin_admin_add(request: web.Request) -> web.Response:
        await _require_admin(request)
        body = await request.json()
        raw = str(body.get("user_id", "")).strip()
        if not raw.isdigit():
            return web.json_response({"ok": False, "error": "Faqat Telegram ID raqam kiriting."}, status=400)
        await db.execute("INSERT INTO admins(user_id) VALUES(?) ON CONFLICT(user_id) DO NOTHING", (int(raw),))
        h.invalidate_admins()
        return web.json_response({"ok": True})

    async def api_admin_admin_del(request: web.Request) -> web.Response:
        await _require_admin(request)
        uid = int(request.match_info["uid"])
        await db.execute("DELETE FROM admins WHERE user_id=?", (uid,))
        h.invalidate_admins()
        return web.json_response({"ok": True})

    async def api_admin_pay_channel(request: web.Request) -> web.Response:
        await _require_admin(request)
        body = await request.json()
        raw = str(body.get("channel", "")).strip()
        val = "@" + raw.replace("https://t.me/", "").lstrip("@") if raw else ""
        await db.set_setting("pay_channel", val)
        return web.json_response({"ok": True, "pay_channel": val})

    async def api_admin_boost(request: web.Request) -> web.Response:
        await _require_admin(request)
        body = await request.json()
        try:
            uid = int(body.get("user_id"))
            val = int(body.get("stars", 0))
            days = int(body.get("days", 0))
        except (TypeError, ValueError):
            return web.json_response({"ok": False, "error": "ID, Stars va Kun raqam bo'lishi kerak."}, status=400)
        if not await db.get_user(uid):
            return web.json_response({"ok": False, "error": "Bunday foydalanuvchi bazada yo'q."}, status=404)
        until = int(time.time() + days * 86400) if days > 0 else 0
        await db.execute("UPDATE users SET boost_value=?, boost_until=? WHERE id=?", (val if days > 0 else 0, until, uid))
        if days > 0:
            try:
                await bot.send_message(uid, f"⚡ <b>Sizga Boost berildi!</b>\n\n{days} kun davomida har bir taklif uchun ⭐ <b>{val} Stars</b>.")
            except Exception:
                pass
        return web.json_response({"ok": True})

    async def api_admin_ban(request: web.Request) -> web.Response:
        admin_row = await _require_admin(request)
        body = await request.json()
        raw = str(body.get("user_id", "")).strip()
        if not raw.isdigit():
            return web.json_response({"ok": False, "error": "ID raqam kiriting."}, status=400)
        uid = int(raw)
        if uid == admin_row["id"]:
            return web.json_response({"ok": False, "error": "O'zingizni bloklay olmaysiz."}, status=400)
        u = await db.get_user(uid)
        if not u:
            return web.json_response({"ok": False, "error": "Bunday foydalanuvchi bazada yo'q."}, status=404)
        nv = 0 if u["banned"] else 1
        await db.execute("UPDATE users SET banned=? WHERE id=?", (nv, u["id"]))
        return web.json_response({"ok": True, "banned": bool(nv)})

    async def api_topup_create(request: web.Request) -> web.Response:
        user_row, _ = await _auth(request)
        body = await request.json()
        try:
            amt = int(body.get("amount", 0))
        except (TypeError, ValueError):
            return web.json_response({"ok": False, "error": "Summa noto'g'ri."}, status=400)
        if not 1000 <= amt <= 50_000_000:
            return web.json_response({"ok": False, "error": "Summa 1 000 dan 50 000 000 so'mgacha bo'lishi kerak."}, status=400)
        note = str(body.get("note", "")).strip()[:300]
        if not note:
            return web.json_response({"ok": False, "error": "To'lov izohi/chek ma'lumotini kiriting (yoki botga chek rasmini yuboring)."}, status=400)
        tid = await db.execute(
            "INSERT INTO topups(user_id,amount,proof_file_id,note,status,created_at) VALUES(?,?,?,?,?,?)",
            (user_row["id"], amt, "", note, "pending", int(time.time())),
        )
        caption = (
            f"📥 <b>Hisob to'ldirish so'rovi #{tid}</b> (Web Ilova)\n\n"
            f"👤 {h.user_link(user_row['id'], user_row['full_name'])}"
            f"{' (@' + user_row['username'] + ')' if user_row['username'] else ''}\n"
            f"🆔 <code>{user_row['id']}</code>\n"
            f"💵 Summa: <b>{gc.fmt_som(amt)} so'm</b>\n"
            f"💬 Izoh: <i>{h.esc(note)}</i>"
        )
        mk = kb.markup([[
            kb.ib("✅ Tasdiqlash", cb=f"tu_ok:{tid}", style=kb.SUCCESS),
            kb.ib("❌ Rad etish", cb=f"tu_no:{tid}", style=kb.DANGER),
        ]])
        for aid in await h.all_admins():
            try:
                await bot.send_message(aid, caption, reply_markup=mk)
            except Exception:
                pass
        return web.json_response({"ok": True, "tid": tid})

    async def api_gift_buy(request: web.Request) -> web.Response:
        user_row, _ = await _auth(request)
        body = await request.json()
        gift_key = str(body.get("gift_key", "")).strip()
        target = str(body.get("target", "")).strip()
        note = str(body.get("note", "")).strip()
        if target and not target.isdigit() and not target.startswith("@"):
            target = "@" + target
        ok, res, oid = await gc.purchase_gift(bot, user_row, gift_key, target, note)
        if not ok:
            return web.json_response({"ok": False, "error": res}, status=400)
        return web.json_response({"ok": True, "status": res, "order_id": oid})

    async def api_battle_time(request: web.Request) -> web.Response:
        user_row, _ = await _auth(request)
        bid = int(request.match_info["bid"])
        b = await db.fetchone("SELECT * FROM battles WHERE id=?", (bid,))
        if not b or (user_row["id"] != b["creator"] and not await h.is_admin(user_row["id"])):
            return web.json_response({"ok": False, "error": "Ruxsat yo'q."}, status=403)
        if b["status"] != "active":
            return web.json_response({"ok": False, "error": "Batl yakunlangan."}, status=400)
        body = await request.json()
        now = int(time.time())
        if "hours" in body and body["hours"] is not None:
            try:
                hrs = float(body["hours"])
            except (TypeError, ValueError):
                return web.json_response({"ok": False, "error": "Soat qiymati noto'g'ri."}, status=400)
            if not 0.02 <= hrs <= 720:
                return web.json_response({"ok": False, "error": "0.02 dan 720 soatgacha kiriting."}, status=400)
            new_end = int(now + hrs * 3600)
        else:
            try:
                delta = int(body.get("delta_sec", 0))
            except (TypeError, ValueError):
                return web.json_response({"ok": False, "error": "Vaqt qiymati noto'g'ri."}, status=400)
            new_end = max(now + 60, int(b["ends_at"]) + delta)
        await db.execute("UPDATE battles SET ends_at=? WHERE id=?", (new_end, bid))
        contests._dirty.add(bid)
        return web.json_response({"ok": True, "ends_at": new_end})

    async def api_admin_topup(request: web.Request) -> web.Response:
        await _require_admin(request)
        tid = int(request.match_info["tid"])
        body = await request.json()
        action = body.get("action")
        if action not in ("approved", "rejected"):
            return web.json_response({"ok": False, "error": "Noto'g'ri amal."}, status=400)
        t = await db.fetchone("SELECT * FROM topups WHERE id=?", (tid,))
        if not t or t["status"] != "pending":
            return web.json_response({"ok": False, "error": "Bu so'rov allaqachon ko'rib chiqilgan."}, status=409)
        if action == "approved":
            await db.execute("UPDATE topups SET status='approved' WHERE id=?", (tid,))
            await db.execute("UPDATE users SET som_balance=som_balance+? WHERE id=?", (t["amount"], t["user_id"]))
            u = await db.get_user(t["user_id"])
            msg = (
                f"✅ <b>Hisob to'ldirish tasdiqlandi! (#{tid})</b>\n\n"
                f"➕ <b>+{gc.fmt_som(t['amount'])} so'm</b>\n"
                f"💵 Joriy hisobingiz: <b>{gc.fmt_som(u['som_balance'] if u else t['amount'])} so'm</b>"
            )
        else:
            await db.execute("UPDATE topups SET status='rejected' WHERE id=?", (tid,))
            msg = f"❌ <b>Hisob to'ldirish so'rovingiz (#{tid}) rad etildi.</b>"
        try:
            await bot.send_message(t["user_id"], msg)
        except Exception:
            pass
        return web.json_response({"ok": True})

    async def api_admin_gift(request: web.Request) -> web.Response:
        await _require_admin(request)
        oid = int(request.match_info["oid"])
        body = await request.json()
        action = body.get("action")
        if action not in ("delivered", "cancelled"):
            return web.json_response({"ok": False, "error": "Noto'g'ri amal."}, status=400)
        g = await db.fetchone("SELECT * FROM gift_orders WHERE id=?", (oid,))
        if not g or g["status"] != "pending":
            return web.json_response({"ok": False, "error": "Buyurtma allaqachon ko'rib chiqilgan."}, status=409)
        u = await db.get_user(g["user_id"])
        if action == "delivered":
            await db.execute("UPDATE gift_orders SET status='delivered' WHERE id=?", (oid,))
            msg = f"✅ <b>Gift buyurtmangiz yuborildi! (#{oid})</b>\n\n🎁 {g['gift_emoji']} ({g['gift_stars']} ⭐) → <code>{h.esc(g['target'])}</code>"
            pay_ch = (await db.get_setting("pay_channel") or "").strip()
            if pay_ch:
                try:
                    await bot.send_message(
                        pay_ch,
                        f"🎁 <b>Gift yetkazildi! (#{oid})</b>\n\n"
                        f"🎁 {g['gift_emoji']} ({g['gift_stars']} ⭐)\n"
                        f"👤 Xaridor: {h.esc(u['full_name'] if u else '')}\n"
                        f"🎯 Qabul qiluvchi: <code>{h.esc(g['target'])}</code>",
                    )
                except Exception:
                    pass
        else:
            await db.execute("UPDATE gift_orders SET status='cancelled' WHERE id=?", (oid,))
            await db.execute("UPDATE users SET som_balance=som_balance+? WHERE id=?", (g["price_som"], g["user_id"]))
            msg = f"❌ <b>Gift buyurtmangiz (#{oid}) bekor qilindi.</b>\n\n💵 {gc.fmt_som(g['price_som'])} so'm hisobingizga qaytarildi."
        try:
            await bot.send_message(g["user_id"], msg)
        except Exception:
            pass
        return web.json_response({"ok": True})

    async def api_admin_pay_card(request: web.Request) -> web.Response:
        await _require_admin(request)
        body = await request.json()
        card = str(body.get("card", "")).strip()
        await db.set_setting("pay_card", card)
        return web.json_response({"ok": True, "pay_card": card})

    async def api_admin_som(request: web.Request) -> web.Response:
        await _require_admin(request)
        body = await request.json()
        try:
            uid = int(body.get("user_id"))
            amt = int(body.get("amount"))
        except (TypeError, ValueError):
            return web.json_response({"ok": False, "error": "ID va summa raqam bo'lishi kerak."}, status=400)
        u = await db.get_user(uid)
        if not u:
            return web.json_response({"ok": False, "error": "Foydalanuvchi bazada yo'q."}, status=404)
        new_bal = max(0, int(u["som_balance"]) + amt)
        await db.execute("UPDATE users SET som_balance=? WHERE id=?", (new_bal, uid))
        try:
            if amt >= 0:
                await bot.send_message(uid, f"💵 <b>Hisobingiz to'ldirildi!</b>\n\n➕ +{gc.fmt_som(amt)} so'm\n💰 Joriy balans: <b>{gc.fmt_som(new_bal)} so'm</b>")
            else:
                await bot.send_message(uid, f"💵 <b>Hisobingiz yangilandi.</b>\n\n💰 Joriy balans: <b>{gc.fmt_som(new_bal)} so'm</b>")
        except Exception:
            pass
        return web.json_response({"ok": True, "som_balance": new_bal})

    async def api_shop_buy(request: web.Request) -> web.Response:
        user_row, _ = await _auth(request)
        body = await request.json()
        item_key = str(body.get("item_key", "")).strip()
        target = str(body.get("target", "")).strip()
        note = str(body.get("note", "")).strip()
        if target and not target.isdigit() and not target.startswith("@"):
            target = "@" + target
        ok, res, oid = await gc.purchase_shop_item(bot, user_row, item_key, target, note)
        if not ok:
            return web.json_response({"ok": False, "error": res}, status=400)
        return web.json_response({"ok": True, "status": res, "order_id": oid})

    async def api_admin_shop(request: web.Request) -> web.Response:
        await _require_admin(request)
        oid = int(request.match_info["oid"])
        body = await request.json()
        action = body.get("action")
        if action not in ("delivered", "cancelled"):
            return web.json_response({"ok": False, "error": "Noto'g'ri amal."}, status=400)
        s = await db.fetchone("SELECT * FROM shop_orders WHERE id=?", (oid,))
        if not s or s["status"] != "pending":
            return web.json_response({"ok": False, "error": "Buyurtma allaqachon ko'rib chiqilgan."}, status=409)
        u = await db.get_user(s["user_id"])
        if action == "delivered":
            await db.execute("UPDATE shop_orders SET status='delivered' WHERE id=?", (oid,))
            msg = (
                f"✅ <b>Buyurtmangiz bajarildi! (#{oid})</b>\n\n"
                f"📦 <b>{h.esc(s['title'])}</b>\n"
                + (f"🎁 Bonus: {h.esc(s['bonus_text'])}\n" if s["bonus_text"] else "")
                + f"🎯 Qabul qiluvchi: <code>{h.esc(s['target'])}</code>"
            )
            pay_ch = (await db.get_setting("pay_channel") or "").strip()
            if pay_ch:
                try:
                    await bot.send_message(
                        pay_ch,
                        f"✅ <b>Buyurtma bajarildi! (#{oid})</b>\n\n"
                        f"📦 <b>{h.esc(s['title'])}</b> ({gc.fmt_som(s['price_som'])} so'm)\n"
                        f"👤 Xaridor: {h.esc(u['full_name'] if u else '')}\n"
                        f"🎯 Qabul qiluvchi: <code>{h.esc(s['target'])}</code>",
                    )
                except Exception:
                    pass
        else:
            await db.execute("UPDATE shop_orders SET status='cancelled' WHERE id=?", (oid,))
            await db.execute("UPDATE users SET som_balance=som_balance+? WHERE id=?", (s["price_som"], s["user_id"]))
            msg = f"❌ <b>Buyurtmangiz (#{oid}) bekor qilindi.</b>\n\n💵 {gc.fmt_som(s['price_som'])} so'm hisobingizga qaytarildi."
        try:
            await bot.send_message(s["user_id"], msg)
        except Exception:
            pass
        return web.json_response({"ok": True})

    async def api_auction_create(request: web.Request) -> web.Response:
        admin_row = await _require_admin(request)
        body = await request.json()
        title = str(body.get("title", "")).strip()
        desc = str(body.get("desc", "")).strip()
        currency = "stars" if body.get("currency") == "stars" else "som"
        raw_ch = str(body.get("channel", "")).strip()
        try:
            start_price = int(body.get("start_price", 0))
            min_step = int(body.get("min_step", 0))
            hours = float(body.get("hours", 24))
        except (TypeError, ValueError):
            return web.json_response({"ok": False, "error": "Qiymatlar son bo'lishi kerak."}, status=400)
        if not title or start_price < 1 or min_step < 1 or not 0.05 <= hours <= 720:
            return web.json_response({"ok": False, "error": "Lot nomi, boshlang'ich narx, qadam va soatni to'g'ri kiriting."}, status=400)
        aid, err = await auction_nft.create_auction(
            bot, admin_row["id"], title, desc, currency, start_price, min_step, hours, raw_ch
        )
        if err:
            return web.json_response({"ok": False, "error": err}, status=400)
        return web.json_response({"ok": True, "auction_id": aid})

    async def api_auction_bid(request: web.Request) -> web.Response:
        user_row, _ = await _auth(request)
        aid = int(request.match_info["aid"])
        body = await request.json()
        try:
            amount = int(body.get("amount", 0))
        except (TypeError, ValueError):
            return web.json_response({"ok": False, "error": "Summa noto'g'ri."}, status=400)
        ok, msg = await auction_nft.place_bid(bot, aid, user_row, amount)
        if not ok:
            return web.json_response({"ok": False, "error": msg}, status=400)
        return web.json_response({"ok": True, "message": msg})

    async def api_auction_finish(request: web.Request) -> web.Response:
        user_row, _ = await _auth(request)
        aid = int(request.match_info["aid"])
        a = await db.fetchone("SELECT * FROM auctions WHERE id=?", (aid,))
        if not a or (a["creator"] != user_row["id"] and not await h.is_admin(user_row["id"])):
            return web.json_response({"ok": False, "error": "Ruxsat yo'q."}, status=403)
        if a["status"] != "active":
            return web.json_response({"ok": False, "error": "Auksion yakunlangan."}, status=400)
        await auction_nft.finish_auction(bot, a)
        return web.json_response({"ok": True})

    async def api_nft_battle_create(request: web.Request) -> web.Response:
        user_row, _ = await _auth(request)
        body = await request.json()
        title = str(body.get("title", "")).strip()
        prize = str(body.get("prize", "")).strip()
        raw_ch = str(body.get("channel", "")).strip()
        try:
            max_part = int(body.get("max_part", 30))
            hours = float(body.get("hours", 24))
        except (TypeError, ValueError):
            return web.json_response({"ok": False, "error": "Son qiymatlari noto'g'ri."}, status=400)
        if not title or not 2 <= max_part <= 50 or not 0.1 <= hours <= 720:
            return web.json_response({"ok": False, "error": "Sarlavha, ishtirokchi (2-50) va soatni to'g'ri kiriting."}, status=400)
        nbid, err = await auction_nft.create_nft_battle(bot, user_row["id"], title, prize, max_part, hours, raw_ch)
        if err:
            return web.json_response({"ok": False, "error": err}, status=400)
        return web.json_response({"ok": True, "nft_battle_id": nbid})

    async def api_nft_battle_join(request: web.Request) -> web.Response:
        user_row, _ = await _auth(request)
        nbid = int(request.match_info["nbid"])
        body = await request.json()
        ok, msg, ch_info = await auction_nft.join_nft_battle(
            bot, nbid, user_row, str(body.get("nft_name", "")), str(body.get("nft_link", "")), str(body.get("emoji", "💎"))
        )
        if not ok:
            return web.json_response({"ok": False, "error": msg, "channel": ch_info}, status=403 if ch_info else 400)
        return web.json_response({"ok": True, "message": msg})

    async def api_nft_battle_vote(request: web.Request) -> web.Response:
        user_row, _ = await _auth(request)
        nbid = int(request.match_info["nbid"])
        body = await request.json()
        idx = int(body.get("idx", 0))
        ok, msg, ch_info, votes = await auction_nft.vote_nft_battle(bot, nbid, user_row["id"], idx)
        if not ok:
            return web.json_response({"ok": False, "error": msg, "channel": ch_info}, status=403 if ch_info else 400)
        return web.json_response({"ok": True, "votes": votes})

    async def api_nft_battle_time(request: web.Request) -> web.Response:
        user_row, _ = await _auth(request)
        nbid = int(request.match_info["nbid"])
        nb = await db.fetchone("SELECT * FROM nft_battles WHERE id=?", (nbid,))
        if not nb or (nb["creator"] != user_row["id"] and not await h.is_admin(user_row["id"])):
            return web.json_response({"ok": False, "error": "Ruxsat yo'q."}, status=403)
        if nb["status"] != "active":
            return web.json_response({"ok": False, "error": "NFT Batl yakunlangan."}, status=400)
        body = await request.json()
        now = int(time.time())
        new_end = max(now + 60, int(nb["ends_at"]) + int(body.get("delta_sec", 0)))
        await db.execute("UPDATE nft_battles SET ends_at=? WHERE id=?", (new_end, nbid))
        auction_nft._nft_dirty.add(nbid)
        return web.json_response({"ok": True, "ends_at": new_end})

    async def api_nft_battle_finish(request: web.Request) -> web.Response:
        user_row, _ = await _auth(request)
        nbid = int(request.match_info["nbid"])
        nb = await db.fetchone("SELECT * FROM nft_battles WHERE id=?", (nbid,))
        if not nb or (nb["creator"] != user_row["id"] and not await h.is_admin(user_row["id"])):
            return web.json_response({"ok": False, "error": "Ruxsat yo'q."}, status=403)
        if nb["status"] != "active":
            return web.json_response({"ok": False, "error": "NFT Batl yakunlangan."}, status=400)
        await auction_nft.finish_nft_battle(bot, nb)
        return web.json_response({"ok": True})

    app.router.add_get("/webapp", index)
    app.router.add_get("/webapp/", index)
    app.router.add_get("/webapp/static/{name}", static_file)
    app.router.add_get("/api/emoji-map", emoji_map)
    app.router.add_get("/api/emoji/{eid}", emoji_asset)
    app.router.add_get("/api/bootstrap", api_bootstrap)
    app.router.add_post("/api/check-sub", api_check_sub)
    app.router.add_post("/api/withdraw", api_withdraw)
    app.router.add_post("/api/topup", api_topup_create)
    app.router.add_post("/api/gifts/buy", api_gift_buy)
    app.router.add_post("/api/shop/buy", api_shop_buy)
    app.router.add_post("/api/auctions", api_auction_create)
    app.router.add_post("/api/auctions/{aid}/bid", api_auction_bid)
    app.router.add_post("/api/auctions/{aid}/finish", api_auction_finish)
    app.router.add_post("/api/nft-battles", api_nft_battle_create)
    app.router.add_post("/api/nft-battles/{nbid}/join", api_nft_battle_join)
    app.router.add_post("/api/nft-battles/{nbid}/vote", api_nft_battle_vote)
    app.router.add_post("/api/nft-battles/{nbid}/time", api_nft_battle_time)
    app.router.add_post("/api/nft-battles/{nbid}/finish", api_nft_battle_finish)
    app.router.add_post("/api/battles", api_battle_create)
    app.router.add_post("/api/battles/{bid}/vote", api_battle_vote)
    app.router.add_post("/api/battles/{bid}/join", api_battle_join)
    app.router.add_post("/api/battles/{bid}/time", api_battle_time)
    app.router.add_post("/api/battles/{bid}/finish", api_battle_finish)
    app.router.add_post("/api/contests", api_contest_create)
    app.router.add_post("/api/contests/{cid}/join", api_contest_join)
    app.router.add_post("/api/contests/{cid}/finish", api_contest_finish)
    app.router.add_post("/api/admin/withdraw/{wid}", api_admin_withdraw)
    app.router.add_post("/api/admin/topup/{tid}", api_admin_topup)
    app.router.add_post("/api/admin/gift/{oid}", api_admin_gift)
    app.router.add_post("/api/admin/shop/{oid}", api_admin_shop)
    app.router.add_post("/api/admin/pay-card", api_admin_pay_card)
    app.router.add_post("/api/admin/som", api_admin_som)
    app.router.add_post("/api/admin/settings", api_admin_settings)
    app.router.add_post("/api/admin/broadcast", api_admin_broadcast)
    app.router.add_post("/api/admin/channels", api_admin_channel_add)
    app.router.add_post("/api/admin/channels/{chid}/delete", api_admin_channel_del)
    app.router.add_post("/api/admin/admins", api_admin_admin_add)
    app.router.add_post("/api/admin/admins/{uid}/delete", api_admin_admin_del)
    app.router.add_post("/api/admin/pay-channel", api_admin_pay_channel)
    app.router.add_post("/api/admin/boost", api_admin_boost)
    app.router.add_post("/api/admin/ban", api_admin_ban)
