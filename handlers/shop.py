import time

from aiogram import Router, F, Bot
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import Message, CallbackQuery

import db
import gifts_catalog as gc
import helpers as h
import kb

router = Router()


class TopupFlow(StatesGroup):
    amount = State()
    proof = State()


class GiftFlow(StatesGroup):
    target = State()
    note = State()


def gift_shop_kb():
    rows = []
    # 2500 (15⭐), 4500 (25⭐), 9000 (50⭐), 18000 (100⭐)
    pairs = [
        ("heart_15", "bear_15"),
        ("box_25", "rose_25"),
        ("rocket_50", "bouquet_50"),
    ]
    for k1, k2 in pairs:
        g1, g2 = gc.get_gift(k1), gc.get_gift(k2)
        rows.append([
            kb.ib(f"{g1['emoji']} {g1['name']} • {gc.fmt_som(g1['price_som'])}", cb=f"g_pick:{g1['key']}", style=kb.SUCCESS),
            kb.ib(f"{g2['emoji']} {g2['name']} • {gc.fmt_som(g2['price_som'])}", cb=f"g_pick:{g2['key']}", style=kb.SUCCESS),
        ])
    g_ring = gc.get_gift("ring_100")
    g_gem = gc.get_gift("gem_100")
    g_tr = gc.get_gift("trophy_100")
    rows.append([
        kb.ib(f"{g_ring['emoji']} {g_ring['name']} • 18 000", cb=f"g_pick:{g_ring['key']}", style=kb.PRIMARY),
        kb.ib(f"{g_gem['emoji']} {g_gem['name']} • 18 000", cb=f"g_pick:{g_gem['key']}", style=kb.PRIMARY),
    ])
    rows.append([
        kb.ib(f"{g_tr['emoji']} {g_tr['name']} • 18 000 so'm", cb=f"g_pick:{g_tr['key']}", style=kb.PRIMARY),
    ])
    rows.append([
        kb.ib("💳 Hisob to'ldirish", cb="go_topup", style=kb.DANGER),
        kb.ib("📦 Buyurtmalarim", cb="g_orders", style=kb.PRIMARY),
    ])
    return kb.markup(rows)


def gift_shop_text(u):
    return (
        "🎁 <b>Telegram Gift Do'koni</b>\n\n"
        f"💵 <b>Sizning hisobingiz:</b> {gc.fmt_som(u['som_balance'])} so'm\n\n"
        "<blockquote>"
        "💝 🧸 <b>15 ⭐ talik Giftlar</b> — <b>2 500 so'm</b>\n"
        "🎁 🌹 <b>25 ⭐ talik Giftlar</b> — <b>4 500 so'm</b>\n"
        "🚀 💐 <b>50 ⭐ talik Giftlar</b> — <b>9 000 so'm</b>\n"
        "💍 💎 🏆 <b>100 ⭐ talik Giftlar</b> — <b>18 000 so'm</b>"
        "</blockquote>\n\n"
        "👇 Sotib olish uchun kerakli Gift ustiga bosing:"
    )


@router.message(F.text.in_(kb.both(kb.BTN_GIFT)))
async def gift_shop(m: Message, state: FSMContext):
    await state.clear()
    u = await db.get_user(m.from_user.id)
    await m.answer(gift_shop_text(u), reply_markup=gift_shop_kb())


@router.callback_query(F.data == "g_shop")
async def gift_shop_cb(cb: CallbackQuery, state: FSMContext):
    await state.clear()
    u = await db.get_user(cb.from_user.id)
    await h.safe_edit(cb.message, gift_shop_text(u), gift_shop_kb())
    await cb.answer()


