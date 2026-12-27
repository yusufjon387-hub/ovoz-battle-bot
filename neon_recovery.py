import asyncio
import logging
import time

import asyncpg

import config
import db

RETRY_INTERVAL = 10800  # 3 soat — Neon kvota ochilishini yengil kutadi

# Barcha jadvallar tartibi va konflikt qoidalari (hech narsa o'chirilmaydi!)
SIMPLE_TABLES = [
    ("settings", ["key", "value"], "key"),
    ("channels", ["id", "chat_id", "title", "username", "link"], "chat_id"),
    ("admins", ["user_id"], "user_id"),
    ("bot_channels", ["chat_id", "title", "username"], "chat_id"),
    ("referral_log", ["id", "referrer", "referred", "reward", "ts"], "id"),
    ("withdrawals", ["id", "user_id", "amount", "status", "created_at"], "id"),
    ("topups", ["id", "user_id", "amount", "proof_file_id", "note", "status", "created_at"], "id"),
    (
        "gift_orders",
        ["id", "user_id", "target", "gift_key", "gift_emoji", "gift_stars", "price_som", "note", "status", "created_at"],
        "id",
    ),
    (
        "shop_orders",
        ["id", "user_id", "category", "item_key", "title", "target", "price_som", "bonus_text", "note", "status", "created_at"],
        "id",
    ),
    (
        "battles",
        ["id", "chat_id", "message_id", "name1", "name2", "v1", "v2", "ends_at", "status", "creator", "created_at", "title", "max_part", "body"],
        "id",
    ),
    ("battle_options", ["battle_id", "idx", "name", "votes", "owner_id"], "battle_id,idx"),
    ("votes", ["battle_id", "user_id", "choice"], "battle_id,user_id"),
    (
        "contests",
        ["id", "chat_id", "message_id", "title", "prize", "winners", "ends_at", "status", "creator", "participants", "max_part", "req"],
        "id",
    ),
    ("participants", ["contest_id", "user_id"], "contest_id,user_id"),
    (
        "auctions",
        ["id", "chat_id", "message_id", "title", "item_desc", "currency", "start_price", "min_step", "current_price", "highest_bidder", "bids_count", "ends_at", "status", "creator", "created_at"],
        "id",
    ),
    ("auction_bids", ["id", "auction_id", "user_id", "amount", "created_at"], "id"),
    (
        "nft_battles",
        ["id", "chat_id", "message_id", "title", "prize", "max_part", "ends_at", "status", "creator", "created_at"],
        "id",
    ),
    ("nft_entries", ["battle_id", "idx", "owner_id", "nft_name", "nft_link", "emoji", "votes"], "battle_id,idx"),
    ("nft_votes", ["battle_id", "user_id", "choice"], "battle_id,user_id"),
]

_SERIAL_TABLES = [
    "channels",
    "withdrawals",
    "topups",
    "gift_orders",
    "shop_orders",
    "auctions",
    "auction_bids",
    "nft_battles",
    "referral_log",
    "battles",
    "contests",
]

_USER_COLS = [
    "id",
    "username",
    "full_name",
    "referred_by",
    "credited",
    "left_channel",
    "left_at",
    "stars",
    "earned",
    "referrals",
    "som_balance",
    "boost_value",
    "boost_until",
    "banned",
    "created_at",
]

_USER_DEFAULTS = {
    "username": None,
    "full_name": "",
    "referred_by": None,
    "credited": 0,
    "left_channel": "",
    "left_at": 0,
    "stars": 0,
    "earned": 0,
    "referrals": 0,
    "som_balance": 0,
    "boost_value": 0,
    "boost_until": 0,
    "banned": 0,
    "created_at": 0,
}

_sync_lock = asyncio.Lock()


async def _neon_tables_and_cols(conn) -> dict[str, set[str]]:
    rows = await conn.fetch(
        "SELECT table_name, column_name FROM information_schema.columns WHERE table_schema='public'"
    )
    meta: dict[str, set[str]] = {}
    for r in rows:
        meta.setdefault(r["table_name"], set()).add(r["column_name"])
    return meta


async def _reset_sequences():
    if db.backend() != "postgres":
        return
    for tbl in _SERIAL_TABLES:
        try:
            await db.execute(
                f"SELECT setval(pg_get_serial_sequence('{tbl}', 'id'), "
                f"COALESCE((SELECT MAX(id) FROM {tbl}), 1), true)"
            )
        except Exception as e:
            logging.warning("Sequence yangilashda ogohlantirish (%s): %s", tbl, e)


