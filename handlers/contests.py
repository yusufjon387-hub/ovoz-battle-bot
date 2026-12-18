import asyncio
import json
import logging
import random
import re
import time

from aiogram import Router, F, Bot
from aiogram.exceptions import TelegramBadRequest, TelegramRetryAfter
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import Message, CallbackQuery

import db
import kb
import helpers as h

router = Router()
rnd = random.SystemRandom()


class NewContest(StatesGroup):
    channel = State()
    title = State()
    prize = State()
    extra = State()
    max_part = State()
    winners = State()
    confirm = State()


class NewBattle(StatesGroup):
    channel = State()
    title = State()
    body = State()
    names = State()
    max_part = State()
    hours = State()


class EditBattleTime(StatesGroup):
    hours = State()


CH_PROMPT = ("📢 <b>Kanalni yuboring</b>\n\n1️⃣ Botni kanalingizga <b>admin</b> qiling (xabar yuborish huquqi bilan)\n"
             "2️⃣ Kanal @username yoki ID raqamini yuboring\n\nMasalan: <code>@mening_kanalim</code>")
MEMBER = ("creator", "administrator", "member")


def parse_chat(raw: str):
    raw = raw.strip()
    if raw.startswith("https://t.me/"):
        raw = "@" + raw.rstrip("/").split("/")[-1]
    elif not raw.startswith("@") and not raw.lstrip("-").isdigit():
        raw = "@" + raw
    return int(raw) if raw.lstrip("-").isdigit() else raw


async def validate_channel(bot: Bot, user_id: int, raw: str):
    try:
        chat = await bot.get_chat(parse_chat(raw))
    except Exception:
        return None, "❌ Kanal topilmadi. @username to'g'ri ekanini tekshiring va qayta yuboring."
    if chat.type != "channel":
        return None, "❌ Bu kanal emas. Faqat kanal qabul qilinadi."
    try:
        bm = await bot.get_chat_member(chat.id, bot.id)
        um = await bot.get_chat_member(chat.id, user_id)
    except Exception:
        return None, "❌ Bot kanalda admin emas. Avval botni kanalga admin qiling."
    if bm.status != "administrator" or getattr(bm, "can_post_messages", True) is False:
        return None, "❌ Botga kanalda xabar yuborish huquqi bering va qayta yuboring."
    if um.status not in ("creator", "administrator"):
        return None, "❌ Siz bu kanalning admini emassiz."
    await db.execute(
        "INSERT INTO bot_channels(chat_id,title,username) VALUES(?,?,?) "
        "ON CONFLICT(chat_id) DO UPDATE SET title=excluded.title, username=excluded.username",
        (chat.id, chat.title, chat.username),
    )
    return chat, None


async def to_main(m: Message):
    return await h.menu_for(m.from_user.id)


# ================= BATTLE =================
_dirty = set()
_battle_locks = {}
MAX_OPTIONS = 90


def _get_battle_lock(bid: int) -> asyncio.Lock:
    lock = _battle_locks.get(bid)
    if lock is None:
        if len(_battle_locks) > 1000:
            _battle_locks.clear()
        lock = asyncio.Lock()
        _battle_locks[bid] = lock
    return lock


async def get_opts(bid):
    return await db.fetchall("SELECT * FROM battle_options WHERE battle_id=? ORDER BY votes DESC, idx", (bid,))


DEFAULT_BODY = ("🔥 <b>YANGI OVOZ BATTLE BO'YICHA KURASH!</b> 🔥\n\n📊 Ishtirokchilar: {soni} ta\n\n"
                "👇 <i>Ovoz berish uchun ishtirokchi ustiga bosing!</i>")


def battle_text(b, opts):
    head = b["title"] or "OVOZ BATTLE"
    if b["status"] != "active":
        return f"<b>{head}</b>\n📊 Ishtirokchilar: {len(opts)} ta\n\n🏁 <b>Batl yakunlandi!</b>"
    body = (b["body"] or DEFAULT_BODY).replace("{soni}", str(len(opts))).replace("{vaqt}", h.fmt_ts(b["ends_at"]))
    return f"<b>{head}</b>\n{body}"


def battle_kb(b, opts, me):
    rows = [[kb.ib(f"{o['name']} — {o['votes']} 📦", url=f"https://t.me/{me}?start=v{b['id']}_{o['idx']}", style=kb.SUCCESS)]
            for o in opts]
    if len(opts) < (b["max_part"] or MAX_OPTIONS):
        rows.append([kb.ib("🏆 Konkursga Qo'shilish ➕", url=f"https://t.me/{me}?start=j{b['id']}", style=kb.SUCCESS)])
    rows.append([kb.ib("📊 Natijalar", cb=f"br:{b['id']}")])
    return kb.markup(rows)


async def render_battle(bot: Bot, bid):
    b = await db.fetchone("SELECT * FROM battles WHERE id=?", (bid,))
    if not b or b["status"] != "active" or not b["message_id"]:
        return
    opts = await get_opts(bid)
    me = await h.bot_username(bot)
    try:
        await bot.edit_message_text(battle_text(b, opts), chat_id=b["chat_id"], message_id=b["message_id"],
                                    reply_markup=battle_kb(b, opts, me))
    except TelegramRetryAfter:
        _dirty.add(bid)
    except TelegramBadRequest:
        pass