@router.callback_query(F.data == "g_orders")
async def my_gift_orders(cb: CallbackQuery):
    rows = await db.fetchall(
        "SELECT * FROM gift_orders WHERE user_id=? ORDER BY id DESC LIMIT 10",
        (cb.from_user.id,),
    )
    if not rows:
        await cb.answer("📦 Sizda hali Gift buyurtmalari yo'q.", show_alert=True)
        return
    status_map = {
        "pending": "⏳ Kutilmoqda",
        "delivered": "✅ Yuborildi",
        "cancelled": "❌ Bekor qilindi",
    }
    lines = []
    for r in rows:
        st = status_map.get(r["status"], r["status"])
        lines.append(
            f"• <b>#{r['id']}</b> {r['gift_emoji']} ({r['gift_stars']}⭐) — "
            f"{gc.fmt_som(r['price_som'])} so'm → <code>{h.esc(r['target'])}</code> | {st}"
        )
    mk = kb.markup([[kb.ib("⬅️ Do'konga qaytish", cb="g_shop", style=kb.PRIMARY)]])
    await h.safe_edit(cb.message, "📦 <b>Oxirgi Gift buyurtmalaringiz</b>\n\n" + "\n".join(lines), mk)
    await cb.answer()


@router.callback_query(F.data.startswith("g_pick:"))
async def pick_gift(cb: CallbackQuery, state: FSMContext):
    key = cb.data.split(":", 1)[1]
    g = gc.get_gift(key)
    if not g:
        return await cb.answer("Gift topilmadi.", show_alert=True)
    u = await db.get_user(cb.from_user.id)
    if u["som_balance"] < g["price_som"]:
        return await cb.answer(
            f"❗ Hisobingizda mablag' yetarli emas!\nKerak: {gc.fmt_som(g['price_som'])} so'm\n"
            f"Sizda: {gc.fmt_som(u['som_balance'])} so'm",
            show_alert=True,
        )
    await state.clear()
    await state.set_state(GiftFlow.target)
    await state.update_data(gift_key=key)
    mk = kb.markup([
        [kb.ib("👤 O'zimga yuborish", cb="g_self", style=kb.SUCCESS)],
        [kb.ib("❌ Bekor qilish", cb="cancel", style=kb.DANGER)],
    ])
    await cb.message.answer(
        f"{gc.tg_emoji(g['emoji'], g['custom_emoji_id'])} <b>{g['name']}</b> ({g['stars']} ⭐)\n"
        f"💵 Narxi: <b>{gc.fmt_som(g['price_som'])} so'm</b>\n\n"
        "🎯 Gift kimga yuborilsin?\n"
        "• <b>«O'zimga yuborish»</b> tugmasini bosing, yoki\n"
        "• Do'stingizning <code>@username</code> yoki Telegram ID raqamini yuboring:",
        reply_markup=mk,
    )
    await cb.answer()


@router.callback_query(GiftFlow.target, F.data == "g_self")
async def gift_to_self(cb: CallbackQuery, state: FSMContext):
    await state.update_data(target=str(cb.from_user.id))
    await state.set_state(GiftFlow.note)
    mk = kb.markup([
        [kb.ib("⏭ Izohsiz sotib olish", cb="g_skip_note", style=kb.SUCCESS)],
        [kb.ib("❌ Bekor qilish", cb="cancel", style=kb.DANGER)],
    ])
    await cb.message.answer("💬 Gift bilan tabrik/izoh yozmoqchimisiz? Yozib yuboring yoki «Izohsiz sotib olish» ni bosing:", reply_markup=mk)
    await cb.answer()


@router.message(GiftFlow.target, F.text)
async def gift_target_text(m: Message, state: FSMContext):
    raw = m.text.strip()
    if not raw:
        return await m.answer("❗ @username yoki Telegram ID yuboring.", reply_markup=kb.cancel_kb())
    if not raw.isdigit() and not raw.startswith("@"):
        raw = "@" + raw
    await state.update_data(target=raw)
    await state.set_state(GiftFlow.note)
    mk = kb.markup([
        [kb.ib("⏭ Izohsiz sotib olish", cb="g_skip_note", style=kb.SUCCESS)],
        [kb.ib("❌ Bekor qilish", cb="cancel", style=kb.DANGER)],
    ])
    await m.answer(
        f"🎯 Qabul qiluvchi: <code>{h.esc(raw)}</code>\n\n"
        "💬 Gift bilan tabrik/izoh yozmoqchimisiz? Yozib yuboring yoki tugmani bosing:",
        reply_markup=mk,
    )


