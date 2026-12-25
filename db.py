import asyncio
import logging
import os
import re
import time
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse

import aiosqlite
import asyncpg

import config

SQLITE_SCHEMA = """
CREATE TABLE IF NOT EXISTS users(
 id INTEGER PRIMARY KEY, username TEXT, full_name TEXT,
 referred_by INTEGER, credited INTEGER DEFAULT 0,
 left_channel TEXT DEFAULT '', left_at INTEGER DEFAULT 0,
 stars INTEGER DEFAULT 0, earned INTEGER DEFAULT 0, referrals INTEGER DEFAULT 0,
 som_balance INTEGER DEFAULT 0,
 boost_value INTEGER DEFAULT 0, boost_until INTEGER DEFAULT 0,
 banned INTEGER DEFAULT 0, created_at INTEGER);
CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE IF NOT EXISTS channels(id INTEGER PRIMARY KEY AUTOINCREMENT, chat_id INTEGER UNIQUE, title TEXT, username TEXT, link TEXT);
CREATE TABLE IF NOT EXISTS admins(user_id INTEGER PRIMARY KEY);
CREATE TABLE IF NOT EXISTS withdrawals(id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER, amount INTEGER, status TEXT DEFAULT 'pending', created_at INTEGER);
CREATE TABLE IF NOT EXISTS topups(id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER, amount INTEGER, proof_file_id TEXT, note TEXT, status TEXT DEFAULT 'pending', created_at INTEGER);
CREATE TABLE IF NOT EXISTS gift_orders(id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER, target TEXT, gift_key TEXT, gift_emoji TEXT, gift_stars INTEGER, price_som INTEGER, note TEXT, status TEXT DEFAULT 'pending', created_at INTEGER);
CREATE TABLE IF NOT EXISTS shop_orders(id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER, category TEXT, item_key TEXT, title TEXT, target TEXT, price_som INTEGER, bonus_text TEXT DEFAULT '', note TEXT DEFAULT '', status TEXT DEFAULT 'pending', created_at INTEGER);
CREATE TABLE IF NOT EXISTS auctions(id INTEGER PRIMARY KEY AUTOINCREMENT, chat_id INTEGER DEFAULT 0, message_id INTEGER DEFAULT 0, title TEXT, item_desc TEXT DEFAULT '', currency TEXT DEFAULT 'som', start_price INTEGER DEFAULT 1000, min_step INTEGER DEFAULT 500, current_price INTEGER DEFAULT 0, highest_bidder INTEGER DEFAULT 0, bids_count INTEGER DEFAULT 0, ends_at INTEGER, status TEXT DEFAULT 'active', creator INTEGER DEFAULT 0, created_at INTEGER);
CREATE TABLE IF NOT EXISTS auction_bids(id INTEGER PRIMARY KEY AUTOINCREMENT, auction_id INTEGER, user_id INTEGER, amount INTEGER, created_at INTEGER);
CREATE TABLE IF NOT EXISTS nft_battles(id INTEGER PRIMARY KEY AUTOINCREMENT, chat_id INTEGER DEFAULT 0, message_id INTEGER DEFAULT 0, title TEXT, prize TEXT DEFAULT '', max_part INTEGER DEFAULT 30, ends_at INTEGER, status TEXT DEFAULT 'active', creator INTEGER DEFAULT 0, created_at INTEGER);
CREATE TABLE IF NOT EXISTS nft_entries(battle_id INTEGER, idx INTEGER, owner_id INTEGER DEFAULT 0, nft_name TEXT, nft_link TEXT DEFAULT '', emoji TEXT DEFAULT '💎', votes INTEGER DEFAULT 0, PRIMARY KEY(battle_id,idx));
CREATE TABLE IF NOT EXISTS nft_votes(battle_id INTEGER, user_id INTEGER, choice INTEGER, PRIMARY KEY(battle_id,user_id));
CREATE TABLE IF NOT EXISTS referral_log(id INTEGER PRIMARY KEY AUTOINCREMENT, referrer INTEGER, referred INTEGER, reward INTEGER, ts INTEGER);
CREATE TABLE IF NOT EXISTS bot_channels(chat_id INTEGER PRIMARY KEY, title TEXT, username TEXT);
CREATE TABLE IF NOT EXISTS battles(id INTEGER PRIMARY KEY AUTOINCREMENT, chat_id INTEGER, message_id INTEGER, name1 TEXT, name2 TEXT, v1 INTEGER DEFAULT 0, v2 INTEGER DEFAULT 0, ends_at INTEGER, status TEXT DEFAULT 'active', creator INTEGER DEFAULT 0, created_at INTEGER, title TEXT, max_part INTEGER DEFAULT 50, body TEXT);
CREATE TABLE IF NOT EXISTS votes(battle_id INTEGER, user_id INTEGER, choice INTEGER, PRIMARY KEY(battle_id,user_id));
CREATE TABLE IF NOT EXISTS contests(id INTEGER PRIMARY KEY AUTOINCREMENT, chat_id INTEGER, message_id INTEGER, title TEXT, prize TEXT, winners INTEGER, ends_at INTEGER, status TEXT DEFAULT 'active', creator INTEGER, participants INTEGER DEFAULT 0, max_part INTEGER DEFAULT 0, req TEXT DEFAULT '[]');
CREATE TABLE IF NOT EXISTS battle_options(battle_id INTEGER, idx INTEGER, name TEXT, votes INTEGER DEFAULT 0, owner_id INTEGER DEFAULT 0, PRIMARY KEY(battle_id,idx));
CREATE TABLE IF NOT EXISTS participants(contest_id INTEGER, user_id INTEGER, PRIMARY KEY(contest_id,user_id));
CREATE INDEX IF NOT EXISTS idx_ref_ts ON referral_log(ts, referrer);
CREATE INDEX IF NOT EXISTS idx_ref_referred ON referral_log(referred, id DESC);
CREATE INDEX IF NOT EXISTS idx_users_credited ON users(credited, referred_by);
CREATE INDEX IF NOT EXISTS idx_wd_status ON withdrawals(status);
CREATE INDEX IF NOT EXISTS idx_battles_active ON battles(status, ends_at);
CREATE INDEX IF NOT EXISTS idx_bopts_owner ON battle_options(battle_id, owner_id);
CREATE INDEX IF NOT EXISTS idx_auctions_active ON auctions(status, ends_at);
CREATE INDEX IF NOT EXISTS idx_abids_auc ON auction_bids(auction_id, id DESC);
CREATE INDEX IF NOT EXISTS idx_nftb_active ON nft_battles(status, ends_at);
"""