async def _notify_admins(bot, text: str):
    if not bot:
        return
    for aid in config.ADMIN_IDS:
        try:
            await bot.send_message(aid, text)
        except Exception as e:
            logging.warning("Admin %s ga xabar yuborilmadi: %s", aid, e)


async def _copy_users(neon_conn, neon_cols: set[str]) -> tuple[int, int]:
    select_cols = [c for c in _USER_COLS if c in neon_cols]
    if "id" not in select_cols:
        return 0, 0
    rows = await neon_conn.fetch(f"SELECT {', '.join(select_cols)} FROM users")
    if not rows:
        return 0, 0
    placeholders = ",".join("?" for _ in _USER_COLS)
    col_list = ",".join(_USER_COLS)
    is_pg = db.backend() == "postgres"
    if is_pg:
        sql = (
            f"INSERT INTO users({col_list}) VALUES({placeholders}) "
            f"ON CONFLICT(id) DO UPDATE SET "
            f"username=COALESCE(NULLIF(users.username,''), EXCLUDED.username), "
            f"full_name=COALESCE(NULLIF(users.full_name,''), EXCLUDED.full_name), "
            f"referred_by=COALESCE(users.referred_by, EXCLUDED.referred_by), "
            f"credited=CASE WHEN users.credited=-1 OR EXCLUDED.credited=-1 THEN -1 "
            f"ELSE GREATEST(users.credited, EXCLUDED.credited) END, "
            f"left_channel=COALESCE(NULLIF(users.left_channel,''), EXCLUDED.left_channel), "
            f"left_at=GREATEST(COALESCE(users.left_at,0), COALESCE(EXCLUDED.left_at,0)), "
            f"stars=GREATEST(COALESCE(users.stars,0), COALESCE(EXCLUDED.stars,0)), "
            f"earned=GREATEST(COALESCE(users.earned,0), COALESCE(EXCLUDED.earned,0)), "
            f"referrals=GREATEST(COALESCE(users.referrals,0), COALESCE(EXCLUDED.referrals,0)), "
            f"som_balance=GREATEST(COALESCE(users.som_balance,0), COALESCE(EXCLUDED.som_balance,0)), "
            f"boost_value=GREATEST(COALESCE(users.boost_value,0), COALESCE(EXCLUDED.boost_value,0)), "
            f"boost_until=GREATEST(COALESCE(users.boost_until,0), COALESCE(EXCLUDED.boost_until,0)), "
            f"banned=GREATEST(COALESCE(users.banned,0), COALESCE(EXCLUDED.banned,0)), "
            f"created_at=LEAST(COALESCE(NULLIF(users.created_at,0), EXCLUDED.created_at), "
            f"COALESCE(NULLIF(EXCLUDED.created_at,0), users.created_at))"
        )
    else:
        sql = (
            f"INSERT INTO users({col_list}) VALUES({placeholders}) "
            f"ON CONFLICT(id) DO UPDATE SET "
            f"stars=MAX(COALESCE(users.stars,0), COALESCE(excluded.stars,0)), "
            f"earned=MAX(COALESCE(users.earned,0), COALESCE(excluded.earned,0)), "
            f"referrals=MAX(COALESCE(users.referrals,0), COALESCE(excluded.referrals,0)), "
            f"som_balance=MAX(COALESCE(users.som_balance,0), COALESCE(excluded.som_balance,0)), "
            f"referred_by=COALESCE(users.referred_by, excluded.referred_by), "
            f"left_channel=COALESCE(NULLIF(users.left_channel,''), excluded.left_channel), "
            f"left_at=MAX(COALESCE(users.left_at,0), COALESCE(excluded.left_at,0)), "
            f"banned=MAX(COALESCE(users.banned,0), COALESCE(excluded.banned,0))"
        )

    copied = 0
    for r in rows:
        vals = [r[c] if c in neon_cols else _USER_DEFAULTS.get(c) for c in _USER_COLS]
        await db.execute(sql, tuple(vals))
        copied += 1
    return len(rows), copied