async def _finish_gift_purchase(uid: int, state: FSMContext, bot: Bot, reply_fn, note: str):
    d = await state.get_data()
    await state.clear()
    u = await db.get_user(uid)
    ok, status, oid = await gc.purchase_gift(bot, u, d["gift_key"], d["target"], note)
    if not ok:
        return await reply_fn(f"❗ {status}", reply_markup=await h.menu_for(uid))
    g = gc.get_gift(d["gift_key"])
    if status == "delivered":
        await reply_fn(
            f"✅ <b>Gift muvaffaqiyatli yuborildi! (#{oid})</b>\n\n"
            f"🎁 {g['emoji']} <b>{g['name']}</b> ({g['stars']} ⭐)\n"
            f"🎯 Qabul qiluvchi: <code>{h.esc(d['target'])}</code>",
            reply_markup=await h.menu_for(uid),
        )
    else:
        await reply_fn(
            f"✅ <b>Gift buyurtmangiz qabul qilindi! (#{oid})</b>\n\n"
            f"🎁 {g['emoji']} <b>{g['name']}</b> ({g['stars']} ⭐)\n"
            f"💵 Yechildi: <b>{gc.fmt_som(g['price_som'])} so'm</b>\n"
            f"🎯 Qabul qiluvchi: <code>{h.esc(d['target'])}</code>\n\n"
            "⏳ Adminlar tez orada giftni yuborishadi va sizga xabar keladi.",
            reply_markup=await h.menu_for(uid),
        )


@router.callback_query(GiftFlow.note, F.data == "g_skip_note")
async def gift_skip_note(cb: CallbackQuery, state: FSMContext, bot: Bot):
    await _finish_gift_purchase(cb.from_user.id, state, bot, cb.message.answer, "")
    await cb.answer()


@router.message(GiftFlow.note, F.text)
async def gift_with_note(m: Message, state: FSMContext, bot: Bot):
    await _finish_gift_purchase(m.from_user.id, state, bot, m.answer, m.text.strip())


# ================= HISOB TO'LDIRISH =================
def topup_kb():
    return kb.markup([
        [kb.ib("2 500 so'm", cb="tu_amt:2500", style=kb.SUCCESS), kb.ib("4 500 so'm", cb="tu_amt:4500", style=kb.SUCCESS)],
        [kb.ib("9 000 so'm", cb="tu_amt:9000", style=kb.PRIMARY), kb.ib("18 000 so'm", cb="tu_amt:18000", style=kb.PRIMARY)],
        [kb.ib("50 000 so'm", cb="tu_amt:50000", style=kb.PRIMARY), kb.ib("✏️ Boshqa summa", cb="tu_custom")],
        [kb.ib("❌ Bekor qilish", cb="cancel", style=kb.DANGER)],
    ])


async def start_topup_prompt(uid: int, send_fn, state: FSMContext):
    await state.clear()
    u = await db.get_user(uid)
    card = (await db.get_setting("pay_card") or "").strip() or "Hali karta sozlanmagan — adminga murojaat qiling."
    await send_fn(
        "💳 <b>Hisobni to'ldirish</b>\n\n"
        f"💵 <b>Joriy hisobingiz:</b> {gc.fmt_som(u['som_balance'])} so'm\n\n"
        f"<blockquote>💳 <b>To'lov rekviziti:</b>\n<code>{h.esc(card)}</code></blockquote>\n\n"
        "👇 To'ldirmoqchi bo'lgan summani tanlang:",
        reply_markup=topup_kb(),
    )


@router.message(F.text.in_(kb.both(kb.BTN_TOPUP)))
async def topup_btn(m: Message, state: FSMContext):
    await start_topup_prompt(m.from_user.id, m.answer, state)


@router.callback_query(F.data == "go_topup")
async def topup_cb(cb: CallbackQuery, state: FSMContext):
    await start_topup_prompt(cb.from_user.id, cb.message.answer, state)
    await cb.answer()


