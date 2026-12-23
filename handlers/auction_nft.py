import asyncio
import logging
import time

from aiogram import Router, F, Bot
from aiogram.exceptions import TelegramBadRequest, TelegramRetryAfter
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import Message, CallbackQuery

import config
import db
import gifts_catalog as gc
import helpers as h
import kb
from handlers import contests

router = Router()

_auc_locks: dict[int, asyncio.Lock] = {}
_nft_locks: dict[int, asyncio.Lock] = {}
_auc_dirty: set[int] = set()
_nft_dirty: set[int] = set()

NFT_EMOJIS = ("💎", "👑", "🎁", "💍", "🚀", "🧸", "🏆", "🌹", "🔥")


def _get_auc_lock(aid: int) -> asyncio.Lock:
    lk = _auc_locks.get(aid)
    if lk is None:
        if len(_auc_locks) > 500:
            _auc_locks.clear()
        lk = asyncio.Lock()
        _auc_locks[aid] = lk
    return lk


def _get_nft_lock(nbid: int) -> asyncio.Lock:
    lk = _nft_locks.get(nbid)
    if lk is None:
        if len(_nft_locks) > 500:
            _nft_locks.clear()
        lk = asyncio.Lock()
        _nft_locks[nbid] = lk
    return lk


def fmt_price(amount: int, currency: str) -> str:
    if currency == "stars":
        return f"{int(amount or 0)} ⭐"
    return f"{gc.fmt_som(amount)} so'm"


class NewAuction(StatesGroup):
    channel = State()
    title = State()
    desc = State()
    currency = State()
    start_price = State()
    min_step = State()
    hours = State()


class BidFlow(StatesGroup):
    amount = State()


class NewNftBattle(StatesGroup):
    channel = State()
    title = State()
    prize = State()
    max_part = State()
    hours = State()


class JoinNftFlow(StatesGroup):
    nft_name = State()
    nft_link = State()
    emoji = State()


# ================= AUCTION CORE =================
async def auction_text(a) -> str:
    cur_val = a["current_price"] if a["bids_count"] > 0 else a["start_price"]
    leader_line = "<i>Hali stavka qo'yilmagan</i>"
    if a["highest_bidder"]:
        u = await db.get_user(a["highest_bidder"])
        leader_line = h.user_link(a["highest_bidder"], u["full_name"] if u else str(a["highest_bidder"]))
    next_min = a["start_price"] if a["bids_count"] == 0 else (a["current_price"] + a["min_step"])
    status_line = (
        f"{h.pe('⏳')} <b>Tugash vaqti:</b> {h.fmt_ts(a['ends_at'])} ({contests.fmt_left(a['ends_at'])})"
        if a["status"] == "active"
        else f"{h.pe('🏁')} <b>Auksion yakunlandi!</b>"
    )
    return (
        f"{h.pe('🔨')} <b>AUKSION #{a['id']}: {h.esc(a['title'])}</b>\n\n"
        + (f"<blockquote>{h.esc(a['item_desc'])}</blockquote>\n" if a["item_desc"] else "")
        + f"{h.pe('💰')} <b>Joriy narx:</b> {fmt_price(cur_val, a['currency'])}\n"
        f"{h.pe('⚡')} <b>Minimal qadam:</b> +{fmt_price(a['min_step'], a['currency'])}\n"
        f"{h.pe('🔥')} <b>Keyingi min. stavka:</b> {fmt_price(next_min, a['currency'])}\n"
        f"{h.pe('👥')} <b>Stavkalar soni:</b> {a['bids_count']} ta\n"
        f"{h.pe('👑')} <b>Yetakchi:</b> {leader_line}\n\n"
        f"{status_line}"
    )


def auction_kb(a, me: str):
    if a["status"] != "active":
        return None
    rows = [[kb.ib("🔨 Stavka qo'yish", url=f"https://t.me/{me}?start=auc{a['id']}", style=kb.SUCCESS)]]
    if config.WEBAPP_URL:
        rows.append([kb.ib("🚀 Web Ilovada ochish", url=f"https://t.me/{me}?startapp=auc_{a['id']}", style=kb.PRIMARY)])
    return kb.markup(rows)


async def render_auction(bot: Bot, aid: int):
    a = await db.fetchone("SELECT * FROM auctions WHERE id=?", (aid,))
    if not a or not a["chat_id"] or not a["message_id"]:
        return
    me = await h.bot_username(bot)
    try:
        await bot.edit_message_text(
            await auction_text(a),
            chat_id=a["chat_id"],
            message_id=a["message_id"],
            reply_markup=auction_kb(a, me),
        )
    except TelegramRetryAfter:
        _auc_dirty.add(aid)
    except TelegramBadRequest:
        pass


async def create_auction(
    bot: Bot,
    creator_id: int,
    title: str,
    item_desc: str,
    currency: str,
    start_price: int,
    min_step: int,
    hours: float,
    raw_channel: str = "",
):
    chat_id = 0
    if raw_channel and raw_channel.strip() != "0":
        chat, err = await contests.validate_channel(bot, creator_id, raw_channel)
        if err:
            return None, err
        chat_id = chat.id

    now = int(time.time())
    ends_at = int(now + hours * 3600)
    aid = await db.execute(
        "INSERT INTO auctions(chat_id,title,item_desc,currency,start_price,min_step,current_price,highest_bidder,bids_count,ends_at,status,creator,created_at) "
        "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (chat_id, title[:120], item_desc[:400], currency, start_price, min_step, 0, 0, 0, ends_at, "active", creator_id, now),
    )
    if chat_id:
        a = await db.fetchone("SELECT * FROM auctions WHERE id=?", (aid,))
        me = await h.bot_username(bot)
        try:
            msg = await bot.send_message(chat_id, await auction_text(a), reply_markup=auction_kb(a, me))
            await db.execute("UPDATE auctions SET message_id=? WHERE id=?", (msg.message_id, aid))
        except Exception as e:
            await db.execute("DELETE FROM auctions WHERE id=?", (aid,))
            return None, f"Kanalga yuborib bo'lmadi: {e}"
    return aid, None