PG_SCHEMA = """
CREATE TABLE IF NOT EXISTS users(
 id BIGINT PRIMARY KEY, username TEXT, full_name TEXT,
 referred_by BIGINT, credited INTEGER DEFAULT 0,
 left_channel TEXT DEFAULT '', left_at BIGINT DEFAULT 0,
 stars INTEGER DEFAULT 0, earned INTEGER DEFAULT 0, referrals INTEGER DEFAULT 0,
 som_balance INTEGER DEFAULT 0,
 boost_value INTEGER DEFAULT 0, boost_until BIGINT DEFAULT 0,
 banned INTEGER DEFAULT 0, created_at BIGINT);
CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE IF NOT EXISTS channels(id SERIAL PRIMARY KEY, chat_id BIGINT UNIQUE, title TEXT, username TEXT, link TEXT);
CREATE TABLE IF NOT EXISTS admins(user_id BIGINT PRIMARY KEY);
CREATE TABLE IF NOT EXISTS withdrawals(id SERIAL PRIMARY KEY, user_id BIGINT, amount INTEGER, status TEXT DEFAULT 'pending', created_at BIGINT);
CREATE TABLE IF NOT EXISTS topups(id SERIAL PRIMARY KEY, user_id BIGINT, amount INTEGER, proof_file_id TEXT, note TEXT, status TEXT DEFAULT 'pending', created_at BIGINT);
CREATE TABLE IF NOT EXISTS gift_orders(id SERIAL PRIMARY KEY, user_id BIGINT, target TEXT, gift_key TEXT, gift_emoji TEXT, gift_stars INTEGER, price_som INTEGER, note TEXT, status TEXT DEFAULT 'pending', created_at BIGINT);
CREATE TABLE IF NOT EXISTS shop_orders(id SERIAL PRIMARY KEY, user_id BIGINT, category TEXT, item_key TEXT, title TEXT, target TEXT, price_som INTEGER, bonus_text TEXT DEFAULT '', note TEXT DEFAULT '', status TEXT DEFAULT 'pending', created_at BIGINT);
CREATE TABLE IF NOT EXISTS auctions(id SERIAL PRIMARY KEY, chat_id BIGINT DEFAULT 0, message_id BIGINT DEFAULT 0, title TEXT, item_desc TEXT DEFAULT '', currency TEXT DEFAULT 'som', start_price INTEGER DEFAULT 1000, min_step INTEGER DEFAULT 500, current_price INTEGER DEFAULT 0, highest_bidder BIGINT DEFAULT 0, bids_count INTEGER DEFAULT 0, ends_at BIGINT, status TEXT DEFAULT 'active', creator BIGINT DEFAULT 0, created_at BIGINT);
CREATE TABLE IF NOT EXISTS auction_bids(id SERIAL PRIMARY KEY, auction_id INTEGER, user_id BIGINT, amount INTEGER, created_at BIGINT);
CREATE TABLE IF NOT EXISTS nft_battles(id SERIAL PRIMARY KEY, chat_id BIGINT DEFAULT 0, message_id BIGINT DEFAULT 0, title TEXT, prize TEXT DEFAULT '', max_part INTEGER DEFAULT 30, ends_at BIGINT, status TEXT DEFAULT 'active', creator BIGINT DEFAULT 0, created_at BIGINT);
CREATE TABLE IF NOT EXISTS nft_entries(battle_id INTEGER, idx INTEGER, owner_id BIGINT DEFAULT 0, nft_name TEXT, nft_link TEXT DEFAULT '', emoji TEXT DEFAULT '💎', votes INTEGER DEFAULT 0, PRIMARY KEY(battle_id,idx));
CREATE TABLE IF NOT EXISTS nft_votes(battle_id INTEGER, user_id BIGINT, choice INTEGER, PRIMARY KEY(battle_id,user_id));
CREATE TABLE IF NOT EXISTS referral_log(id SERIAL PRIMARY KEY, referrer BIGINT, referred BIGINT, reward INTEGER, ts BIGINT);
CREATE TABLE IF NOT EXISTS bot_channels(chat_id BIGINT PRIMARY KEY, title TEXT, username TEXT);
CREATE TABLE IF NOT EXISTS battles(id SERIAL PRIMARY KEY, chat_id BIGINT, message_id BIGINT, name1 TEXT, name2 TEXT, v1 INTEGER DEFAULT 0, v2 INTEGER DEFAULT 0, ends_at BIGINT, status TEXT DEFAULT 'active', creator BIGINT DEFAULT 0, created_at BIGINT, title TEXT, max_part INTEGER DEFAULT 50, body TEXT);
CREATE TABLE IF NOT EXISTS votes(battle_id INTEGER, user_id BIGINT, choice INTEGER, PRIMARY KEY(battle_id,user_id));
CREATE TABLE IF NOT EXISTS contests(id SERIAL PRIMARY KEY, chat_id BIGINT, message_id BIGINT, title TEXT, prize TEXT, winners INTEGER, ends_at BIGINT, status TEXT DEFAULT 'active', creator BIGINT, participants INTEGER DEFAULT 0, max_part INTEGER DEFAULT 0, req TEXT DEFAULT '[]');
CREATE TABLE IF NOT EXISTS battle_options(battle_id INTEGER, idx INTEGER, name TEXT, votes INTEGER DEFAULT 0, owner_id BIGINT DEFAULT 0, PRIMARY KEY(battle_id,idx));
CREATE TABLE IF NOT EXISTS participants(contest_id INTEGER, user_id BIGINT, PRIMARY KEY(contest_id,user_id));
CREATE INDEX IF NOT EXISTS idx_ref_ts ON referral_log(ts, referrer);
CREATE INDEX IF NOT EXISTS idx_ref_referred ON referral_log(referred, id DESC);
CREATE INDEX IF NOT EXISTS idx_users_credited ON users(credited, referred_by);
CREATE INDEX IF NOT EXISTS idx_wd_status ON withdrawals(status);
CREATE INDEX IF NOT EXISTS idx_battles_active ON battles(status, ends_at);
CREATE INDEX IF NOT EXISTS idx_bopts_owner ON battle_options(battle_id, owner_id);
CREATE INDEX IF NOT EXISTS idx_auctions_active ON auctions(status, ends_at);
CREATE INDEX IF NOT EXISTS idx_abids_auc ON auction_bids(auction_id, id DESC);
CREATE INDEX IF NOT EXISTS idx_nftb_active ON nft_battles(status, ends_at);
"""