async def refresher(bot: Bot):
    while True:
        await asyncio.sleep(1.5)
        if not _dirty:
            continue
        ids = list(_dirty)
        _dirty.clear()
        for bid in ids:
            try:
                await render_battle(bot, bid)
            except Exception:
                logging.exception("refresh error")


def parse_names(raw: str):
    parts = re.split(r"(?i)\s+vs\s+|\s*\|\s*|\n|,", raw)
    names = []
    for p in parts:
        p = p.strip(" -•\t")
        if p and p not in names:
            names.append(p[:30])
    return names[:MAX_OPTIONS]


async def post_battle(bot: Bot, chat_id, title, names, hours=None, max_part=50, creator=0, body=None):
    if hours is None:
        hours = int(await db.get_setting("battle_hours") or 24)
    now = int(time.time())
    bid = await db.execute(
        "INSERT INTO battles(chat_id,name1,name2,title,body,max_part,ends_at,creator,created_at) VALUES(?,?,?,?,?,?,?,?,?)",
        (chat_id, "", "", title, body, max_part, now + hours * 3600, creator, now))
    for i, n in enumerate(names, 1):
        await db.execute("INSERT INTO battle_options(battle_id,idx,name,owner_id) VALUES(?,?,?,0)", (bid, i, n))
    b = await db.fetchone("SELECT * FROM battles WHERE id=?", (bid,))
    opts = await get_opts(bid)
    me = await h.bot_username(bot)
    try:
        msg = await bot.send_message(chat_id, battle_text(b, opts), reply_markup=battle_kb(b, opts, me))
    except Exception:
        await db.execute("DELETE FROM battles WHERE id=?", (bid,))
        await db.execute("DELETE FROM battle_options WHERE battle_id=?", (bid,))
        raise
    await db.execute("UPDATE battles SET message_id=? WHERE id=?", (msg.message_id, bid))
    return bid


@router.channel_post(F.text.regexp(r"(?i)^\s*#ovozbatl"))
async def channel_battle(m: Message, bot: Bot):
    body = re.sub(r"(?i)^\s*#ovozbatl\s*", "", m.text)
    lines = [l.strip() for l in body.split("\n") if l.strip()]
    title, names = None, []
    if len(lines) == 1 and re.search(r"(?i)\s+vs\s+|,|\|", lines[0]):
        names = parse_names(lines[0])
    elif lines:
        title = lines[0]
        names = parse_names("\n".join(lines[1:]))
    title = h.esc(title or f"{(m.chat.title or 'OVOZ BATTLE').upper()} !")
    await db.execute(
        "INSERT INTO bot_channels(chat_id,title,username) VALUES(?,?,?) "
        "ON CONFLICT(chat_id) DO UPDATE SET title=excluded.title, username=excluded.username",
        (m.chat.id, m.chat.title, m.chat.username),
    )
    try:
        await post_battle(bot, m.chat.id, title, names)
        await bot.delete_message(m.chat.id, m.message_id)
    except Exception as e:
        logging.warning("channel battle error: %s", e)


@router.callback_query(F.data == "c_ovoz_info")
async def ovoz_info(cb: CallbackQuery):
    await cb.message.answer(
        "🎙 <b>Ovoz Battle (Kanalda)</b>\n\n1️⃣ Botni kanalingizga <b>admin</b> qiling\n"
        "2️⃣ Kanalda yozing:\n\n<code>#ovozbatl XAYRULLAYEV CMBK !</code>\n\n"
        "Birinchi qator — batl sarlavhasi. Ishtirokchilarni oldindan qo'shmoqchi bo'lsangiz keyingi qatorlarga yozing:\n"
        "<code>#ovozbatl Sarlavha\n@ali\n@vali</code>\n\n"
        "3️⃣ Bot postni batlga aylantiradi: ishtirokchilar ro'yxati va ovozlari ko'rinadi, "
        "«🏆 Konkursga Qo'shilish» tugmasi orqali odamlar o'zlari qo'shilishadi, ism ustiga bosib ovoz beradi "
        "(har kim faqat <b>1 ta</b> ovoz).\n⏳ Batl tugagach g'olib e'lon qilinadi.")
    await cb.answer()


async def battle_gate(m: Message, bot: Bot, b):
    try:
        mem = await bot.get_chat_member(b["chat_id"], m.from_user.id)
        ok = mem.status in MEMBER or (mem.status == "restricted" and getattr(mem, "is_member", False))
    except Exception:
        ok = True
    if not ok:
        ch = await db.fetchone("SELECT * FROM bot_channels WHERE chat_id=?", (b["chat_id"],))
        mk = kb.markup([[kb.ib("📢 Kanalga o'tish", url=f"https://t.me/{ch['username']}")]]) if ch and ch["username"] else None
        await m.answer("❗ Ovoz berish yoki qatnashish uchun avval batl o'tayotgan kanalga obuna bo'ling, "
                       "so'ng tugmani qayta bosing.", reply_markup=mk)
    return ok