async def place_bid(bot: Bot, aid: int, user_row, amount: int) -> tuple[bool, str]:
    uid = user_row["id"]
    async with _get_auc_lock(aid):
        a = await db.fetchone("SELECT * FROM auctions WHERE id=?", (aid,))
        now = int(time.time())
        if not a or a["status"] != "active" or a["ends_at"] <= now:
            return False, "🏁 Bu auksion yakunlangan."
        if a["highest_bidder"] == uid:
            return False, "👑 Siz allaqachon eng yuqori stavka egasisiz!"

        req_min = a["start_price"] if a["bids_count"] == 0 else (a["current_price"] + a["min_step"])
        if amount < req_min:
            return False, f"❗ Minimal stavka: {fmt_price(req_min, a['currency'])}"

        col = "stars" if a["currency"] == "stars" else "som_balance"
        if not await db.exec_rc(f"UPDATE users SET {col}={col}-? WHERE id=? AND {col}>=?", (amount, uid, amount)):
            return False, f"❗ Hisobingizda mablag' yetarli emas (kerak: {fmt_price(amount, a['currency'])})."

        prev_uid = int(a["highest_bidder"] or 0)
        prev_amt = int(a["current_price"] or 0)
        if prev_uid and prev_amt > 0:
            await db.execute(f"UPDATE users SET {col}={col}+? WHERE id=?", (prev_amt, prev_uid))

        new_ends = max(a["ends_at"], now + 60)  # 60s anti-sniping
        await db.execute(
            "UPDATE auctions SET current_price=?, highest_bidder=?, bids_count=bids_count+1, ends_at=? WHERE id=?",
            (amount, uid, new_ends, aid),
        )
        await db.execute(
            "INSERT INTO auction_bids(auction_id,user_id,amount,created_at) VALUES(?,?,?,?)",
            (aid, uid, amount, now),
        )
        _auc_dirty.add(aid)

    if prev_uid and prev_amt > 0:
        try:
            await bot.send_message(
                prev_uid,
                f"{h.pe('⚡')} <b>Auksion #{aid} — stavkangizdan o'zib ketishdi!</b>\n\n"
                f"🔨 Lot: <b>{h.esc(a['title'])}</b>\n"
                f"💰 Yangi stavka: <b>{fmt_price(amount, a['currency'])}</b>\n"
                f"💵 Avvalgi <b>{fmt_price(prev_amt, a['currency'])}</b> mablag'ingiz hisobingizga qaytarildi!",
            )
        except Exception:
            pass
    return True, f"✅ Stavkangiz qabul qilindi: {fmt_price(amount, a['currency'])}"


async def finish_auction(bot: Bot, a):
    if not await db.exec_rc("UPDATE auctions SET status='done' WHERE id=? AND status='active'", (a["id"],)):
        return
    a = await db.fetchone("SELECT * FROM auctions WHERE id=?", (a["id"],))
    await render_auction(bot, a["id"])
    if a["highest_bidder"]:
        u = await db.get_user(a["highest_bidder"])
        win_txt = (
            f"{h.pe('🏆')} <b>G'olib:</b> {h.user_link(a['highest_bidder'], u['full_name'] if u else str(a['highest_bidder']))}\n"
            f"{h.pe('💰')} <b>Yakuniy narx:</b> {fmt_price(a['current_price'], a['currency'])}"
        )
        try:
            await bot.send_message(
                a["highest_bidder"],
                f"{h.pe('🎉')} <b>Tabriklaymiz! Auksion #{a['id']} da g'olib bo'ldingiz!</b>\n\n"
                f"🔨 Lot: <b>{h.esc(a['title'])}</b>\n"
                f"💰 Narx: <b>{fmt_price(a['current_price'], a['currency'])}</b>\n\n"
                "Adminlar tez orada sovrinni topshirishadi!",
            )
        except Exception:
            pass
    else:
        win_txt = "😔 Stavka qo'yilmagan."

    if a["chat_id"] and a["message_id"]:
        try:
            await bot.send_message(
                a["chat_id"],
                f"{h.pe('🏁')} <b>Auksion #{a['id']} yakunlandi!</b>\n\n🔨 {h.esc(a['title'])}\n{win_txt}",
                reply_to_message_id=a["message_id"],
            )
        except Exception:
            pass
    for aid_adm in set(await h.all_admins()) | ({a["creator"]} if a["creator"] else set()):
        try:
            await bot.send_message(
                aid_adm,
                f"{h.pe('🏁')} <b>Auksion #{a['id']} yakunlandi!</b>\n🔨 {h.esc(a['title'])}\n{win_txt}",
            )
        except Exception:
            pass


# ================= NFT BATTLE CORE =================
async def get_nft_entries(nbid: int):
    return await db.fetchall("SELECT * FROM nft_entries WHERE battle_id=? ORDER BY votes DESC, idx", (nbid,))


