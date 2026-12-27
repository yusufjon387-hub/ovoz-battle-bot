import asyncio
import time

from aiogram import Router, F, Bot
from aiogram.exceptions import TelegramForbiddenError, TelegramRetryAfter, TelegramBadRequest
from aiogram.filters import BaseFilter, Command, StateFilter
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import Message, CallbackQuery

import config
import db
import gifts_catalog as gc
import kb
import helpers as h
from handlers import contests

router = Router()


class IsAdmin(BaseFilter):
    async def __call__(self, event) -> bool:
        return bool(event.from_user) and await h.is_admin(event.from_user.id)


router.message.filter(IsAdmin())
router.callback_query.filter(IsAdmin())


class Adm(StatesGroup):
    input = State()


SETTINGS = {
    "ref_reward": "⭐ Har bir do'st uchun Stars",
    "min_withdraw": "💳 Minimal yechib olish",
    "battle_hours": "⏳ Batl davomiyligi (soat)",
}


def close_row():
    return [kb.ib("✖️ Yopish", cb="adm_close")]


def cancel_mk():
    return kb.markup([[kb.ib("❌ Bekor qilish", cb="cancel", style=kb.DANGER)]])


async def prompt(m: Message, state: FSMContext, action: str, text: str):
    await state.set_state(Adm.input)
    await state.update_data(action=action)
    await m.answer(text, reply_markup=cancel_mk())


# ---------- asosiy menyu ----------
@router.message(Command("admin"))
@router.message(F.text.in_(kb.both(kb.BTN_ADMIN)))
async def admin_home(m: Message, state: FSMContext):
    await state.clear()
    await m.answer("🛠 <b>Admin panel</b>\n\nKerakli bo'limni tanlang 👇", reply_markup=kb.admin_menu())


@router.message(Command("emojiid"))
async def emojiid_help(m: Message):
    await m.answer("✨ Premium emoji ID sini olish uchun menga shu yerga premium emoji(lar) yuboring — "
                   "ID va tayyor JSON qaytaraman.")


def has_custom(m: Message) -> bool:
    return any(e.type == "custom_emoji" for e in (m.entities or []))


@router.message(StateFilter(None), has_custom)
async def emojiid(m: Message):
    lines = []
    for e in m.entities:
        if e.type == "custom_emoji":
            lines.append(f'"{e.extract_from(m.text)}": "{e.custom_emoji_id}"')
    await m.answer("✨ <b>Premium emoji ID lar:</b>\n\n<code>" + ",\n".join(lines) + "</code>\n\n"
                   "Buni <code>emoji.json</code> ga qo'ying (chap tomondagi oddiy emoji o'rniga shu premium emoji chiqadi).")


@router.message(F.text.in_(kb.both(kb.A_HOME)))
async def to_home(m: Message, state: FSMContext):
    await state.clear()
    await m.answer("🏠 Asosiy menyu", reply_markup=await h.menu_for(m.from_user.id))


@router.callback_query(F.data == "adm_close")
async def close(cb: CallbackQuery, state: FSMContext):
    await state.clear()
    try:
        await cb.message.delete()
    except Exception:
        pass
    await cb.answer()