async def vote_link(m: Message, bot: Bot, bid: int, idx: int):
    menu = await h.menu_for(m.from_user.id)
    b = await db.fetchone("SELECT * FROM battles WHERE id=?", (bid,))
    if not b or b["status"] != "active" or b["ends_at"] <= time.time():
        return await m.answer("🏁 Bu batl yakunlangan.", reply_markup=menu)
    opt = await db.fetchone("SELECT * FROM battle_options WHERE battle_id=? AND idx=?", (bid, idx))
    if not opt:
        return await m.answer("❌ Ishtirokchi topilmadi.", reply_markup=menu)
    if not await battle_gate(m, bot, b):
        return
    if not await db.exec_rc(
        "INSERT INTO votes(battle_id,user_id,choice) VALUES(?,?,?) ON CONFLICT(battle_id,user_id) DO NOTHING",
        (bid, m.from_user.id, idx),
    ):
        return await m.answer("❗ Siz allaqachon ovoz bergansiz. Har kim faqat <b>1 ta</b> ovoz bera oladi.", reply_markup=menu)
    await db.execute("UPDATE battle_options SET votes=votes+1 WHERE battle_id=? AND idx=?", (bid, idx))
    opt = await db.fetchone("SELECT * FROM battle_options WHERE battle_id=? AND idx=?", (bid, idx))
    _dirty.add(bid)
    await m.answer(f"✅ <b>Ovozingiz qabul qilindi!</b>\n\n👤 {h.esc(opt['name'])}\n📦 Hozirgi ovozlar: <b>{opt['votes']}</b>",
                   reply_markup=menu)


async def join_link(m: Message, bot: Bot, bid: int):
    menu = await h.menu_for(m.from_user.id)
    b = await db.fetchone("SELECT * FROM battles WHERE id=?", (bid,))
    if not b or b["status"] != "active" or b["ends_at"] <= time.time():
        return await m.answer("🏁 Bu batl yakunlangan.", reply_markup=menu)
    if not await battle_gate(m, bot, b):
        return
    u = m.from_user
    name = f"@{u.username}" if u.username else u.full_name[:30]
    async with _get_battle_lock(bid):
        if await db.fetchone("SELECT 1 FROM battle_options WHERE battle_id=? AND owner_id=?", (bid, u.id)):
            return await m.answer("✅ Siz allaqachon batlda qatnashyapsiz.", reply_markup=menu)
        cnt = await db.fetchone("SELECT COUNT(*) c, COALESCE(MAX(idx),0) mx FROM battle_options WHERE battle_id=?", (bid,))
        if cnt["c"] >= (b["max_part"] or MAX_OPTIONS):
            return await m.answer("❗ Ishtirokchilar soni to'lgan.", reply_markup=menu)
        await db.execute(
            "INSERT INTO battle_options(battle_id,idx,name,owner_id) VALUES(?,?,?,?)",
            (bid, cnt["mx"] + 1, name, u.id),
        )
    _dirty.add(bid)
    await m.answer(f"✅ <b>Siz batlga qo'shildingiz!</b>\n\n👤 {h.esc(name)}\nDo'stlaringizdan ovoz so'rang 📦", reply_markup=menu)


@router.callback_query(F.data.startswith("br:"))
async def results(cb: CallbackQuery):
    b = await db.fetchone("SELECT * FROM battles WHERE id=?", (int(cb.data.split(":")[1]),))
    if not b:
        return await cb.answer("Batl topilmadi.", show_alert=True)
    opts = await get_opts(b["id"])
    lines = [f"{i}. {o['name']} — {o['votes']} 📦" for i, o in enumerate(opts[:7], 1)] or ["Hali ishtirokchi yo'q."]
    tail = f"\n⏳ {h.fmt_ts(b['ends_at'])}" if b["status"] == "active" else "\n🏁 Yakunlangan"
    await cb.answer(("📊 Natijalar\n" + "\n".join(lines) + tail)[:200], show_alert=True)


async def finish_battle(bot: Bot, b):
    if not await db.exec_rc("UPDATE battles SET status='done' WHERE id=? AND status='active'", (b["id"],)):
        return
    b = await db.fetchone("SELECT * FROM battles WHERE id=?", (b["id"],))
    opts = await get_opts(b["id"])
    top = opts[0]["votes"] if opts else 0
    winners = [o["name"] for o in opts if o["votes"] == top]
    if top == 0:
        res = "😔 Ovoz berilmadi."
    elif len(winners) > 1:
        res = "🤝 <b>Durang:</b> " + ", ".join(h.esc(w) for w in winners)
    else:
        res = f"🏆 <b>G'olib: {h.esc(winners[0])}</b> ({top} 📦)"
    rank = "\n".join(f"{h.medal(i)} {h.esc(o['name'])} — {o['votes']} 📦" for i, o in enumerate(opts[:10]))
    try:
        await bot.edit_message_text(battle_text(b, opts) + f"\n\n{rank}\n\n{res}", chat_id=b["chat_id"],
                                    message_id=b["message_id"])
    except Exception:
        pass
    try:
        await bot.send_message(b["chat_id"], f"🏁 <b>Batl yakunlandi!</b>\n\n{res}", reply_to_message_id=b["message_id"])
    except Exception:
        pass
    if b["creator"]:
        try:
            await bot.send_message(b["creator"], f"🏁 Batl yakunlandi.\n\n{rank}\n\n{res}")
        except Exception:
            pass


@router.callback_query(F.data == "b_new")
async def b_new(cb: CallbackQuery, state: FSMContext):
    await state.clear()
    await state.set_state(NewBattle.channel)
    await cb.message.answer(CH_PROMPT, reply_markup=kb.cancel_kb())
    await cb.answer()