DEFAULTS = {
    "ref_reward": "1",
    "min_withdraw": "15",
    "battle_hours": "24",
    "pay_channel": "",
    "pay_card": "",
}

_SERIAL_TABLES = {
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
}
_ALLOWED_PG_QUERY = {
    "sslmode",
    "sslcert",
    "sslkey",
    "sslrootcert",
    "sslcrl",
    "sslpassword",
    "target_session_attrs",
    "application_name",
}

_db = None
_pool = None
_sqlite_lock = asyncio.Lock()
_is_pg = False


def backend() -> str:
    return "postgres" if _is_pg else "sqlite"


def _clean_pg_dsn(dsn: str) -> str:
    if dsn.startswith("postgres://"):
        dsn = "postgresql://" + dsn[len("postgres://"):]
    p = urlparse(dsn)
    if p.query:
        kept = [(k, v) for k, v in parse_qsl(p.query, keep_blank_values=True) if k in _ALLOWED_PG_QUERY]
        p = p._replace(query=urlencode(kept))
    return urlunparse(p)


def _pg_sql(q: str) -> str:
    """Convert SQLite '?' placeholders outside single-quoted literals to '$1, $2, ...'."""
    out = []
    idx = 1
    in_str = False
    i = 0
    n = len(q)
    while i < n:
        ch = q[i]
        if ch == "'":
            out.append(ch)
            if in_str and i + 1 < n and q[i + 1] == "'":
                out.append("'")
                i += 2
                continue
            in_str = not in_str
        elif ch == "?" and not in_str:
            out.append(f"${idx}")
            idx += 1
        else:
            out.append(ch)
        i += 1
    return "".join(out)