def nft_battle_text(nb, entries) -> str:
    head = h.esc(nb["title"] or "NFT BATTLE")
    prize = f"\n{h.pe('🏆')} <b>Sovrin:</b> {h.esc(nb['prize'])}" if nb["prize"] else ""
    if nb["status"] != "active":
        return f"{h.pe('👑')} <b>{head}</b>{prize}\n📊 Ishtirokchilar: {len(entries)} ta\n\n{h.pe('🏁')} <b>NFT Batl yakunlandi!</b>"
    return (
        f"{h.pe('👑')} <b>{head}</b>{prize}\n\n"
        f"{h.pe('💎')} <b>Ishtirokchilar:</b> {len(entries)}/{nb['max_part']}\n"
        f"{h.pe('⏳')} <b>Tugash vaqti:</b> {h.fmt_ts(nb['ends_at'])} ({contests.fmt_left(nb['ends_at'])})\n\n"
        "👇 <i>Eng zo'r NFT ga ovoz bering yoki o'zingizning NFT ingizni qo'shing!</i>"
    )


def nft_battle_kb(nb, entries, me: str):
    if nb["status"] != "active":
        return None
    rows = [
        [kb.ib(f"{e['emoji']} {e['nft_name']} — {e['votes']} 💎", url=f"https://t.me/{me}?start=nv{nb['id']}_{e['idx']}", style=kb.SUCCESS)]
        for e in entries
    ]
    if len(entries) < (nb["max_part"] or 30):
        rows.append([kb.ib("👑 NFT Qo'shish ➕", url=f"https://t.me/{me}?start=nj{nb['id']}", style=kb.PRIMARY)])
    rows.append([kb.ib("📊 Natijalar", cb=f"nbr:{nb['id']}")])
    return kb.markup(rows)


async def render_nft_battle(bot: Bot, nbid: int):
    nb = await db.fetchone("SELECT * FROM nft_battles WHERE id=?", (nbid,))
    if not nb or not nb["chat_id"] or not nb["message_id"] or nb["status"] != "active":
        return
    entries = await get_nft_entries(nbid)
    me = await h.bot_username(bot)
    try:
        await bot.edit_message_text(
            nft_battle_text(nb, entries),
            chat_id=nb["chat_id"],
            message_id=nb["message_id"],
            reply_markup=nft_battle_kb(nb, entries, me),
        )
    except TelegramRetryAfter:
        _nft_dirty.add(nbid)
    except TelegramBadRequest:
        pass


async def create_nft_battle(
    bot: Bot,
    creator_id: int,
    title: str,
    prize: str,
    max_part: int,
    hours: float,
    raw_channel: str = "",
):
    chat_id = 0
    if raw_channel and raw_channel.strip() != "0":
        chat, err = await contests.validate_channel(bot, creator_id, raw_channel)
        if err:
            return None, err
        chat_id = chat.id

    now = int(time.time())
    ends_at = int(now + hours * 3600)
    nbid = await db.execute(
        "INSERT INTO nft_battles(chat_id,title,prize,max_part,ends_at,status,creator,created_at) VALUES(?,?,?,?,?,?,?,?)",
        (chat_id, title[:120], prize[:120], max_part, ends_at, "active", creator_id, now),
    )
    if chat_id:
        nb = await db.fetchone("SELECT * FROM nft_battles WHERE id=?", (nbid,))
        me = await h.bot_username(bot)
        try:
            msg = await bot.send_message(chat_id, nft_battle_text(nb, []), reply_markup=nft_battle_kb(nb, [], me))
            await db.execute("UPDATE nft_battles SET message_id=? WHERE id=?", (msg.message_id, nbid))
        except Exception as e:
            await db.execute("DELETE FROM nft_battles WHERE id=?", (nbid,))
            return None, f"Kanalga yuborib bo'lmadi: {e}"
    return nbid, None


async def _nft_channel_gate_ok(bot: Bot, nb, uid: int) -> tuple[bool, dict | None]:
    if not nb["chat_id"]:
        return True, None
    try:
        mem = await bot.get_chat_member(nb["chat_id"], uid)
        ok = mem.status in contests.MEMBER or (mem.status == "restricted" and getattr(mem, "is_member", False))
    except Exception:
        ok = True
    if ok:
        return True, None
    ch = await db.fetchone("SELECT * FROM bot_channels WHERE chat_id=?", (nb["chat_id"],))
    info = {"title": ch["title"], "username": ch["username"], "url": f"https://t.me/{ch['username']}" if ch and ch["username"] else None} if ch else None
    return False, info


async def join_nft_battle(bot: Bot, nbid: int, user_row, nft_name: str, nft_link: str = "", emoji: str = "💎") -> tuple[bool, str, dict | None]:
    uid = user_row["id"]
    nb = await db.fetchone("SELECT * FROM nft_battles WHERE id=?", (nbid,))
    if not nb or nb["status"] != "active" or nb["ends_at"] <= time.time():
        return False, "🏁 Bu NFT Batl yakunlangan.", None
    ok_ch, ch_info = await _nft_channel_gate_ok(bot, nb, uid)
    if not ok_ch:
        return False, "❗ Qatnashish uchun avval kanalga obuna bo'ling.", ch_info

    clean_name = (nft_name or "").strip()[:40]
    if not clean_name:
        return False, "❗ NFT nomini kiriting.", None
    clean_link = (nft_link or "").strip()[:200]
    clean_emoji = emoji if emoji in NFT_EMOJIS else "💎"

    async with _get_nft_lock(nbid):
        if await db.fetchone("SELECT 1 FROM nft_entries WHERE battle_id=? AND owner_id=?", (nbid, uid)):
            return False, "✅ Siz allaqachon bu NFT Batlda qatnashyapsiz.", None
        cnt = await db.fetchone("SELECT COUNT(*) c, COALESCE(MAX(idx),0) mx FROM nft_entries WHERE battle_id=?", (nbid,))
        if cnt["c"] >= (nb["max_part"] or 30):
            return False, "❗ Ishtirokchilar soni to'lgan.", None
        await db.execute(
            "INSERT INTO nft_entries(battle_id,idx,owner_id,nft_name,nft_link,emoji,votes) VALUES(?,?,?,?,?,?,0)",
            (nbid, cnt["mx"] + 1, uid, clean_name, clean_link, clean_emoji),
        )
    _nft_dirty.add(nbid)
    return True, f"✅ NFT qo'shildi: {clean_emoji} {clean_name}", None