@router.callback_query(F.data.startswith("tu_amt:"))
async def topup_preset(cb: CallbackQuery, state: FSMContext):
    amt = int(cb.data.split(":")[1])
    await state.set_state(TopupFlow.proof)
    await state.update_data(amount=amt)
    card = (await db.get_setting("pay_card") or "").strip() or "Admin kartasi"
    await cb.message.answer(
        f"💵 Summa: <b>{gc.fmt_som(amt)} so'm</b>\n"
        f"💳 Karta: <code>{h.esc(card)}</code>\n\n"
        "📸 To'lovni amalga oshirib, <b>chek rasmini</b> (yoki izoh matnini) shu yerga yuboring:",
        reply_markup=kb.cancel_kb(),
    )
    await cb.answer()


@router.callback_query(F.data == "tu_custom")
async def topup_custom_btn(cb: CallbackQuery, state: FSMContext):
    await state.set_state(TopupFlow.amount)
    await cb.message.answer("✏️ Qancha so'm to'ldirmoqchisiz? Summani raqamda kiriting (min 1000):", reply_markup=kb.cancel_kb())
    await cb.answer()


@router.message(TopupFlow.amount, F.text)
async def topup_custom_amt(m: Message, state: FSMContext):
    raw = m.text.replace(" ", "").replace(",", "").strip()
    if not raw.isdigit() or int(raw) < 1000 or int(raw) > 50_000_000:
        return await m.answer("❗ 1 000 dan 50 000 000 gacha butun son kiriting.", reply_markup=kb.cancel_kb())
    amt = int(raw)
    await state.update_data(amount=amt)
    await state.set_state(TopupFlow.proof)
    card = (await db.get_setting("pay_card") or "").strip() or "Admin kartasi"
    await m.answer(
        f"💵 Summa: <b>{gc.fmt_som(amt)} so'm</b>\n"
        f"💳 Karta: <code>{h.esc(card)}</code>\n\n"
        "📸 To'lovni amalga oshirib, <b>chek rasmini</b> (yoki izoh matnini) shu yerga yuboring:",
        reply_markup=kb.cancel_kb(),
    )


@router.message(TopupFlow.proof)
async def topup_proof(m: Message, state: FSMContext, bot: Bot):
    d = await state.get_data()
    amt = d["amount"]
    photo_id = m.photo[-1].file_id if m.photo else ""
    note = (m.caption or m.text or "").strip()[:300]
    if not photo_id and not note:
        return await m.answer("❗ Chek rasmi yoki to'lov izohini yuboring.", reply_markup=kb.cancel_kb())

    await state.clear()
    tid = await db.execute(
        "INSERT INTO topups(user_id,amount,proof_file_id,note,status,created_at) VALUES(?,?,?,?,?,?)",
        (m.from_user.id, amt, photo_id, note, "pending", int(time.time())),
    )
    await m.answer(
        f"✅ <b>Hisob to'ldirish so'rovi #{tid} yuborildi!</b>\n\n"
        f"💵 Summa: <b>{gc.fmt_som(amt)} so'm</b>\n"
        "⏳ Admin tekshirib tasdiqlagach, hisobingizga tushadi.",
        reply_markup=await h.menu_for(m.from_user.id),
    )

    u = m.from_user
    caption = (
        f"📥 <b>Hisob to'ldirish so'rovi #{tid}</b>\n\n"
        f"👤 {h.user_link(u.id, u.full_name)}"
        f"{' (@' + u.username + ')' if u.username else ''}\n"
        f"🆔 <code>{u.id}</code>\n"
        f"💵 Summa: <b>{gc.fmt_som(amt)} so'm</b>"
        + (f"\n💬 Izoh: <i>{h.esc(note)}</i>" if note else "")
    )
    mk = kb.markup([[
        kb.ib("✅ Tasdiqlash", cb=f"tu_ok:{tid}", style=kb.SUCCESS),
        kb.ib("❌ Rad etish", cb=f"tu_no:{tid}", style=kb.DANGER),
    ]])
    for aid in await h.all_admins():
        try:
            if photo_id:
                await bot.send_photo(aid, photo_id, caption=caption, reply_markup=mk)
            else:
                await bot.send_message(aid, caption, reply_markup=mk)
        except Exception:
            pass