def _insert_table(q: str):
    m = re.match(r"^\s*INSERT\s+INTO\s+([a-zA-Z_][a-zA-Z0-9_]*)\b", q, re.IGNORECASE)
    return m.group(1).lower() if m else None


async def _pg_run(fn):
    last_err = None
    for attempt in range(2):
        try:
            async with _pool.acquire() as conn:
                return await fn(conn)
        except (
            asyncpg.ConnectionDoesNotExistError,
            asyncpg.InterfaceError,
            ConnectionResetError,
            OSError,
        ) as e:
            last_err = e
            if attempt == 0:
                logging.warning("Postgres ulanishi qayta tiklanmoqda: %s", e)
                await asyncio.sleep(0.2)
                continue
            raise
    raise last_err


async def init():
    global _db, _pool, _is_pg
    if config.DATABASE_URL.startswith(("postgres://", "postgresql://")):
        _is_pg = True
        dsn = _clean_pg_dsn(config.DATABASE_URL)
        _pool = await asyncpg.create_pool(
            dsn=dsn,
            min_size=1,
            max_size=10,
            max_inactive_connection_lifetime=240.0,
            command_timeout=30.0,
            timeout=30.0,
        )
        async with _pool.acquire() as conn:
            await conn.execute(PG_SCHEMA)
            await conn.execute("ALTER TABLE users ADD COLUMN IF NOT EXISTS som_balance INTEGER DEFAULT 0")
            await conn.execute("ALTER TABLE users ADD COLUMN IF NOT EXISTS left_channel TEXT DEFAULT ''")
            await conn.execute("ALTER TABLE users ADD COLUMN IF NOT EXISTS left_at BIGINT DEFAULT 0")
            await conn.execute("CREATE INDEX IF NOT EXISTS idx_topups_status ON topups(status)")
            await conn.execute("CREATE INDEX IF NOT EXISTS idx_gifts_status ON gift_orders(status, user_id)")
            await conn.execute("CREATE INDEX IF NOT EXISTS idx_shop_status ON shop_orders(status, user_id)")
        logging.info("Ma'lumotlar bazasi ulandi: PostgreSQL (doimiy saqlash)")
        return

    _is_pg = False
    db_dir = os.path.dirname(os.path.abspath(config.DB_PATH))
    if db_dir:
        os.makedirs(db_dir, exist_ok=True)
    _db = await aiosqlite.connect(config.DB_PATH)
    _db.row_factory = aiosqlite.Row
    await _db.execute("PRAGMA journal_mode=WAL")
    await _db.execute("PRAGMA synchronous=NORMAL")
    await _db.execute("PRAGMA busy_timeout=5000")
    await _db.executescript(SQLITE_SCHEMA)
    for q in (
        "ALTER TABLE users ADD COLUMN som_balance INTEGER DEFAULT 0",
        "ALTER TABLE users ADD COLUMN left_channel TEXT DEFAULT ''",
        "ALTER TABLE users ADD COLUMN left_at INTEGER DEFAULT 0",
        "ALTER TABLE contests ADD COLUMN max_part INTEGER DEFAULT 0",
        "ALTER TABLE contests ADD COLUMN req TEXT DEFAULT '[]'",
        "ALTER TABLE battles ADD COLUMN title TEXT",
        "ALTER TABLE battles ADD COLUMN body TEXT",
        "ALTER TABLE battles ADD COLUMN max_part INTEGER DEFAULT 50",
        "ALTER TABLE battle_options ADD COLUMN owner_id INTEGER DEFAULT 0",
    ):
        try:
            await _db.execute(q)
        except Exception:
            pass
    await _db.commit()
    logging.info("Ma'lumotlar bazasi ulandi: SQLite (%s)", config.DB_PATH)