# ---------- statistika ----------
@router.message(F.text.in_(kb.both(kb.A_STATS)))
async def stats(m: Message, state: FSMContext):
    await state.clear()
    q = db.fetchone
    day = int(time.time()) - 86400
    users = (await q("SELECT COUNT(*) c FROM users"))["c"]
    today = (await q("SELECT COUNT(*) c FROM users WHERE created_at>=?", (day,)))["c"]
    refs = (await q("SELECT COUNT(*) c FROM referral_log"))["c"]
    stars = (await q("SELECT COALESCE(SUM(stars),0) c FROM users"))["c"]
    som = (await q("SELECT COALESCE(SUM(som_balance),0) c FROM users"))["c"]
    paid = (await q("SELECT COALESCE(SUM(amount),0) c FROM withdrawals WHERE status='paid'"))["c"]
    pend = (await q("SELECT COUNT(*) c FROM withdrawals WHERE status='pending'"))["c"]
    tu_pend = (await q("SELECT COUNT(*) c FROM topups WHERE status='pending'"))["c"]
    g_pend = (await q("SELECT COUNT(*) c FROM gift_orders WHERE status='pending'"))["c"]
    g_del = (await q("SELECT COUNT(*) c FROM gift_orders WHERE status='delivered'"))["c"]
    s_pend = (await q("SELECT COUNT(*) c FROM shop_orders WHERE status='pending'"))["c"]
    auc_cnt = (await q("SELECT COUNT(*) c FROM auctions"))["c"]
    nft_cnt = (await q("SELECT COUNT(*) c FROM nft_battles"))["c"]
    bt = (await q("SELECT COUNT(*) c FROM battles"))["c"]
    ct = (await q("SELECT COUNT(*) c FROM contests"))["c"]
    await m.answer(f"📊 <b>Statistika</b>\n\n👥 Foydalanuvchilar: <b>{users}</b> (24 soatda: +{today})\n"
                   f"🔗 Takliflar: <b>{refs}</b>\n⭐ Balanslardagi Stars: <b>{stars}</b>\n"
                   f"💵 Balanslardagi So'm: <b>{gc.fmt_som(som)} so'm</b>\n"
                   f"✅ To'langan Stars: <b>{paid}</b>\n⏳ Kutilayotgan yechishlar: <b>{pend}</b>\n"
                   f"📥 Kutilayotgan to'ldirishlar: <b>{tu_pend}</b>\n"
                   f"🎁 Gift/Do'kon kutilmoqda: <b>{g_pend + s_pend}</b> (yuborilgan gift: {g_del})\n"
                   f"🔨 Auksionlar: <b>{auc_cnt}</b> | 👑 NFT Batllar: <b>{nft_cnt}</b>\n"
                   f"🎙 Batllar: <b>{bt}</b> | 🎉 Konkurslar: <b>{ct}</b>")


# ---------- majburiy kanallar ----------
async def ch_view():
    rows = await db.fetchall("SELECT * FROM channels")
    text = "📡 <b>Majburiy obuna kanallari</b>\n\n" + ("\n".join(
        f"• {h.esc(r['title'])} {('@' + r['username']) if r['username'] else ''}" for r in rows) or "Hozircha yo'q.")
    btns = [[kb.ib(f"❌ {r['title']}", cb=f"adm_chdel:{r['id']}", style=kb.DANGER)] for r in rows]
    btns.append([kb.ib("➕ Kanal qo'shish", cb="adm_chadd", style=kb.SUCCESS)])
    btns.append(close_row())
    return text, kb.markup(btns)


@router.message(F.text.in_(kb.both(kb.A_CH)))
async def ch_list(m: Message, state: FSMContext):
    await state.clear()
    text, mk = await ch_view()
    await m.answer(text, reply_markup=mk)


@router.callback_query(F.data == "adm_chadd")
async def ch_add(cb: CallbackQuery, state: FSMContext):
    await prompt(cb.message, state, "add_ch", "📡 Kanal @username yoki ID yuboring (yoki kanaldan xabar forward qiling).\n"
                 "⚠️ Bot kanalda admin bo'lishi shart.")
    await cb.answer()


@router.callback_query(F.data.startswith("adm_chdel:"))
async def ch_del(cb: CallbackQuery):
    await db.execute("DELETE FROM channels WHERE id=?", (int(cb.data.split(":")[1]),))
    h.invalidate_channels()
    text, mk = await ch_view()
    await h.safe_edit(cb.message, text, mk)
    await cb.answer("🗑 O'chirildi")


# ---------- adminlar ----------
async def adm_view():
    rows = await db.fetchall("SELECT user_id FROM admins")
    lines = [f"• <code>{i}</code> (asosiy)" for i in config.ADMIN_IDS] + [f"• <code>{r['user_id']}</code>" for r in rows]
    btns = [[kb.ib(f"❌ {r['user_id']}", cb=f"adm_addel:{r['user_id']}", style=kb.DANGER)] for r in rows]
    btns.append([kb.ib("➕ Admin qo'shish", cb="adm_addadd", style=kb.SUCCESS)])
    btns.append(close_row())
    return "👮 <b>Adminlar</b>\n\n" + "\n".join(lines), kb.markup(btns)