@router.message(NewBattle.channel, F.text)
async def b_channel(m: Message, state: FSMContext, bot: Bot):
    chat, err = await validate_channel(bot, m.from_user.id, m.text)
    if err:
        return await m.answer(err, reply_markup=kb.cancel_kb())
    await state.update_data(chat_id=chat.id, ctitle=chat.title)
    await state.set_state(NewBattle.title)
    await m.answer(f"✅ Kanal: <b>{h.esc(chat.title)}</b>\n\n📝 Batl <b>sarlavhasini</b> yuboring.\n"
                   "Masalan: <code>XAYRULLAYEV CMBK !</code>\n\nO'tkazib yuborish uchun <code>0</code>.", reply_markup=kb.cancel_kb())


@router.message(NewBattle.title, F.text)
async def b_title(m: Message, state: FSMContext):
    d = await state.get_data()
    t = m.text.strip()
    await state.update_data(title=h.esc(f"{d['ctitle'].upper()} !") if t == "0" else m.html_text)
    await state.set_state(NewBattle.body)
    await m.answer("✍️ Endi <b>post matnini</b> o'zingiz yozing — sarlavhadan keyin chiqadigan butun matn "
                   "(emoji, <b>qalin</b>, <i>kursiv</i> ham bo'ladi).\n"
                   "Ishtirokchilar sonini ko'rsatish uchun matnga <code>{soni}</code> deb yozing.\n\n"
                   "Masalan:\n<code>🔥 YANGI BATL! 🔥\n📊 Ishtirokchilar: {soni} ta\n👇 Ovoz berish uchun ustiga bosing!</code>\n\n"
                   "Standart matn uchun — <code>0</code>.", reply_markup=kb.cancel_kb())


@router.message(NewBattle.body, F.text)
async def b_body(m: Message, state: FSMContext):
    await state.update_data(body=None if m.text.strip() == "0" else m.html_text)
    await state.set_state(NewBattle.names)
    await m.answer("👥 Ishtirokchilarni oldindan qo'shmoqchi bo'lsangiz, yuboring (har birini yangi qatordan yoki vergul bilan, "
                   f"{MAX_OPTIONS} tagacha):\n<code>@ali\n@vali</code>\n\n"
                   "Ishtirokchilar o'zlari «🏆 Konkursga Qo'shilish» tugmasi orqali qo'shilishi uchun — <code>0</code> yuboring.",
                   reply_markup=kb.cancel_kb())


@router.message(NewBattle.names, F.text)
async def b_names(m: Message, state: FSMContext):
    names = [] if m.text.strip() == "0" else parse_names(m.text)
    await state.update_data(names=names)
    await state.set_state(NewBattle.max_part)
    await m.answer(f"👥 Maksimal ishtirokchilar soni? (2–{MAX_OPTIONS}):", reply_markup=kb.cancel_kb())


@router.message(NewBattle.max_part, F.text)
async def b_max(m: Message, state: FSMContext):
    d = await state.get_data()
    if not m.text.strip().isdigit() or not max(2, len(d["names"])) <= int(m.text) <= MAX_OPTIONS:
        return await m.answer(f"❗ {max(2, len(d['names']))} dan {MAX_OPTIONS} gacha son yuboring.")
    await state.update_data(max_part=int(m.text))
    await state.set_state(NewBattle.hours)
    await m.answer("⏳ Batl necha soat davom etadi? (1–720):", reply_markup=kb.cancel_kb())


@router.message(NewBattle.hours, F.text)
async def b_hours(m: Message, state: FSMContext, bot: Bot):
    if not m.text.strip().isdigit() or not 1 <= int(m.text) <= 720:
        return await m.answer("❗ 1 dan 720 gacha son yuboring.")
    d = await state.get_data()
    await state.clear()
    try:
        await post_battle(bot, d["chat_id"], d["title"], d["names"], int(m.text), d["max_part"], m.from_user.id, d.get("body"))
    except Exception as e:
        return await m.answer(f"❌ Kanalga yuborib bo'lmadi: {e}", reply_markup=await to_main(m))
    await m.answer("✅ <b>Batl kanalga joylandi!</b>", reply_markup=await to_main(m))


# ================= CONTEST =================
async def required_channels(c):
    main = await db.fetchone("SELECT * FROM bot_channels WHERE chat_id=?", (c["chat_id"],))
    out = []
    if main:
        out.append({"id": main["chat_id"], "title": main["title"], "username": main["username"]})
    out += json.loads(c["req"] or "[]")
    return out


def chan_line(ch):
    return f"• @{ch['username']}" if ch.get("username") else f"• {h.esc(ch['title'])}"


async def contest_text(c):
    chans = "\n".join(chan_line(ch) for ch in await required_channels(c))
    st = "\n\n🏁 <b>Konkurs yakunlandi</b>" if c["status"] != "active" else ""
    return (f"🎉 <b>{h.esc(c['title'])}</b> 🎉\n\n🏆 <b>Sovrin:</b> {h.esc(c['prize'])}\n"
            f"👥 <b>Maksimal ishtirokchilar:</b> {c['max_part']}\n🏅 <b>G'oliblar soni:</b> {c['winners']}\n\n"
            f"📣 <b>Ishtirok etish uchun quyidagi kanallarga obuna bo'ling:</b>\n{chans}\n\n"
            f"👇 Obuna bo'lgach, pastdagi tugmani bosing!{st}")


def contest_kb(c):
    return kb.markup([[kb.ib(f"✅ Ishtirok etish ({c['participants']}/{c['max_part']})",
                             cb=f"cj:{c['id']}", style=kb.SUCCESS)]])