async def _copy_simple_table(neon_conn, table: str, cols: list[str], conflict: str, neon_cols: set[str]) -> tuple[int, int]:
    use_cols = [c for c in cols if c in neon_cols]
    if not use_cols:
        return 0, 0
    # channels jadvalida id bilan emas, chat_id bilan birlashtirish xavfsizroq
    if table == "channels" and "id" in use_cols:
        use_cols = [c for c in use_cols if c != "id"]
    rows = await neon_conn.fetch(f"SELECT {', '.join(use_cols)} FROM {table}")
    if not rows:
        return 0, 0
    placeholders = ",".join("?" for _ in use_cols)
    sql = f"INSERT INTO {table}({','.join(use_cols)}) VALUES({placeholders}) ON CONFLICT({conflict}) DO NOTHING"
    inserted = 0
    for r in rows:
        if table == "settings" and r["key"] in ("neon_migrated", "neon_migrated_at", "neon_migrated_summary"):
            continue
        vals = tuple(r[c] for c in use_cols)
        rc = await db.exec_rc(sql, vals)
        inserted += max(0, rc)
    return len(rows), inserted


async def migrate_from_neon(bot=None, force: bool = False) -> dict:
    """Eski Neon bazasidan Suga PostgreSQL ga xavfsiz, hech narsani o'chirmasdan tiklash."""
    neon_url = config.NEON_BACKUP_URL
    if not neon_url or not neon_url.startswith(("postgres://", "postgresql://")):
        return {"ok": False, "status": "no_url", "message": "NEON_BACKUP_URL sozlanmagan."}

    if _sync_lock.locked():
        return {"ok": False, "status": "busy", "message": "Tiklash jarayoni allaqachon ketmoqda."}

    async with _sync_lock:
        if not force:
            already = await db.get_setting("neon_migrated")
            if already == "1":
                summary = await db.get_setting("neon_migrated_summary")
                return {
                    "ok": True,
                    "status": "already_migrated",
                    "message": f"Eski baza allaqachon tiklangan. {summary or ''}".strip(),
                }

        dsn = db._clean_pg_dsn(neon_url)
        conn = None
        try:
            conn = await asyncpg.connect(dsn=dsn, timeout=15.0, command_timeout=30.0)
        except Exception as e:
            err_name = type(e).__name__
            err_msg = str(e).strip()[:200]
            logging.info("Neon bazaga hali ulanib bo'lmadi (%s): %s", err_name, err_msg)
            return {
                "ok": False,
                "status": "quota_or_connect_error",
                "error_type": err_name,
                "message": err_msg,
            }

        counts: dict[str, str] = {}
        try:
            meta = await _neon_tables_and_cols(conn)
            if "users" in meta:
                total, copied = await _copy_users(conn, meta["users"])
                counts["users"] = f"{copied}/{total}"

            for table, cols, conflict in SIMPLE_TABLES:
                if table not in meta:
                    continue
                total, inserted = await _copy_simple_table(conn, table, cols, conflict, meta[table])
                if total:
                    counts[table] = f"+{inserted}/{total}"

            await _reset_sequences()
        except Exception as e:
            logging.exception("Neon tiklash jarayonida xatolik")
            return {"ok": False, "status": "copy_error", "message": str(e)[:200]}
        finally:
            if conn is not None:
                await conn.close()

        summary = ", ".join(f"{k}={v}" for k, v in counts.items()) or "bo'sh"
        await db.set_setting("neon_migrated", "1")
        await db.set_setting("neon_migrated_at", str(int(time.time())))
        await db.set_setting("neon_migrated_summary", summary)

        msg = (
            "✅ <b>Eski Neon bazasi muvaffaqiyatli tiklandi!</b>\n\n"
            f"📦 Ko'chirilgan jadvallar:\n<code>{summary}</code>\n\n"
            "🛡 Hech qanday ma'lumot o'chirilmadi — yangi va eski ma'lumotlar xavfsiz birlashtirildi."
        )
        logging.info("Neon -> Suga tiklash yakunlandi: %s", summary)
        await _notify_admins(bot, msg)
        return {"ok": True, "status": "migrated", "summary": summary, "counts": counts}


async def auto_recover_loop(bot):
    """Agar NEON_BACKUP_URL bor va hali tiklanmagan bo'lsa, Neon ochilishi bilan avtomatik tiklaydi."""
    if not config.NEON_BACKUP_URL:
        return
    await asyncio.sleep(15)
    while True:
        try:
            already = await db.get_setting("neon_migrated")
            if already == "1":
                logging.info("Neon baza allaqachon tiklangan — auto_recover_loop to'xtatildi.")
                return
            res = await migrate_from_neon(bot=bot, force=False)
            if res.get("ok") and res.get("status") in ("migrated", "already_migrated"):
                return
        except asyncio.CancelledError:
            raise
        except Exception as e:
            logging.warning("auto_recover_loop xatosi: %s", e)
        await asyncio.sleep(RETRY_INTERVAL)