@router.message(F.text.in_(kb.both(kb.A_ADM)))
async def adm_list(m: Message, state: FSMContext):
    await state.clear()
    text, mk = await adm_view()
    await m.answer(text, reply_markup=mk)


@router.callback_query(F.data == "adm_addadd")
async def adm_add(cb: CallbackQuery, state: FSMContext):
    await prompt(cb.message, state, "add_admin", "👮 Yangi adminning Telegram ID raqamini yuboring:")
    await cb.answer()


@router.callback_query(F.data.startswith("adm_addel:"))
async def adm_del(cb: CallbackQuery):
    await db.execute("DELETE FROM admins WHERE user_id=?", (int(cb.data.split(":")[1]),))
    h.invalidate_admins()
    text, mk = await adm_view()
    await h.safe_edit(cb.message, text, mk)
    await cb.answer("🗑 O'chirildi")


# ---------- sozlamalar ----------
async def set_view():
    btns, lines = [], []
    for k, label in SETTINGS.items():
        lines.append(f"{label}: <b>{await db.get_setting(k)}</b>")
        btns.append([kb.ib(f"✏️ {label}", cb=f"adm_s:{k}")])
    btns.append(close_row())
    return "⚙️ <b>Sozlamalar</b>\n\n" + "\n".join(lines), kb.markup(btns)


@router.message(F.text.in_(kb.both(kb.A_SET)))
async def settings(m: Message, state: FSMContext):
    await state.clear()
    text, mk = await set_view()
    await m.answer(text, reply_markup=mk)


@router.callback_query(F.data.startswith("adm_s:"))
async def setting_edit(cb: CallbackQuery, state: FSMContext):
    key = cb.data.split(":")[1]
    await prompt(cb.message, state, f"set:{key}", f"✏️ <b>{SETTINGS[key]}</b> uchun yangi qiymat (son) yuboring:")
    await cb.answer()


# ---------- boshqa bo'limlar ----------
@router.message(F.text.in_(kb.both(kb.A_PAY)))
async def pay(m: Message, state: FSMContext):
    cur = (await db.get_setting("pay_channel")) or "o'rnatilmagan"
    await prompt(m, state, "pay_ch", f"💳 Hozirgi to'lov kanali: <b>{h.esc(cur)}</b>\n\nYangi @username ni yuboring:")


@router.message(F.text.in_(kb.both(kb.A_PAYCARD)))
async def paycard(m: Message, state: FSMContext):
    cur = (await db.get_setting("pay_card")) or "o'rnatilmagan"
    await prompt(m, state, "pay_card", f"💵 Hozirgi to'lov kartasi/rekviziti:\n<code>{h.esc(cur)}</code>\n\nYangi karta raqami va egasini yuboring:")


@router.message(F.text.in_(kb.both(kb.A_SOM)))
async def give_som(m: Message, state: FSMContext):
    await prompt(m, state, "som_add", "💰 Yuboring: <code>USER_ID SUMMA</code>\nMasalan: <code>123456789 25000</code>\nAyirish uchun manfiy yozing: <code>123456789 -5000</code>")


@router.message(F.text.in_(kb.both(kb.A_BTIME)))
async def admin_btime(m: Message, state: FSMContext):
    await state.clear()
    text, mk = await contests.battle_time_list_view(m.from_user.id)
    await m.answer(text, reply_markup=mk)


@router.message(F.text.in_(kb.both(kb.A_BOOST)))
async def boost(m: Message, state: FSMContext):
    await prompt(m, state, "boost", "⚡ Yuboring: <code>USER_ID STARS KUN</code>\nMasalan: <code>123456789 3 7</code> — "
                 "7 kun davomida har taklif uchun 3 Stars.\nBekor qilish uchun KUN = 0.")


@router.message(F.text.in_(kb.both(kb.A_BAN)))
async def ban(m: Message, state: FSMContext):
    await prompt(m, state, "ban", "🚫 Ban/Unban qilinadigan foydalanuvchi ID sini yuboring:")


@router.message(F.text.in_(kb.both(kb.A_BC)))
async def bc(m: Message, state: FSMContext):
    await prompt(m, state, "broadcast", "📢 Barcha foydalanuvchilarga yuboriladigan xabarni yuboring (matn, rasm, video — istalgani):")