@router.callback_query(F.data == "c_new")
async def c_new(cb: CallbackQuery, state: FSMContext):
    await state.clear()
    await state.set_state(NewContest.channel)
    await cb.message.answer("🎉 <b>Yangi konkurs yaratish</b>\n\n1️⃣ Konkurs qaysi kanalda o'tkaziladi?\n"
                            "Kanal username'ini kiriting (masalan: <code>@mychannel</code>).\n\n"
                            "⚠️ Bot o'sha kanalda admin bo'lishi shart.", reply_markup=kb.cancel_kb())
    await cb.answer()


@router.message(NewContest.channel, F.text)
async def c_channel(m: Message, state: FSMContext, bot: Bot):
    chat, err = await validate_channel(bot, m.from_user.id, m.text)
    if err:
        return await m.answer(err, reply_markup=kb.cancel_kb())
    await state.update_data(chat_id=chat.id, cname=f"@{chat.username}" if chat.username else chat.title)
    await state.set_state(NewContest.title)
    await m.answer("2️⃣ Konkurs <b>nomini</b> kiriting (emoji ham mumkin).\nMasalan: <code>TOP 1 GIFT 🧸💝</code>",
                   reply_markup=kb.cancel_kb())


@router.message(NewContest.title, F.text)
async def c_title(m: Message, state: FSMContext):
    await state.update_data(title=m.text.strip())
    await state.set_state(NewContest.prize)
    await m.answer("3️⃣ <b>Sovrin</b> nima?\nMasalan: <code>GIFT 🧸💝</code>", reply_markup=kb.cancel_kb())


@router.message(NewContest.prize, F.text)
async def c_prize(m: Message, state: FSMContext):
    await state.update_data(prize=m.text.strip())
    await state.set_state(NewContest.extra)
    await m.answer("4️⃣ <b>Majburiy kanallar.</b> Kanalingizdan tashqari qo'shimcha majburiy kanallar bo'lsa, @username "
                   "larini yuboring (bir nechta bo'lsa bo'sh joy bilan). Bot ularda ham admin bo'lishi kerak.\n\n"
                   "Kerak bo'lmasa — <code>0</code> yuboring.", reply_markup=kb.cancel_kb())


@router.message(NewContest.extra, F.text)
async def c_extra(m: Message, state: FSMContext, bot: Bot):
    extra, errs = [], []
    if m.text.strip() != "0":
        for raw in re.split(r"[\s,]+", m.text.strip()):
            if not raw:
                continue
            try:
                chat = await bot.get_chat(parse_chat(raw))
                bm = await bot.get_chat_member(chat.id, bot.id)
                if bm.status not in ("administrator", "creator") or not chat.username:
                    raise ValueError
                extra.append({"id": chat.id, "title": chat.title, "username": chat.username})
            except Exception:
                errs.append(raw)
    if errs:
        return await m.answer("❌ Bu kanallar topilmadi yoki bot admin emas / kanal ochiq (@username li) emas:\n"
                              + "\n".join(errs) + "\n\nTuzatib qayta yuboring yoki <code>0</code>.",
                              reply_markup=kb.cancel_kb())
    await state.update_data(extra=extra)
    await state.set_state(NewContest.max_part)
    await m.answer("5️⃣ <b>Maksimal ishtirokchilar</b> sonini kiriting.\nShuncha odam qatnashgach konkurs avtomatik "
                   "tugaydi va g'oliblar tasodifiy tanlanadi.\nMasalan: <code>10000</code>", reply_markup=kb.cancel_kb())


@router.message(NewContest.max_part, F.text)
async def c_max(m: Message, state: FSMContext):
    if not m.text.strip().isdigit() or not 2 <= int(m.text) <= 100000:
        return await m.answer("❗ 2 dan 100000 gacha son yuboring.")
    await state.update_data(max_part=int(m.text))
    await state.set_state(NewContest.winners)
    await m.answer("6️⃣ <b>G'oliblar sonini</b> kiriting.\nMasalan: <code>4</code>", reply_markup=kb.cancel_kb())


@router.message(NewContest.winners, F.text)
async def c_winners(m: Message, state: FSMContext):
    d = await state.get_data()
    if not m.text.strip().isdigit() or not 1 <= int(m.text) <= min(50, d["max_part"]):
        return await m.answer(f"❗ 1 dan {min(50, d['max_part'])} gacha son yuboring.")
    await state.update_data(winners=int(m.text))
    await state.set_state(NewContest.confirm)
    chans = [d["cname"]] + [f"@{e['username']}" for e in d["extra"]]
    await m.answer(
        "📋 <b>KONKURS MA'LUMOTLARI:</b>\n\n"
        f"📣 Kanal: {h.esc(d['cname'])}\n🎉 Nomi: {h.esc(d['title'])}\n🏆 Sovrin: {h.esc(d['prize'])}\n"
        f"👥 Maks. ishtirokchilar: {d['max_part']}\n🏅 G'oliblar: {int(m.text)}\n\n"
        "📣 Majburiy kanallar:\n" + "\n".join(f"• {h.esc(c)}" for c in chans) + "\n\nTasdiqlaysizmi?",
        reply_markup=kb.markup([[kb.ib("✅ Tasdiqlash", cb="c_ok", style=kb.SUCCESS),
                                 kb.ib("❌ Bekor", cb="cancel", style=kb.DANGER)]]))