async def vote_nft_battle(bot: Bot, nbid: int, uid: int, idx: int) -> tuple[bool, str, dict | None, int]:
    nb = await db.fetchone("SELECT * FROM nft_battles WHERE id=?", (nbid,))
    if not nb or nb["status"] != "active" or nb["ends_at"] <= time.time():
        return False, "🏁 Bu NFT Batl yakunlangan.", None, 0
    entry = await db.fetchone("SELECT * FROM nft_entries WHERE battle_id=? AND idx=?", (nbid, idx))
    if not entry:
        return False, "❌ NFT topilmadi.", None, 0
    ok_ch, ch_info = await _nft_channel_gate_ok(bot, nb, uid)
    if not ok_ch:
        return False, "❗ Ovoz berish uchun avval kanalga obuna bo'ling.", ch_info, 0
    if not await db.exec_rc(
        "INSERT INTO nft_votes(battle_id,user_id,choice) VALUES(?,?,?) ON CONFLICT(battle_id,user_id) DO NOTHING",
        (nbid, uid, idx),
    ):
        return False, "❗ Siz allaqachon ovoz bergansiz!", None, 0
    await db.execute("UPDATE nft_entries SET votes=votes+1 WHERE battle_id=? AND idx=?", (nbid, idx))
    entry = await db.fetchone("SELECT * FROM nft_entries WHERE battle_id=? AND idx=?", (nbid, idx))
    _nft_dirty.add(nbid)
    return True, f"✅ Ovozingiz qabul qilindi: {entry['emoji']} {entry['nft_name']}", None, entry["votes"]


async def finish_nft_battle(bot: Bot, nb):
    if not await db.exec_rc("UPDATE nft_battles SET status='done' WHERE id=? AND status='active'", (nb["id"],)):
        return
    nb = await db.fetchone("SELECT * FROM nft_battles WHERE id=?", (nb["id"],))
    entries = await get_nft_entries(nb["id"])
    top = entries[0]["votes"] if entries else 0
    winners = [e["nft_name"] for e in entries if e["votes"] == top]
    if top == 0:
        res = "😔 Ovoz berilmadi."
    elif len(winners) > 1:
        res = "🤝 <b>Durang:</b> " + ", ".join(h.esc(w) for w in winners)
    else:
        res = f"{h.pe('🏆')} <b>G'olib NFT: {h.esc(winners[0])}</b> ({top} 💎)"
    rank = "\n".join(f"{h.medal(i)} {e['emoji']} {h.esc(e['nft_name'])} — {e['votes']} 💎" for i, e in enumerate(entries[:10]))
    if nb["chat_id"] and nb["message_id"]:
        try:
            await bot.edit_message_text(
                nft_battle_text(nb, entries) + f"\n\n{rank}\n\n{res}",
                chat_id=nb["chat_id"],
                message_id=nb["message_id"],
            )
        except Exception:
            pass
        try:
            await bot.send_message(nb["chat_id"], f"{h.pe('🏁')} <b>NFT Batl yakunlandi!</b>\n\n{res}", reply_to_message_id=nb["message_id"])
        except Exception:
            pass
    if nb["creator"]:
        try:
            await bot.send_message(nb["creator"], f"{h.pe('🏁')} NFT Batl #{nb['id']} yakunlandi.\n\n{rank}\n\n{res}")
        except Exception:
            pass


# ================= SCHEDULER & REFRESHER =================
async def extra_scheduler(bot: Bot):
    while True:
        try:
            now = int(time.time())
            for a in await db.fetchall("SELECT * FROM auctions WHERE status='active' AND ends_at<=?", (now,)):
                await finish_auction(bot, a)
            for nb in await db.fetchall("SELECT * FROM nft_battles WHERE status='active' AND ends_at<=?", (now,)):
                await finish_nft_battle(bot, nb)
        except asyncio.CancelledError:
            raise
        except Exception:
            logging.exception("extra_scheduler error")
        await asyncio.sleep(20)


async def extra_refresher(bot: Bot):
    while True:
        await asyncio.sleep(1.5)
        if _auc_dirty:
            ids = list(_auc_dirty)
            _auc_dirty.clear()
            for aid in ids:
                try:
                    await render_auction(bot, aid)
                except Exception:
                    logging.exception("auc refresh error")
        if _nft_dirty:
            ids = list(_nft_dirty)
            _nft_dirty.clear()
            for nbid in ids:
                try:
                    await render_nft_battle(bot, nbid)
                except Exception:
                    logging.exception("nft refresh error")