@router.message(StateFilter(Adm.input))
async def process_input(m: Message, state: FSMContext, bot: Bot):
    d = await state.get_data()
    act = d.get("action")
    text = (m.text or "").strip()

    if act == "broadcast":
        await state.clear()
        users = [r["id"] for r in await db.fetchall("SELECT id FROM users WHERE banned=0")]
        await m.answer(f"📢 Yuborish boshlandi ({len(users)} ta)...")

        async def run():
            ok = blocked = deactivated = other = 0
            for uid in users:
                try:
                    await m.copy_to(uid)
                    ok += 1
                except TelegramRetryAfter as e:
                    await asyncio.sleep(e.retry_after + 0.5)
                    try:
                        await m.copy_to(uid)
                        ok += 1
                    except TelegramForbiddenError:
                        blocked += 1
                    except Exception:
                        other += 1
                except TelegramForbiddenError as e:
                    msg_low = str(e).lower()
                    if "deactivated" in msg_low:
                        deactivated += 1
                    else:
                        blocked += 1
                except TelegramBadRequest as e:
                    msg_low = str(e).lower()
                    if "chat not found" in msg_low or "user is deactivated" in msg_low:
                        deactivated += 1
                    else:
                        other += 1
                except Exception:
                    other += 1
                await asyncio.sleep(0.05)
            bad = blocked + deactivated + other
            try:
                await m.answer(
                    f"📢 <b>Xabar yuborish yakunlandi!</b>\n\n"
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
        return

    if act == "add_ch":
        chat = None
        origin = getattr(m, "forward_origin", None)
        if origin is not None and getattr(origin, "chat", None):
            chat = origin.chat
        else:
            raw = text
            if raw.startswith("https://t.me/"):
                raw = "@" + raw.rstrip("/").split("/")[-1]
            elif not raw.startswith("@") and not raw.lstrip("-").isdigit():
                raw = "@" + raw
            try:
                chat = await bot.get_chat(int(raw) if raw.lstrip("-").isdigit() else raw)
            except Exception:
                return await m.answer("❌ Kanal topilmadi. Qayta yuboring.", reply_markup=cancel_mk())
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
        await state.clear()
        t, mk = await ch_view()
        return await m.answer(f"✅ Kanal qo'shildi: <b>{h.esc(chat.title)}</b>\n\n{t}", reply_markup=mk)

    if act == "add_admin":
        if not text.isdigit():
            return await m.answer("❗ Faqat ID raqam yuboring.", reply_markup=cancel_mk())
        await db.execute("INSERT INTO admins(user_id) VALUES(?) ON CONFLICT(user_id) DO NOTHING", (int(text),))
        h.invalidate_admins()
        await state.clear()
        t, mk = await adm_view()
        return await m.answer(f"✅ Admin qo'shildi.\n\n{t}", reply_markup=mk)

    if act == "pay_ch":
        await db.set_setting("pay_channel", "@" + text.replace("https://t.me/", "").lstrip("@"))
        await state.clear()
        return await m.answer("✅ To'lov kanali yangilandi.")

    if act == "pay_card":
        await db.set_setting("pay_card", text)
        await state.clear()
        return await m.answer("✅ To'lov kartasi yangilandi.")

    if act == "som_add":
        p = text.split()
        if len(p) != 2 or not p[0].isdigit() or not p[1].lstrip("-").isdigit():
            return await m.answer("❗ Format: <code>USER_ID SUMMA</code>", reply_markup=cancel_mk())
        uid, amt = int(p[0]), int(p[1])
        u = await db.get_user(uid)
        if not u:
            return await m.answer("❌ Bunday foydalanuvchi bazada yo'q.", reply_markup=cancel_mk())
        new_bal = max(0, int(u["som_balance"]) + amt)
        await db.execute("UPDATE users SET som_balance=? WHERE id=?", (new_bal, uid))
        await state.clear()
        try:
            if amt >= 0:
                await bot.send_message(uid, f"💵 <b>Hisobingiz to'ldirildi!</b>\n\n➕ +{gc.fmt_som(amt)} so'm\n💰 Joriy balans: <b>{gc.fmt_som(new_bal)} so'm</b>")
            else:
                await bot.send_message(uid, f"💵 <b>Hisobingiz yangilandi.</b>\n\n💰 Joriy balans: <b>{gc.fmt_som(new_bal)} so'm</b>")
        except Exception:
            pass
        return await m.answer(f"✅ Yangi balans: <b>{gc.fmt_som(new_bal)} so'm</b>.")

    if act and act.startswith("set:"):
        if not text.isdigit() or int(text) < 1:
            return await m.answer("❗ Musbat son yuboring.", reply_markup=cancel_mk())
        await db.set_setting(act.split(":")[1], int(text))
        await state.clear()
        t, mk = await set_view()
        return await m.answer(f"✅ Saqlandi.\n\n{t}", reply_markup=mk)

    if act == "boost":
        p = text.split()
        if len(p) != 3 or not all(x.isdigit() for x in p):
            return await m.answer("❗ Format: <code>USER_ID STARS KUN</code>", reply_markup=cancel_mk())
        uid, val, days = map(int, p)
        if not await db.get_user(uid):
            return await m.answer("❌ Bunday foydalanuvchi bazada yo'q.", reply_markup=cancel_mk())
        until = int(time.time() + days * 86400) if days else 0
        await db.execute("UPDATE users SET boost_value=?, boost_until=? WHERE id=?", (val if days else 0, until, uid))
        await state.clear()
        if days:
            try:
                await bot.send_message(uid, f"⚡ <b>Sizga Boost berildi!</b>\n\n{days} kun davomida har bir taklif uchun ⭐ <b>{val} Stars</b>.")
            except Exception:
                pass
        return await m.answer("✅ Boost yangilandi.")

    if act == "ban":
        if not text.isdigit():
            return await m.answer("❗ Faqat ID raqam yuboring.", reply_markup=cancel_mk())
        u = await db.get_user(int(text))
        if not u:
            return await m.answer("❌ Bunday foydalanuvchi bazada yo'q.", reply_markup=cancel_mk())
        nv = 0 if u["banned"] else 1
        await db.execute("UPDATE users SET banned=? WHERE id=?", (nv, u["id"]))
        await state.clear()
        return await m.answer("🚫 Bloklandi." if nv else "✅ Blokdan chiqarildi.")

    await state.clear()


# ---------- yechib olish so'rovlari ----------
@router.message(F.text.in_(kb.both(kb.A_WD)))
async def wd_list(m: Message, state: FSMContext):
    await state.clear()
    rows = await db.fetchall("SELECT * FROM withdrawals WHERE status='pending' ORDER BY id LIMIT 10")
    if not rows:
        return await m.answer("✅ Kutilayotgan so'rov yo'q.")
    for w in rows:
        u = await db.get_user(w["user_id"])
        mk = kb.markup([[kb.ib("✅ To'landi", cb=f"wd_ok:{w['id']}", style=kb.SUCCESS),
                         kb.ib("❌ Rad etish", cb=f"wd_no:{w['id']}", style=kb.DANGER)]])
        await m.answer(f"💸 <b>So'rov #{w['id']}</b>\n👤 {h.user_link(w['user_id'], u['full_name'] if u else '')}\n"
                       f"🆔 <code>{w['user_id']}</code>\n⭐ <b>{w['amount']} Stars</b>", reply_markup=mk)


@router.callback_query(F.data.startswith("wd_ok:") | F.data.startswith("wd_no:"))
async def wd_decide(cb: CallbackQuery, bot: Bot):
    act, wid = cb.data.split(":")
    w = await db.fetchone("SELECT * FROM withdrawals WHERE id=?", (int(wid),))
    if not w or w["status"] != "pending":
        await cb.answer("Bu so'rov allaqachon ko'rib chiqilgan.", show_alert=True)
        return
    u = await db.get_user(w["user_id"])
    if act == "wd_ok":
        await db.execute("UPDATE withdrawals SET status='paid' WHERE id=?", (w["id"],))
        label, msg = "✅ To'landi", f"✅ <b>To'lov amalga oshirildi!</b>\n\n⭐ {w['amount']} Stars (#{w['id']})"
        pay_ch = (await db.get_setting("pay_channel")).strip()
        if pay_ch:
            try:
                await bot.send_message(pay_ch, f"✅ <b>To'lov amalga oshirildi</b>\n\n👤 {h.esc(u['full_name'] if u else '')}\n⭐ <b>{w['amount']} Stars</b>")
            except Exception:
                pass
    else:
        await db.execute("UPDATE withdrawals SET status='rejected' WHERE id=?", (w["id"],))
        await db.execute("UPDATE users SET stars=stars+? WHERE id=?", (w["amount"], w["user_id"]))
        label, msg = "❌ Rad etildi", f"❌ <b>So'rovingiz rad etildi.</b>\n\n⭐ {w['amount']} Stars balansingizga qaytarildi (#{w['id']})."
    try:
        await bot.send_message(w["user_id"], msg)
    except Exception:
        pass
    await h.safe_edit(cb.message, cb.message.html_text + f"\n\n<b>{label}</b>")
    await cb.answer(label)


# ---------- hisob to'ldirish so'rovlari ----------
@router.message(F.text.in_(kb.both(kb.A_TOPUPS)))
async def topup_list(m: Message, state: FSMContext):
    await state.clear()
    rows = await db.fetchall("SELECT * FROM topups WHERE status='pending' ORDER BY id LIMIT 10")
    if not rows:
        return await m.answer("✅ Kutilayotgan to'ldirish so'rovlari yo'q.")
    for t in rows:
        u = await db.get_user(t["user_id"])
        mk = kb.markup([[kb.ib("✅ Tasdiqlash", cb=f"tu_ok:{t['id']}", style=kb.SUCCESS),
                         kb.ib("❌ Rad etish", cb=f"tu_no:{t['id']}", style=kb.DANGER)]])
        caption = (
            f"📥 <b>To'ldirish #{t['id']}</b>\n👤 {h.user_link(t['user_id'], u['full_name'] if u else '')}\n"
            f"🆔 <code>{t['user_id']}</code>\n💵 <b>{gc.fmt_som(t['amount'])} so'm</b>"
            + (f"\n💬 {h.esc(t['note'])}" if t["note"] else "")
        )
        if t["proof_file_id"]:
            try:
                if t["proof_file_id"].startswith("doc:"):
                    await m.answer_document(t["proof_file_id"][4:], caption=caption, reply_markup=mk)
                else:
                    await m.answer_photo(t["proof_file_id"], caption=caption, reply_markup=mk)
                continue
            except Exception:
                pass
        await m.answer(caption, reply_markup=mk)


@router.callback_query(F.data.startswith("tu_ok:") | F.data.startswith("tu_no:"))
async def topup_decide(cb: CallbackQuery, bot: Bot):
    act, tid_s = cb.data.split(":")
    tid = int(tid_s)
    t = await db.fetchone("SELECT * FROM topups WHERE id=?", (tid,))
    if not t or t["status"] != "pending":
        return await cb.answer("Bu so'rov allaqachon ko'rib chiqilgan.", show_alert=True)
    if act == "tu_ok":
        await db.execute("UPDATE topups SET status='approved' WHERE id=?", (tid,))
        await db.execute("UPDATE users SET som_balance=som_balance+? WHERE id=?", (t["amount"], t["user_id"]))
        u = await db.get_user(t["user_id"])
        label = "✅ Tasdiqlandi"
        msg = (
            f"✅ <b>Hisob to'ldirish tasdiqlandi! (#{tid})</b>\n\n"
            f"➕ <b>+{gc.fmt_som(t['amount'])} so'm</b>\n"
            f"💵 Joriy hisobingiz: <b>{gc.fmt_som(u['som_balance'] if u else t['amount'])} so'm</b>"
        )
    else:
        await db.execute("UPDATE topups SET status='rejected' WHERE id=?", (tid,))
        label = "❌ Rad etildi"
        msg = f"❌ <b>Hisob to'ldirish so'rovingiz (#{tid}) rad etildi.</b>"
    try:
        await bot.send_message(t["user_id"], msg)
    except Exception:
        pass
    if cb.message.caption is not None:
        try:
            await cb.message.edit_caption(caption=cb.message.caption + f"\n\n{label}")
        except Exception:
            pass
    else:
        await h.safe_edit(cb.message, cb.message.html_text + f"\n\n<b>{label}</b>")
    await cb.answer(label)


# ---------- gift & do'kon buyurtmalar ----------
@router.message(F.text.in_(kb.both(kb.A_GIFTS)))
async def gift_orders_list(m: Message, state: FSMContext):
    await state.clear()
    g_rows = await db.fetchall("SELECT * FROM gift_orders WHERE status='pending' ORDER BY id LIMIT 10")
    s_rows = await db.fetchall("SELECT * FROM shop_orders WHERE status='pending' ORDER BY id LIMIT 10")
    if not g_rows and not s_rows:
        return await m.answer("✅ Kutilayotgan Gift/Do'kon buyurtmalari yo'q.")
    for g in g_rows:
        u = await db.get_user(g["user_id"])
        mk = kb.markup([[kb.ib("✅ Yuborildi", cb=f"gift_ok:{g['id']}", style=kb.SUCCESS),
                         kb.ib("❌ Bekor (qaytarish)", cb=f"gift_no:{g['id']}", style=kb.DANGER)]])
        await m.answer(
            f"🎁 <b>Gift buyurtma #{g['id']}</b>\n"
            f"🎁 {g['gift_emoji']} ({g['gift_stars']} ⭐) — <b>{gc.fmt_som(g['price_som'])} so'm</b>\n"
            f"👤 Xaridor: {h.user_link(g['user_id'], u['full_name'] if u else '')}\n"
            f"🎯 Kimga: <code>{h.esc(g['target'])}</code>"
            + (f"\n💬 {h.esc(g['note'])}" if g["note"] else ""),
            reply_markup=mk,
        )
    for s in s_rows:
        u = await db.get_user(s["user_id"])
        mk = kb.markup([[kb.ib("✅ Bajarildi", cb=f"shop_ok:{s['id']}", style=kb.SUCCESS),
                         kb.ib("❌ Bekor (qaytarish)", cb=f"shop_no:{s['id']}", style=kb.DANGER)]])
        await m.answer(
            f"🛒 <b>Do'kon buyurtma #{s['id']}</b> ({h.esc(s['category'])})\n"
            f"📦 <b>{h.esc(s['title'])}</b> — <b>{gc.fmt_som(s['price_som'])} so'm</b>\n"
            + (f"🎁 Bonus: {h.esc(s['bonus_text'])}\n" if s["bonus_text"] else "")
            + f"👤 Xaridor: {h.user_link(s['user_id'], u['full_name'] if u else '')}\n"
            f"🎯 Qabul qiluvchi: <code>{h.esc(s['target'])}</code>"
            + (f"\n💬 {h.esc(s['note'])}" if s["note"] else ""),
            reply_markup=mk,
        )


@router.callback_query(F.data.startswith("gift_ok:") | F.data.startswith("gift_no:"))
async def gift_decide(cb: CallbackQuery, bot: Bot):
    act, oid_s = cb.data.split(":")
    oid = int(oid_s)
    g = await db.fetchone("SELECT * FROM gift_orders WHERE id=?", (oid,))
    if not g or g["status"] != "pending":
        return await cb.answer("Bu buyurtma allaqachon ko'rib chiqilgan.", show_alert=True)
    u = await db.get_user(g["user_id"])
    if act == "gift_ok":
        await db.execute("UPDATE gift_orders SET status='delivered' WHERE id=?", (oid,))
        label = "✅ Yuborildi"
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
        label = "❌ Bekor qilindi"
        msg = f"❌ <b>Gift buyurtmangiz (#{oid}) bekor qilindi.</b>\n\n💵 {gc.fmt_som(g['price_som'])} so'm hisobingizga qaytarildi."
    try:
        await bot.send_message(g["user_id"], msg)
    except Exception:
        pass
    await h.safe_edit(cb.message, cb.message.html_text + f"\n\n<b>{label}</b>")
    await cb.answer(label)


@router.callback_query(F.data.startswith("shop_ok:") | F.data.startswith("shop_no:"))
async def shop_decide(cb: CallbackQuery, bot: Bot):
    act, oid_s = cb.data.split(":")
    oid = int(oid_s)
    s = await db.fetchone("SELECT * FROM shop_orders WHERE id=?", (oid,))
    if not s or s["status"] != "pending":
        return await cb.answer("Bu buyurtma allaqachon ko'rib chiqilgan.", show_alert=True)
    u = await db.get_user(s["user_id"])
    if act == "shop_ok":
        await db.execute("UPDATE shop_orders SET status='delivered' WHERE id=?", (oid,))
        label = "✅ Bajarildi"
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
        label = "❌ Bekor qilindi"
        msg = f"❌ <b>Buyurtmangiz (#{oid}) bekor qilindi.</b>\n\n💵 {gc.fmt_som(s['price_som'])} so'm hisobingizga qaytarildi."
    try:
        await bot.send_message(s["user_id"], msg)
    except Exception:
        pass
    await h.safe_edit(cb.message, cb.message.html_text + f"\n\n<b>{label}</b>")
    await cb.answer(label)


# ---------- majburiy kanaldan chiqib ketganlar ----------
@router.message(F.text.in_(kb.both(kb.A_LEFT)))
async def left_users_list(m: Message, state: FSMContext):
    await state.clear()
    rows = await db.fetchall(
        "SELECT u.id, u.username, u.full_name, u.referred_by, u.left_channel, u.left_at, "
        "r.username AS ref_username, r.full_name AS ref_name "
        "FROM users u LEFT JOIN users r ON r.id=u.referred_by "
        "WHERE u.credited=-1 ORDER BY u.left_at DESC, u.id DESC LIMIT 30"
    )
    if not rows:
        return await m.answer("✅ Majburiy kanaldan chiqib ketgan referallar yo'q.")
    lines = ["🚪 <b>Majburiy kanaldan chiqib ketganlar (oxirgi 30 ta)</b>\n"]
    for i, r in enumerate(rows, 1):
        un = f"@{r['username']}" if r["username"] else "username yo'q"
        ref_un = f"@{r['ref_username']}" if r["ref_username"] else (str(r["referred_by"]) if r["referred_by"] else "yo'q")
        ch = f" • {h.esc(r['left_channel'])}" if r["left_channel"] else ""
        tm = f" • {h.fmt_ts(r['left_at'])}" if r["left_at"] else ""
        lines.append(
            f"{i}. {h.user_link(r['id'], r['full_name'] or str(r['id']))} — <b>{h.esc(un)}</b> (<code>{r['id']}</code>)\n"
            f"   └ Taklifchi: {h.esc(ref_un)}{ch}{tm}"
        )
    await m.answer("\n".join(lines))


@router.message(Command("sync_neon"))
async def sync_neon_cmd(m: Message, bot: Bot):
    import neon_recovery
    wait = await m.answer("⏳ Eski Neon bazaga ulanish va xavfsiz tiklash tekshirilmoqda...")
    force = "force" in (m.text or "").lower()
    res = await neon_recovery.migrate_from_neon(bot=None, force=force)
    if res.get("ok"):
        if res.get("status") == "already_migrated":
            await h.safe_edit(
                wait,
                f"✅ {h.esc(res['message'])}\n\nQayta sinxronlash uchun: <code>/sync_neon force</code>",
            )
        else:
            await h.safe_edit(
                wait,
                "✅ <b>Eski Neon bazasi muvaffaqiyatli tiklandi!</b>\n\n"
                f"📦 Natija: <code>{h.esc(res.get('summary', ''))}</code>\n\n"
                "🛡 Hech qanday ma'lumot o'chirilmadi.",
            )
    else:
        await h.safe_edit(
            wait,
            "⚠️ <b>Eski Neon bazaga hozircha ulanib bo'lmadi.</b>\n\n"
            f"Sabab: <code>{h.esc(res.get('error_type', res.get('status', 'error')))}</code>\n"
            f"Tafsilot: <code>{h.esc(res.get('message', ''))}</code>\n\n"
            "💡 Neon'dagi ma'lumotlaringiz o'chmagan — faqat bepul kvota blokida turibdi. "
            "Bot har 3 soatda o'zi avtomatik tekshirib, ochilishi bilan tiklab sizga xabar beradi.",
        )