@router.callback_query(NewContest.confirm, F.data == "c_ok")
async def c_ok(cb: CallbackQuery, state: FSMContext, bot: Bot):
    d = await state.get_data()
    await state.clear()
    cid = await db.execute(
        "INSERT INTO contests(chat_id,title,prize,winners,ends_at,creator,max_part,req) VALUES(?,?,?,?,?,?,?,?)",
        (d["chat_id"], d["title"], d["prize"], d["winners"], 0, cb.from_user.id, d["max_part"], json.dumps(d["extra"])))
    c = await db.fetchone("SELECT * FROM contests WHERE id=?", (cid,))
    menu = await h.menu_for(cb.from_user.id)
    try:
        msg = await bot.send_message(d["chat_id"], await contest_text(c), reply_markup=contest_kb(c))
    except Exception as e:
        await db.execute("DELETE FROM contests WHERE id=?", (cid,))
        await h.safe_edit(cb.message, f"❌ Kanalga yuborib bo'lmadi: {e}")
        return await cb.answer()
    await db.execute("UPDATE contests SET message_id=? WHERE id=?", (msg.message_id, cid))
    await h.safe_edit(cb.message, "✅ <b>Tasdiqlandi! Konkurs kanalga joylandi.</b>")
    await cb.message.answer(f"🎛 Konkurs #{cid} — {d['max_part']} kishi to'lganda avtomatik yakunlanadi.\n"
                            "Xohlasangiz hozir ham yakunlashingiz mumkin:", reply_markup=menu)
    await cb.message.answer("👇", reply_markup=kb.markup([[kb.ib("🏁 Hozir yakunlash va g'olib tanlash", cb=f"cf:{cid}", style=kb.DANGER)]]))
    await cb.answer()


@router.callback_query(F.data.startswith("cj:"))
async def join(cb: CallbackQuery, bot: Bot):
    c = await db.fetchone("SELECT * FROM contests WHERE id=?", (int(cb.data.split(":")[1]),))
    if not c or c["status"] != "active":
        return await cb.answer("🏁 Konkurs yakunlangan.", show_alert=True)
    if c["participants"] >= c["max_part"]:
        return await cb.answer("❗ Ishtirokchilar soni to'lgan.", show_alert=True)
    req_chans = await required_channels(c)

    async def check_ch(ch):
        try:
            mem = await bot.get_chat_member(ch["id"], cb.from_user.id)
            ok = mem.status in MEMBER or (mem.status == "restricted" and getattr(mem, "is_member", False))
        except Exception:
            ok = True
        return None if ok else (f"@{ch['username']}" if ch.get("username") else ch["title"])

    miss = [r for r in await asyncio.gather(*(check_ch(ch) for ch in req_chans)) if r]
    if miss:
        return await cb.answer("❌ Avval quyidagi kanallarga obuna bo'ling:\n" + "\n".join(miss), show_alert=True)
    if not await db.exec_rc(
        "INSERT INTO participants(contest_id,user_id) VALUES(?,?) ON CONFLICT(contest_id,user_id) DO NOTHING",
        (c["id"], cb.from_user.id),
    ):
        return await cb.answer("✅ Siz allaqachon qatnashyapsiz.", show_alert=True)
    await db.execute("UPDATE contests SET participants=participants+1 WHERE id=?", (c["id"],))
    c = await db.fetchone("SELECT * FROM contests WHERE id=?", (c["id"],))
    await cb.answer("✅ Siz konkursda qatnashyapsiz! Omad!", show_alert=True)
    if c["participants"] >= c["max_part"]:
        await finish_contest(bot, c)
        return
    try:
        await bot.edit_message_reply_markup(chat_id=c["chat_id"], message_id=c["message_id"], reply_markup=contest_kb(c))
    except (TelegramBadRequest, TelegramRetryAfter):
        pass


async def finish_contest(bot: Bot, c):
    if not await db.exec_rc("UPDATE contests SET status='done' WHERE id=? AND status='active'", (c["id"],)):
        return
    c = await db.fetchone("SELECT * FROM contests WHERE id=?", (c["id"],))
    ids = [r["user_id"] for r in await db.fetchall("SELECT user_id FROM participants WHERE contest_id=?", (c["id"],))]
    win = rnd.sample(ids, min(len(ids), c["winners"]))
    lines = []
    for i, uid in enumerate(win, 1):
        u = await db.get_user(uid)
        lines.append(f"{i}. {h.user_link(uid, u['full_name'] if u else 'Foydalanuvchi')}"
                     f"{' (@' + u['username'] + ')' if u and u['username'] else ''}")
    res = ("🏆 <b>G'oliblar (tasodifiy tanlandi):</b>\n" + "\n".join(lines)) if lines else "😔 Qatnashchilar bo'lmadi."
    try:
        await bot.edit_message_text(await contest_text(c) + f"\n\n👥 Qatnashchilar: {c['participants']}\n\n{res}",
                                    chat_id=c["chat_id"], message_id=c["message_id"])
    except Exception:
        pass
    try:
        await bot.send_message(c["chat_id"], f"🎉 <b>{h.esc(c['title'])}</b> yakunlandi!\n\n{res}\n\nTabriklaymiz! 🥳",
                               reply_to_message_id=c["message_id"])
    except Exception:
        pass
    for uid in win:
        try:
            await bot.send_message(uid, f"🎉 <b>Tabriklaymiz!</b> Siz «{h.esc(c['title'])}» konkursida g'olib bo'ldingiz!\n"
                                        f"🏆 Sovrin: {h.esc(c['prize'])}")
        except Exception:
            pass
    try:
        await bot.send_message(c["creator"], f"🏁 Konkurs #{c['id']} yakunlandi.\n\n{res}")
    except Exception:
        pass