# ================= BOT HANDLERS: AUCTION =================
async def auction_list_view(uid: int):
    now = int(time.time())
    rows = await db.fetchall("SELECT * FROM auctions WHERE status='active' AND ends_at>? ORDER BY id DESC LIMIT 12", (now,))
    is_adm = await h.is_admin(uid)
    if not rows:
        btns = [[kb.ib("🔨 Yangi Auksion yaratish", cb="auc_new", style=kb.SUCCESS)]] if is_adm else []
        return f"{h.pe('🔨')} <b>Auksion bo'limi</b>\n\nHozircha faol auksionlar yo'q.", kb.markup(btns) if btns else None
    lines = [f"{h.pe('🔨')} <b>Faol Auksionlar</b>\n"]
    btns = []
    for a in rows:
        cur = a["current_price"] if a["bids_count"] > 0 else a["start_price"]
        lines.append(f"• <b>#{a['id']} {h.esc(a['title'])}</b> — {fmt_price(cur, a['currency'])} ({contests.fmt_left(a['ends_at'])})")
        btns.append([kb.ib(f"🔨 #{a['id']} {a['title'][:22]} • {fmt_price(cur, a['currency'])}", cb=f"auc_open:{a['id']}", style=kb.PRIMARY)])
    if is_adm:
        btns.append([kb.ib("➕ Yangi Auksion yaratish", cb="auc_new", style=kb.SUCCESS)])
    return "\n".join(lines), kb.markup(btns)


async def send_auction_card(target_msg: Message, aid: int, uid: int):
    a = await db.fetchone("SELECT * FROM auctions WHERE id=?", (aid,))
    if not a:
        return await target_msg.answer("❌ Auksion topilmadi.", reply_markup=await h.menu_for(uid))
    rows = []
    if a["status"] == "active" and a["ends_at"] > time.time():
        req_min = a["start_price"] if a["bids_count"] == 0 else (a["current_price"] + a["min_step"])
        rows.append([
            kb.ib(f"🔨 Min stavka ({fmt_price(req_min, a['currency'])})", cb=f"auc_quick:{aid}", style=kb.SUCCESS),
            kb.ib("✏️ Boshqa narx", cb=f"auc_bid:{aid}", style=kb.PRIMARY),
        ])
        if a["creator"] == uid or await h.is_admin(uid):
            rows.append([kb.ib("🏁 Auksionni yakunlash", cb=f"auc_fin:{aid}", style=kb.DANGER)])
    rows.append([kb.ib("🔄 Yangilash", cb=f"auc_open:{aid}"), kb.ib("⬅️ Ro'yxat", cb="auc_list")])
    await target_msg.answer(await auction_text(a), reply_markup=kb.markup(rows))


@router.message(F.text.in_(kb.both(kb.BTN_AUCTION)))
async def auc_menu(m: Message, state: FSMContext):
    await state.clear()
    txt, mk = await auction_list_view(m.from_user.id)
    await m.answer(txt, reply_markup=mk)


@router.callback_query(F.data == "auc_list")
async def auc_list_cb(cb: CallbackQuery, state: FSMContext):
    await state.clear()
    txt, mk = await auction_list_view(cb.from_user.id)
    await h.safe_edit(cb.message, txt, mk)
    await cb.answer()


@router.callback_query(F.data.startswith("auc_open:"))
async def auc_open_cb(cb: CallbackQuery):
    aid = int(cb.data.split(":")[1])
    await send_auction_card(cb.message, aid, cb.from_user.id)
    await cb.answer()


@router.callback_query(F.data.startswith("auc_quick:"))
async def auc_quick_cb(cb: CallbackQuery, bot: Bot):
    aid = int(cb.data.split(":")[1])
    a = await db.fetchone("SELECT * FROM auctions WHERE id=?", (aid,))
    if not a:
        return await cb.answer("Topilmadi.", show_alert=True)
    req_min = a["start_price"] if a["bids_count"] == 0 else (a["current_price"] + a["min_step"])
    u = await db.get_user(cb.from_user.id)
    ok, msg = await place_bid(bot, aid, u, req_min)
    await cb.answer(msg[:200], show_alert=not ok)
    if ok:
        await send_auction_card(cb.message, aid, cb.from_user.id)


@router.callback_query(F.data.startswith("auc_bid:"))
async def auc_bid_prompt(cb: CallbackQuery, state: FSMContext):
    aid = int(cb.data.split(":")[1])
    a = await db.fetchone("SELECT * FROM auctions WHERE id=?", (aid,))
    if not a or a["status"] != "active":
        return await cb.answer("Auksion yakunlangan.", show_alert=True)
    req_min = a["start_price"] if a["bids_count"] == 0 else (a["current_price"] + a["min_step"])
    await state.set_state(BidFlow.amount)
    await state.update_data(aid=aid)
    await cb.message.answer(
        f"🔨 <b>Auksion #{aid} ga stavka qo'yish</b>\n\n"
        f"🔥 Minimal stavka: <b>{fmt_price(req_min, a['currency'])}</b>\n"
        "Taklif qilmoqchi bo'lgan summangizni raqamda yuboring:",
        reply_markup=kb.cancel_kb(),
    )
    await cb.answer()


@router.message(BidFlow.amount, F.text)
async def auc_bid_amount(m: Message, state: FSMContext, bot: Bot):
    raw = m.text.replace(" ", "").replace(",", "").strip()
    if not raw.isdigit():
        return await m.answer("❗ Faqat butun son kiriting.", reply_markup=kb.cancel_kb())
    d = await state.get_data()
    aid = d["aid"]
    await state.clear()
    u = await db.get_user(m.from_user.id)
    ok, msg = await place_bid(bot, aid, u, int(raw))
    await m.answer(msg, reply_markup=await h.menu_for(m.from_user.id))
    if ok:
        await send_auction_card(m, aid, m.from_user.id)