async def close():
    global _db, _pool
    if _pool is not None:
        await _pool.close()
        _pool = None
    if _db is not None:
        await _db.close()
        _db = None


async def ping() -> bool:
    try:
        r = await fetchone("SELECT 1 AS ok")
        return bool(r and r["ok"] == 1)
    except Exception:
        logging.exception("DB ping xatoligi")
        return False


async def fetchone(q, p=()):
    if _is_pg:
        sql = _pg_sql(q)
        return await _pg_run(lambda c: c.fetchrow(sql, *p))
    cur = await _db.execute(q, p)
    r = await cur.fetchone()
    await cur.close()
    return r


async def fetchall(q, p=()):
    if _is_pg:
        sql = _pg_sql(q)
        return await _pg_run(lambda c: c.fetch(sql, *p))
    cur = await _db.execute(q, p)
    r = await cur.fetchall()
    await cur.close()
    return r


async def execute(q, p=()):
    if _is_pg:
        sql = _pg_sql(q)
        tbl = _insert_table(sql)
        if tbl in _SERIAL_TABLES and "RETURNING" not in sql.upper() and "DO NOTHING" not in sql.upper():
            sql = sql.rstrip().rstrip(";") + " RETURNING id"
            val = await _pg_run(lambda c: c.fetchval(sql, *p))
            return int(val) if val is not None else 0
        await _pg_run(lambda c: c.execute(sql, *p))
        return 0

    async with _sqlite_lock:
        cur = await _db.execute(q, p)
        await _db.commit()
        lid = cur.lastrowid
        await cur.close()
        return lid


async def exec_rc(q, p=()):
    if _is_pg:
        sql = _pg_sql(q)
        status = await _pg_run(lambda c: c.execute(sql, *p))
        parts = (status or "").split()
        return int(parts[-1]) if parts and parts[-1].isdigit() else 0

    async with _sqlite_lock:
        cur = await _db.execute(q, p)
        await _db.commit()
        rc = cur.rowcount
        await cur.close()
        return rc


_settings_cache: dict[str, tuple[str, float]] = {}


async def get_setting(key):
    now = time.time()
    cached = _settings_cache.get(key)
    if cached and cached[1] > now:
        return cached[0]
    r = await fetchone("SELECT value FROM settings WHERE key=?", (key,))
    val = r["value"] if r else DEFAULTS.get(key, "")
    _settings_cache[key] = (val, now + 30.0)
    return val


async def set_setting(key, value):
    sval = str(value)
    await execute(
        "INSERT INTO settings(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
        (key, sval),
    )
    _settings_cache[key] = (sval, time.time() + 30.0)


async def get_user(uid):
    return await fetchone("SELECT * FROM users WHERE id=?", (uid,))


async def ensure_user(u, ref=None):
    row = await get_user(u.id)
    if row:
        if row["username"] != u.username or row["full_name"] != u.full_name:
            await execute("UPDATE users SET username=?, full_name=? WHERE id=?", (u.username, u.full_name, u.id))
            row = await get_user(u.id)
        return row, False
    rb = ref if (ref and ref != u.id and await get_user(ref)) else None
    rc = await exec_rc(
        "INSERT INTO users(id,username,full_name,referred_by,created_at) VALUES(?,?,?,?,?) ON CONFLICT(id) DO NOTHING",
        (u.id, u.username, u.full_name, rb, int(time.time())),
    )
    return await get_user(u.id), bool(rc)