@router.callback_query(F.data.startswith("cf:"))
async def force_finish(cb: CallbackQuery, bot: Bot):
    c = await db.fetchone("SELECT * FROM contests WHERE id=?", (int(cb.data.split(":")[1]),))
    if not c or (cb.from_user.id != c["creator"] and not await h.is_admin(cb.from_user.id)):
        return await cb.answer("❗ Ruxsat yo'q.", show_alert=True)
    if c["status"] != "active":
        return await cb.answer("Konkurs allaqachon yakunlangan.", show_alert=True)
    await finish_contest(bot, c)
    await cb.answer("🏁 Yakunlandi!")
    await h.safe_edit(cb.message, "🏁 Konkurs yakunlandi.")


async def scheduler(bot: Bot):
    while True:
        try:
            now = int(time.time())
            for b in await db.fetchall("SELECT * FROM battles WHERE status='active' AND ends_at<=?", (now,)):
                await finish_battle(bot, b)
        except Exception:
            logging.exception("scheduler error")
        await asyncio.sleep(20)


# ================= BATTLE TIME CONTROL =================
def fmt_left(ends_at: int) -> str:
    diff = max(0, int(ends_at - time.time()))
    if diff == 0:
        return "Yakunlangan"
    d, rem = divmod(diff, 86400)
    hr, rem = divmod(rem, 3600)
    mn = rem // 60
    if d > 0:
        return f"{d} kun {hr} soat"
    if hr > 0:
        return f"{hr} soat {mn} daq"
    return f"{max(1, mn)} daqiqa"


async def battle_time_list_view(uid: int):
    is_adm = await h.is_admin(uid)
    now = int(time.time())
    if is_adm:
        rows = await db.fetchall(
            "SELECT * FROM battles WHERE status='active' AND ends_at>? ORDER BY ends_at ASC LIMIT 20",
            (now,),
        )
    else:
        rows = await db.fetchall(
            "SELECT * FROM battles WHERE status='active' AND ends_at>? AND creator=? ORDER BY ends_at ASC LIMIT 20",
            (now, uid),
        )
    if not rows:
        return (
            "⏳ <b>Batl vaqtini nazorat qilish</b>\n\nHozircha boshqarish mumkin bo'lgan faol batllar yo'q.",
            kb.markup([[kb.ib("⚔️ Yangi Batl yaratish", cb="b_new", style=kb.SUCCESS)]]),
        )
    btns = []
    lines = ["⏳ <b>Faol batllar vaqti</b>\n\nQaysi batl vaqtini o'zgartirmoqchisiz? 👇\n"]
    for b in rows:
        clean_title = re.sub(r"<[^>]+>", "", b["title"] or f"Batl #{b['id']}")[:32]
        left = fmt_left(b["ends_at"])
        lines.append(f"• <b>#{b['id']} {h.esc(clean_title)}</b> — ⏳ {left} ({h.fmt_ts(b['ends_at'])})")
        btns.append([kb.ib(f"⏳ #{b['id']} {clean_title[:20]} ({left})", cb=f"bt:{b['id']}", style=kb.PRIMARY)])
    return "\n".join(lines), kb.markup(btns)


async def battle_time_card_view(bid: int):
    b = await db.fetchone("SELECT * FROM battles WHERE id=?", (bid,))
    if not b or b["status"] != "active":
        return None, None
    clean_title = re.sub(r"<[^>]+>", "", b["title"] or f"Batl #{bid}")
    text = (
        f"⏳ <b>Batl vaqti nazorati #{bid}</b>\n\n"
        f"🎙 <b>Batl:</b> {h.esc(clean_title)}\n"
        f"📅 <b>Tugash vaqti:</b> {h.fmt_ts(b['ends_at'])}\n"
        f"⏱ <b>Qolgan vaqt:</b> {fmt_left(b['ends_at'])}\n\n"
        "Vaqt qo'shish, qisqartirish yoki yakunlash uchun tugmalardan foydalaning 👇"
    )
    mk = kb.markup([
        [kb.ib("➕ +1 soat", cb=f"bt_adj:{bid}:3600", style=kb.SUCCESS),
         kb.ib("➕ +6 soat", cb=f"bt_adj:{bid}:21600", style=kb.SUCCESS),
         kb.ib("➕ +24 soat", cb=f"bt_adj:{bid}:86400", style=kb.SUCCESS)],
        [kb.ib("➖ -1 soat", cb=f"bt_adj:{bid}:-3600", style=kb.DANGER),
         kb.ib("➖ -6 soat", cb=f"bt_adj:{bid}:-21600", style=kb.DANGER)],
        [kb.ib("✏️ Aniq soat kiritish", cb=f"bt_set:{bid}", style=kb.PRIMARY),
         kb.ib("🏁 Hozir yakunlash", cb=f"bt_fin:{bid}", style=kb.DANGER)],
        [kb.ib("🔄 Yangilash", cb=f"bt:{bid}"), kb.ib("⬅️ Ro'yxat", cb="bt_list")],
    ])
    return text, mk