@router.callback_query(F.data.startswith("auc_fin:"))
async def auc_finish_cb(cb: CallbackQuery, bot: Bot):
    aid = int(cb.data.split(":")[1])
    a = await db.fetchone("SELECT * FROM auctions WHERE id=?", (aid,))
    if not a or (a["creator"] != cb.from_user.id and not await h.is_admin(cb.from_user.id)):
        return await cb.answer("❗ Ruxsat yo'q.", show_alert=True)
    await finish_auction(bot, a)
    await cb.answer("🏁 Auksion yakunlandi!")


@router.message(F.text.in_(kb.both(kb.A_AUC)))
async def auc_create_btn(m: Message, state: FSMContext):
    if not await h.is_admin(m.from_user.id):
        return
    await state.clear()
    await state.set_state(NewAuction.channel)
    await m.answer("🔨 <b>Yangi Auksion yaratish</b>\n\nKanal @username yuboring (yoki kanalga chiqarmaslik uchun <code>0</code>):", reply_markup=kb.cancel_kb())


@router.callback_query(F.data == "auc_new")
async def auc_create_cb(cb: CallbackQuery, state: FSMContext):
    if not await h.is_admin(cb.from_user.id):
        return await cb.answer("Faqat adminlar uchun.", show_alert=True)
    await state.clear()
    await state.set_state(NewAuction.channel)
    await cb.message.answer("🔨 <b>Yangi Auksion yaratish</b>\n\nKanal @username yuboring (yoki kanalga chiqarmaslik uchun <code>0</code>):", reply_markup=kb.cancel_kb())
    await cb.answer()


@router.message(NewAuction.channel, F.text)
async def auc_ch(m: Message, state: FSMContext, bot: Bot):
    raw = m.text.strip()
    if raw != "0":
        _, err = await contests.validate_channel(bot, m.from_user.id, raw)
        if err:
            return await m.answer(err, reply_markup=kb.cancel_kb())
    await state.update_data(channel=raw)
    await state.set_state(NewAuction.title)
    await m.answer("📝 Lot nomini kiriting (masalan: <code>Plush Pepe NFT #45</code>):", reply_markup=kb.cancel_kb())


@router.message(NewAuction.title, F.text)
async def auc_title(m: Message, state: FSMContext):
    await state.update_data(title=m.text.strip())
    await state.set_state(NewAuction.desc)
    await m.answer("📄 Qisqacha tavsif yuboring (o'tkazib yuborish uchun <code>0</code>):", reply_markup=kb.cancel_kb())


@router.message(NewAuction.desc, F.text)
async def auc_desc(m: Message, state: FSMContext):
    t = m.text.strip()
    await state.update_data(desc="" if t == "0" else t)
    await state.set_state(NewAuction.currency)
    mk = kb.markup([[kb.ib("💵 So'm", cb="acur:som", style=kb.SUCCESS), kb.ib("⭐ Stars", cb="acur:stars", style=kb.PRIMARY)]])
    await m.answer("💰 Auksion valyutasini tanlang:", reply_markup=mk)


@router.callback_query(NewAuction.currency, F.data.startswith("acur:"))
async def auc_cur(cb: CallbackQuery, state: FSMContext):
    cur = cb.data.split(":")[1]
    await state.update_data(currency=cur)
    await state.set_state(NewAuction.start_price)
    await cb.message.answer(f"💵 Boshlang'ich narxni kiriting ({'so`m' if cur=='som' else 'Stars'}):", reply_markup=kb.cancel_kb())
    await cb.answer()


@router.message(NewAuction.start_price, F.text)
async def auc_start_p(m: Message, state: FSMContext):
    if not m.text.strip().isdigit() or int(m.text.strip()) < 1:
        return await m.answer("❗ Musbat son kiriting.", reply_markup=kb.cancel_kb())
    await state.update_data(start_price=int(m.text.strip()))
    await state.set_state(NewAuction.min_step)
    await m.answer("⚡ Minimal stavka qadamini kiriting (masalan: <code>5000</code>):", reply_markup=kb.cancel_kb())


@router.message(NewAuction.min_step, F.text)
async def auc_step(m: Message, state: FSMContext):
    if not m.text.strip().isdigit() or int(m.text.strip()) < 1:
        return await m.answer("❗ Musbat son kiriting.", reply_markup=kb.cancel_kb())
    await state.update_data(min_step=int(m.text.strip()))
    await state.set_state(NewAuction.hours)
    await m.answer("⏳ Auksion necha soat davom etadi? (masalan: <code>24</code> yoki <code>0.5</code>):", reply_markup=kb.cancel_kb())


@router.message(NewAuction.hours, F.text)
async def auc_hrs(m: Message, state: FSMContext, bot: Bot):
    try:
        hrs = float(m.text.replace(",", ".").strip())
    except ValueError:
        return await m.answer("❗ Son kiriting (masalan: 24 yoki 0.5).", reply_markup=kb.cancel_kb())
    if not 0.05 <= hrs <= 720:
        return await m.answer("❗ 0.05 dan 720 soatgacha kiriting.", reply_markup=kb.cancel_kb())
    d = await state.get_data()
    await state.clear()
    aid, err = await create_auction(
        bot, m.from_user.id, d["title"], d["desc"], d["currency"], d["start_price"], d["min_step"], hrs, d["channel"]
    )
    if err:
        return await m.answer(f"❌ {err}", reply_markup=await h.menu_for(m.from_user.id))
    await m.answer(f"✅ <b>Auksion #{aid} ishga tushirildi!</b>", reply_markup=await h.menu_for(m.from_user.id))


# ================= BOT HANDLERS: NFT BATTLE =================
async def nft_list_view():
    now = int(time.time())
    rows = await db.fetchall("SELECT * FROM nft_battles WHERE status='active' AND ends_at>? ORDER BY id DESC LIMIT 12", (now,))
    btns = []
    if not rows:
        btns.append([kb.ib("👑 Yangi NFT Batl yaratish", cb="nb_new", style=kb.SUCCESS)])
        return f"{h.pe('👑')} <b>NFT Batl bo'limi</b>\n\nHozircha faol NFT batllar yo'q. Birinchi bo'lib yarating!", kb.markup(btns)
    lines = [f"{h.pe('👑')} <b>Faol NFT Batllar</b>\n"]
    for nb in rows:
        lines.append(f"• <b>#{nb['id']} {h.esc(nb['title'])}</b> ({contests.fmt_left(nb['ends_at'])})")
        btns.append([kb.ib(f"👑 #{nb['id']} {nb['title'][:24]}", cb=f"nb_open:{nb['id']}", style=kb.PRIMARY)])
    btns.append([kb.ib("➕ Yangi NFT Batl yaratish", cb="nb_new", style=kb.SUCCESS)])
    return "\n".join(lines), kb.markup(btns)


async def send_nft_card(target_msg: Message, nbid: int, uid: int):
    nb = await db.fetchone("SELECT * FROM nft_battles WHERE id=?", (nbid,))
    if not nb:
        return await target_msg.answer("❌ NFT Batl topilmadi.")
    entries = await get_nft_entries(nbid)
    rows = []
    if nb["status"] == "active" and nb["ends_at"] > time.time():
        for e in entries:
            rows.append([kb.ib(f"{e['emoji']} {e['nft_name']} — {e['votes']} 💎", cb=f"nb_v:{nbid}:{e['idx']}", style=kb.SUCCESS)])
        if len(entries) < nb["max_part"]:
            rows.append([kb.ib("➕ Mening NFT imni qo'shish", cb=f"nb_j:{nbid}", style=kb.PRIMARY)])
        if nb["creator"] == uid or await h.is_admin(uid):
            rows.append([kb.ib("🏁 Yakunlash", cb=f"nb_fin:{nbid}", style=kb.DANGER)])
    rows.append([kb.ib("⬅️ Ro'yxat", cb="nb_list")])
    await target_msg.answer(nft_battle_text(nb, entries), reply_markup=kb.markup(rows))


@router.message(F.text.in_(kb.both(kb.BTN_NFT_BATTLE)))
async def nft_menu(m: Message, state: FSMContext):
    await state.clear()
    txt, mk = await nft_list_view()
    await m.answer(txt, reply_markup=mk)


@router.callback_query(F.data == "nb_list")
async def nft_list_cb(cb: CallbackQuery):
    txt, mk = await nft_list_view()
    await h.safe_edit(cb.message, txt, mk)
    await cb.answer()


@router.callback_query(F.data.startswith("nb_open:"))
async def nft_open_cb(cb: CallbackQuery):
    await send_nft_card(cb.message, int(cb.data.split(":")[1]), cb.from_user.id)
    await cb.answer()


@router.callback_query(F.data.startswith("nbr:"))
async def nft_results_cb(cb: CallbackQuery):
    nbid = int(cb.data.split(":")[1])
    nb = await db.fetchone("SELECT * FROM nft_battles WHERE id=?", (nbid,))
    if not nb:
        return await cb.answer("Topilmadi.", show_alert=True)
    entries = await get_nft_entries(nbid)
    lines = [f"{i}. {e['emoji']} {e['nft_name']} — {e['votes']} 💎" for i, e in enumerate(entries[:7], 1)] or ["Hali NFT yo'q."]
    await cb.answer(("👑 NFT Batl natijalari\n" + "\n".join(lines))[:200], show_alert=True)


@router.callback_query(F.data.startswith("nb_v:"))
async def nft_vote_cb(cb: CallbackQuery, bot: Bot):
    _, nbid_s, idx_s = cb.data.split(":")
    ok, msg, _, _ = await vote_nft_battle(bot, int(nbid_s), cb.from_user.id, int(idx_s))
    await cb.answer(msg[:200], show_alert=not ok)
    if ok:
        await send_nft_card(cb.message, int(nbid_s), cb.from_user.id)


@router.callback_query(F.data.startswith("nb_j:"))
async def nft_join_prompt(cb: CallbackQuery, state: FSMContext):
    nbid = int(cb.data.split(":")[1])
    await state.clear()
    await state.set_state(JoinNftFlow.nft_name)
    await state.update_data(nbid=nbid)
    await cb.message.answer("👑 <b>NFT Batlga qo'shilish</b>\n\nNFT nomini yozing (masalan: <code>Plush Pepe #124</code>):", reply_markup=kb.cancel_kb())
    await cb.answer()


@router.message(JoinNftFlow.nft_name, F.text)
async def nft_join_name(m: Message, state: FSMContext):
    await state.update_data(nft_name=m.text.strip())
    await state.set_state(JoinNftFlow.nft_link)
    await m.answer("🔗 NFT havolasi (masalan <code>https://t.me/nft/...</code>) yuboring yoki <code>0</code>:", reply_markup=kb.cancel_kb())


@router.message(JoinNftFlow.nft_link, F.text)
async def nft_join_link(m: Message, state: FSMContext):
    t = m.text.strip()
    await state.update_data(nft_link="" if t == "0" else t)
    await state.set_state(JoinNftFlow.emoji)
    rows = [[kb.ib(em, cb=f"nfe:{em}", style=kb.PRIMARY) for em in NFT_EMOJIS[i:i + 3]] for i in range(0, len(NFT_EMOJIS), 3)]
    await m.answer("✨ NFT uchun emoji tanlang:", reply_markup=kb.markup(rows))