async def _can_manage_battle(uid: int, b) -> bool:
    return bool(b) and (b["creator"] == uid or await h.is_admin(uid))


@router.message(F.text.in_(kb.both(kb.BTN_BTIME)))
async def btime_menu_btn(m: Message, state: FSMContext):
    await state.clear()
    text, mk = await battle_time_list_view(m.from_user.id)
    await m.answer(text, reply_markup=mk)


@router.callback_query(F.data == "bt_list")
async def btime_list_cb(cb: CallbackQuery, state: FSMContext):
    await state.clear()
    text, mk = await battle_time_list_view(cb.from_user.id)
    await h.safe_edit(cb.message, text, mk)
    await cb.answer()


@router.callback_query(F.data.startswith("bt:"))
async def btime_card_cb(cb: CallbackQuery, state: FSMContext):
    await state.clear()
    bid = int(cb.data.split(":")[1])
    b = await db.fetchone("SELECT * FROM battles WHERE id=?", (bid,))
    if not await _can_manage_battle(cb.from_user.id, b):
        return await cb.answer("❗ Ruxsat yo'q.", show_alert=True)
    text, mk = await battle_time_card_view(bid)
    if not text:
        return await cb.answer("🏁 Bu batl allaqachon yakunlangan.", show_alert=True)
    await h.safe_edit(cb.message, text, mk)
    await cb.answer()


@router.callback_query(F.data.startswith("bt_adj:"))
async def btime_adj_cb(cb: CallbackQuery, bot: Bot):
    _, bid_s, delta_s = cb.data.split(":")
    bid, delta = int(bid_s), int(delta_s)
    b = await db.fetchone("SELECT * FROM battles WHERE id=?", (bid,))
    if not b or b["status"] != "active":
        return await cb.answer("🏁 Bu batl yakunlangan.", show_alert=True)
    if not await _can_manage_battle(cb.from_user.id, b):
        return await cb.answer("❗ Ruxsat yo'q.", show_alert=True)
    now = int(time.time())
    new_end = max(now + 60, int(b["ends_at"]) + delta)
    await db.execute("UPDATE battles SET ends_at=? WHERE id=?", (new_end, bid))
    _dirty.add(bid)
    text, mk = await battle_time_card_view(bid)
    await h.safe_edit(cb.message, text, mk)
    await cb.answer(f"✅ Yangi tugash vaqti: {h.fmt_ts(new_end)}")


@router.callback_query(F.data.startswith("bt_set:"))
async def btime_set_prompt(cb: CallbackQuery, state: FSMContext):
    bid = int(cb.data.split(":")[1])
    b = await db.fetchone("SELECT * FROM battles WHERE id=?", (bid,))
    if not b or b["status"] != "active":
        return await cb.answer("🏁 Bu batl yakunlangan.", show_alert=True)
    if not await _can_manage_battle(cb.from_user.id, b):
        return await cb.answer("❗ Ruxsat yo'q.", show_alert=True)
    await state.set_state(EditBattleTime.hours)
    await state.update_data(bid=bid)
    await cb.message.answer(
        f"⏳ Batl #{bid} hozirdan boshlab necha soatdan keyin tugasin?\n"
        "Masalan: <code>12</code> (12 soat) yoki <code>0.5</code> (30 daqiqa), <code>0.1</code> (6 daqiqa):",
        reply_markup=kb.cancel_kb(),
    )
    await cb.answer()


@router.message(EditBattleTime.hours, F.text)
async def btime_set_value(m: Message, state: FSMContext):
    raw = m.text.replace(",", ".").strip()
    try:
        hrs = float(raw)
    except ValueError:
        return await m.answer("❗ Masalan <code>12</code> yoki <code>0.5</code> ko'rinishida son kiriting.", reply_markup=kb.cancel_kb())
    if not 0.02 <= hrs <= 720:
        return await m.answer("❗ 0.02 dan 720 soatgacha kiriting.", reply_markup=kb.cancel_kb())
    d = await state.get_data()
    bid = d["bid"]
    await state.clear()
    b = await db.fetchone("SELECT * FROM battles WHERE id=?", (bid,))
    if not b or b["status"] != "active" or not await _can_manage_battle(m.from_user.id, b):
        return await m.answer("❗ Batl topilmadi yoki yakunlangan.", reply_markup=await h.menu_for(m.from_user.id))
    new_end = int(time.time() + hrs * 3600)
    await db.execute("UPDATE battles SET ends_at=? WHERE id=?", (new_end, bid))
    _dirty.add(bid)
    text, mk = await battle_time_card_view(bid)
    await m.answer(f"✅ Batl #{bid} vaqti yangilandi!\n\n{text}", reply_markup=mk)


@router.callback_query(F.data.startswith("bt_fin:"))
async def btime_finish_cb(cb: CallbackQuery, bot: Bot):
    bid = int(cb.data.split(":")[1])
    b = await db.fetchone("SELECT * FROM battles WHERE id=?", (bid,))
    if not b or b["status"] != "active":
        return await cb.answer("🏁 Batl allaqachon yakunlangan.", show_alert=True)
    if not await _can_manage_battle(cb.from_user.id, b):
        return await cb.answer("❗ Ruxsat yo'q.", show_alert=True)
    await finish_battle(bot, b)
    await h.safe_edit(cb.message, f"🏁 Batl #{bid} yakunlandi va g'olib e'lon qilindi.")
    await cb.answer("🏁 Yakunlandi!")