@router.callback_query(JoinNftFlow.emoji, F.data.startswith("nfe:"))
async def nft_join_emoji(cb: CallbackQuery, state: FSMContext, bot: Bot):
    em = cb.data.split(":", 1)[1]
    d = await state.get_data()
    await state.clear()
    u = await db.get_user(cb.from_user.id)
    ok, msg, _ = await join_nft_battle(bot, d["nbid"], u, d["nft_name"], d["nft_link"], em)
    await cb.message.answer(msg, reply_markup=await h.menu_for(cb.from_user.id))
    await cb.answer()


@router.callback_query(F.data.startswith("nb_fin:"))
async def nft_fin_cb(cb: CallbackQuery, bot: Bot):
    nbid = int(cb.data.split(":")[1])
    nb = await db.fetchone("SELECT * FROM nft_battles WHERE id=?", (nbid,))
    if not nb or (nb["creator"] != cb.from_user.id and not await h.is_admin(cb.from_user.id)):
        return await cb.answer("❗ Ruxsat yo'q.", show_alert=True)
    await finish_nft_battle(bot, nb)
    await cb.answer("🏁 Yakunlandi!")


@router.callback_query(F.data == "nb_new")
async def nb_new_cb(cb: CallbackQuery, state: FSMContext):
    await state.clear()
    await state.set_state(NewNftBattle.channel)
    await cb.message.answer("👑 <b>Yangi NFT Batl yaratish</b>\n\nKanal @username yuboring (yoki faqat bot/ilova uchun <code>0</code>):", reply_markup=kb.cancel_kb())
    await cb.answer()


@router.message(NewNftBattle.channel, F.text)
async def nb_ch(m: Message, state: FSMContext, bot: Bot):
    raw = m.text.strip()
    if raw != "0":
        _, err = await contests.validate_channel(bot, m.from_user.id, raw)
        if err:
            return await m.answer(err, reply_markup=kb.cancel_kb())
    await state.update_data(channel=raw)
    await state.set_state(NewNftBattle.title)
    await m.answer("📝 NFT Batl sarlavhasini kiriting (masalan: <code>ENG QIMMAT NFT BATTLE</code>):", reply_markup=kb.cancel_kb())


@router.message(NewNftBattle.title, F.text)
async def nb_title(m: Message, state: FSMContext):
    await state.update_data(title=m.text.strip())
    await state.set_state(NewNftBattle.prize)
    await m.answer("🏆 Sovrin nima? (bo'lmasa <code>0</code> yuboring):", reply_markup=kb.cancel_kb())


@router.message(NewNftBattle.prize, F.text)
async def nb_prize(m: Message, state: FSMContext):
    t = m.text.strip()
    await state.update_data(prize="" if t == "0" else t)
    await state.set_state(NewNftBattle.max_part)
    await m.answer("👥 Maksimal ishtirokchilar soni? (2–50):", reply_markup=kb.cancel_kb())


@router.message(NewNftBattle.max_part, F.text)
async def nb_max(m: Message, state: FSMContext):
    if not m.text.strip().isdigit() or not 2 <= int(m.text.strip()) <= 50:
        return await m.answer("❗ 2 dan 50 gacha son kiriting.", reply_markup=kb.cancel_kb())
    await state.update_data(max_part=int(m.text.strip()))
    await state.set_state(NewNftBattle.hours)
    await m.answer("⏳ Necha soat davom etadi? (1–720):", reply_markup=kb.cancel_kb())


@router.message(NewNftBattle.hours, F.text)
async def nb_hrs(m: Message, state: FSMContext, bot: Bot):
    try:
        hrs = float(m.text.replace(",", ".").strip())
    except ValueError:
        return await m.answer("❗ Son kiriting.", reply_markup=kb.cancel_kb())
    if not 0.1 <= hrs <= 720:
        return await m.answer("❗ 0.1 dan 720 soatgacha kiriting.", reply_markup=kb.cancel_kb())
    d = await state.get_data()
    await state.clear()
    nbid, err = await create_nft_battle(bot, m.from_user.id, d["title"], d["prize"], d["max_part"], hrs, d["channel"])
    if err:
        return await m.answer(f"❌ {err}", reply_markup=await h.menu_for(m.from_user.id))
    await m.answer(f"✅ <b>NFT Batl #{nbid} yaratildi!</b>", reply_markup=await h.menu_for(m.from_user.id))


# Deep-link entry helpers from /start
async def start_auc_link(m: Message, aid: int):
    await send_auction_card(m, aid, m.from_user.id)


async def start_nft_vote_link(m: Message, bot: Bot, nbid: int, idx: int):
    ok, msg, ch_info, _ = await vote_nft_battle(bot, nbid, m.from_user.id, idx)
    mk = kb.markup([[kb.ib("📢 Kanalga o'tish", url=ch_info["url"])]]) if ch_info and ch_info.get("url") else await h.menu_for(m.from_user.id)
    await m.answer(msg, reply_markup=mk)


async def start_nft_join_link(m: Message, state: FSMContext, nbid: int):
    await state.clear()
    await state.set_state(JoinNftFlow.nft_name)
    await state.update_data(nbid=nbid)
    await m.answer("👑 <b>NFT Batlga qo'shilish</b>\n\nNFT nomini yozing (masalan: <code>Plush Pepe #124</code>):", reply_markup=kb.cancel_kb())
