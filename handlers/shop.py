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


class ShopFlow(StatesGroup):
    target = State()
    note = State()


def shop_menu_kb():
    return kb.markup([
        [kb.ib("🎁 Telegram Giftlar (3 000+)", cb="g_shop_list", style=kb.SUCCESS)],
        [kb.ib("⭐ Telegram Stars (11 000+)", cb="s_cat:stars", style=kb.PRIMARY),
         kb.ib("😎 Telegram Premium", cb="s_cat:premium", style=kb.SUCCESS)],
        [kb.ib("💎 NFT Sotib olish (80 000+)", cb="s_cat:nft", style=kb.PRIMARY)],
        [kb.ib("💳 Hisob to'ldirish", cb="go_topup", style=kb.DANGER),
         kb.ib("📦 Buyurtmalarim", cb="g_orders", style=kb.PRIMARY)],
    ])


def shop_home_text(u):
    return (
        f"{h.pe('🎁')} <b>Rasmiy Do'kon — Gift / Stars / Premium / NFT</b>\n\n"
        f"{h.pe('💵')} <b>Sizning hisobingiz:</b> {gc.fmt_som(u['som_balance'])} so'm\n\n"
        "<blockquote>"
        f"{h.pe('💝')} <b>Giftlar:</b> 3 000 / 5 000 / 10 000 / 18 000 so'm\n"
        f"{h.pe('⭐')} <b>Stars:</b> 50 ta — 11 000 so'mdan (250 tagacha)\n"
        f"{h.pe('😎')} <b>Premium:</b> 1/3/6/12 oylik (+ 200⭐ gacha Gift Bonus!)\n"
        f"{h.pe('💎')} <b>NFT:</b> 80 000 so'mdan boshlanadi"
        "</blockquote>\n\n"
        "👇 Kerakli bo'limni tanlang:"
    )


def gift_shop_kb():
    rows = []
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
    g_ring, g_gem, g_tr = gc.get_gift("ring_100"), gc.get_gift("gem_100"), gc.get_gift("trophy_100")
    rows.append([
        kb.ib(f"{g_ring['emoji']} {g_ring['name']} • 18 000", cb=f"g_pick:{g_ring['key']}", style=kb.PRIMARY),
        kb.ib(f"{g_gem['emoji']} {g_gem['name']} • 18 000", cb=f"g_pick:{g_gem['key']}", style=kb.PRIMARY),
    ])
    rows.append([
        kb.ib(f"{g_tr['emoji']} {g_tr['name']} • 18 000 so'm", cb=f"g_pick:{g_tr['key']}", style=kb.PRIMARY),
    ])
    rows.append([
        kb.ib("💳 Hisob to'ldirish", cb="go_topup", style=kb.DANGER),
        kb.ib("⬅️ Do'kon menyusi", cb="g_shop", style=kb.PRIMARY),
    ])
    return kb.markup(rows)


def gift_shop_text(u):
    return (
        f"{h.pe('🎁')} <b>Telegram Gift Do'koni</b>\n\n"
        f"{h.pe('💵')} <b>Sizning hisobingiz:</b> {gc.fmt_som(u['som_balance'])} so'm\n\n"
        "<blockquote>"
        f"{h.pe('💝')} {h.pe('🧸')} <b>15 ⭐ Gift</b> — <b>3 000 so'm</b>\n"
        f"{h.pe('🎁')} {h.pe('🌹')} <b>25 ⭐ Gift</b> — <b>5 000 so'm</b>\n"
        f"{h.pe('🚀')} {h.pe('💐')} <b>50 ⭐ Gift</b> — <b>10 000 so'm</b>\n"
        f"{h.pe('💍')} {h.pe('💎')} {h.pe('🏆')} <b>100 ⭐ Gift</b> — <b>18 000 so'm</b>"
        "</blockquote>\n\n"
        "👇 Sotib olish uchun kerakli Gift ustiga bosing:"
    )


@router.message(F.text.in_(kb.both(kb.BTN_GIFT)))
async def gift_shop(m: Message, state: FSMContext):
    await state.clear()
    u = await db.get_user(m.from_user.id)
    await m.answer(shop_home_text(u), reply_markup=shop_menu_kb())


@router.callback_query(F.data == "g_shop")
async def gift_shop_cb(cb: CallbackQuery, state: FSMContext):
    await state.clear()
    u = await db.get_user(cb.from_user.id)
    await h.safe_edit(cb.message, shop_home_text(u), shop_menu_kb())
    await cb.answer()


@router.callback_query(F.data == "g_shop_list")
async def gift_shop_list_cb(cb: CallbackQuery, state: FSMContext):
    await state.clear()
    u = await db.get_user(cb.from_user.id)
    await h.safe_edit(cb.message, gift_shop_text(u), gift_shop_kb())
    await cb.answer()


@router.callback_query(F.data.startswith("s_cat:"))
async def shop_category_cb(cb: CallbackQuery, state: FSMContext):
    await state.clear()
    cat = cb.data.split(":", 1)[1]
    u = await db.get_user(cb.from_user.id)
    if cat == "stars":
        items = gc.STARS_PACKS
        title = f"{h.pe('⭐')} <b>Telegram Stars Sotib olish</b>"
        lines = [f"{h.pe('⭐')} <b>{x['name']}</b> — <b>{gc.fmt_som(x['price_som'])} so'm</b>" for x in items]
    elif cat == "premium":
        items = gc.PREMIUM_PACKS
        title = f"{h.pe('😎')} <b>Telegram Premium (+ Gift Bonus!)</b>"
        lines = [f"{h.pe('😎')} <b>{x['name']}</b> — <b>{gc.fmt_som(x['price_som'])} so'm</b>\n   └ 🎁 <i>{x['bonus']}</i>" for x in items]
    else:
        items = gc.NFT_PACKS
        title = f"{h.pe('💎')} <b>NFT Sotib olish (80 000 so'mdan)</b>"
        lines = [f"{h.pe(x['emoji'])} <b>{x['name']}</b> — <b>{gc.fmt_som(x['price_som'])} so'm</b> ({x['bonus']})" for x in items]

    rows = [[kb.ib(f"{x['emoji']} {x['name']} • {gc.fmt_som(x['price_som'])} so'm", cb=f"s_pick:{x['key']}", style=kb.SUCCESS)] for x in items]
    rows.append([kb.ib("💳 Hisob to'ldirish", cb="go_topup", style=kb.DANGER), kb.ib("⬅️ Orqaga", cb="g_shop", style=kb.PRIMARY)])
    text = (
        f"{title}\n\n"
        f"{h.pe('💵')} <b>Hisobingiz:</b> {gc.fmt_som(u['som_balance'])} so'm\n\n"
        "<blockquote>" + "\n".join(lines) + "</blockquote>\n\n"
        "👇 Sotib olish uchun tanlang:"
    )
    await h.safe_edit(cb.message, text, kb.markup(rows))
    await cb.answer()


@router.callback_query(F.data.startswith("s_pick:"))
async def pick_shop_item(cb: CallbackQuery, state: FSMContext):
    key = cb.data.split(":", 1)[1]
    item = gc.get_shop_item(key)
    if not item:
        return await cb.answer("Mahsulot topilmadi.", show_alert=True)
    u = await db.get_user(cb.from_user.id)
    if u["som_balance"] < item["price_som"]:
        return await cb.answer(
            f"❗ Hisobingizda mablag' yetarli emas!\nKerak: {gc.fmt_som(item['price_som'])} so'm\n"
            f"Sizda: {gc.fmt_som(u['som_balance'])} so'm",
            show_alert=True,
        )
    await state.clear()
    await state.set_state(ShopFlow.target)
    await state.update_data(item_key=key)
    mk = kb.markup([
        [kb.ib("👤 O'zimga olish", cb="s_self", style=kb.SUCCESS)],
        [kb.ib("❌ Bekor qilish", cb="cancel", style=kb.DANGER)],
    ])
    await cb.message.answer(
        f"{h.pe(item['emoji'])} <b>{h.esc(item['name'])}</b>\n"
        + (f"🎁 <b>Bonus:</b> {h.esc(item['bonus'])}\n" if item.get("bonus") else "")
        + f"💵 <b>Narxi:</b> {gc.fmt_som(item['price_som'])} so'm\n\n"
        "🎯 Kimga tushirilsin? <b>«O'zimga olish»</b> tugmasini bosing yoki <code>@username</code> yuboring:",
        reply_markup=mk,
    )
    await cb.answer()


@router.callback_query(ShopFlow.target, F.data == "s_self")
async def shop_self(cb: CallbackQuery, state: FSMContext):
    target = f"@{cb.from_user.username}" if cb.from_user.username else str(cb.from_user.id)
    await state.update_data(target=target)
    await state.set_state(ShopFlow.note)
    mk = kb.markup([
        [kb.ib("⏭ Izohsiz tasdiqlash", cb="s_skip_note", style=kb.SUCCESS)],
        [kb.ib("❌ Bekor qilish", cb="cancel", style=kb.DANGER)],
    ])
    await cb.message.answer("💬 Qo'shimcha izoh (masalan, qaysi NFT kerakligi) yozing yoki tugmani bosing:", reply_markup=mk)
    await cb.answer()


@router.message(ShopFlow.target, F.text)
async def shop_target_text(m: Message, state: FSMContext):
    raw = m.text.strip()
    if not raw:
        return await m.answer("❗ @username yoki ID yuboring.", reply_markup=kb.cancel_kb())
    if not raw.isdigit() and not raw.startswith("@"):
        raw = "@" + raw
    await state.update_data(target=raw)
    await state.set_state(ShopFlow.note)
    mk = kb.markup([
        [kb.ib("⏭ Izohsiz tasdiqlash", cb="s_skip_note", style=kb.SUCCESS)],
        [kb.ib("❌ Bekor qilish", cb="cancel", style=kb.DANGER)],
    ])
    await m.answer(f"🎯 Qabul qiluvchi: <code>{h.esc(raw)}</code>\n\n💬 Qo'shimcha izoh yozing yoki tugmani bosing:", reply_markup=mk)


async def _finish_shop_purchase(uid: int, state: FSMContext, bot: Bot, reply_fn, note: str):
    d = await state.get_data()
    await state.clear()
    u = await db.get_user(uid)
    ok, msg_or_st, oid = await gc.purchase_shop_item(bot, u, d["item_key"], d["target"], note)
    if not ok:
        return await reply_fn(f"❗ {msg_or_st}", reply_markup=await h.menu_for(uid))
    item = gc.get_shop_item(d["item_key"])
    await reply_fn(
        f"✅ <b>Buyurtmangiz qabul qilindi! (#{oid})</b>\n\n"
        f"{h.pe(item['emoji'])} <b>{h.esc(item['name'])}</b>\n"
        + (f"🎁 Bonus: <b>{h.esc(item['bonus'])}</b>\n" if item.get("bonus") else "")
        + f"💵 Yechildi: <b>{gc.fmt_som(item['price_som'])} so'm</b>\n"
        f"🎯 Qabul qiluvchi: <code>{h.esc(d['target'])}</code>\n\n"
        "⏳ Adminlar tez orada bajarib tasdiqlashadi!",
        reply_markup=await h.menu_for(uid),
    )


@router.callback_query(ShopFlow.note, F.data == "s_skip_note")
async def shop_skip_note(cb: CallbackQuery, state: FSMContext, bot: Bot):
    await _finish_shop_purchase(cb.from_user.id, state, bot, cb.message.answer, "")
    await cb.answer()


@router.message(ShopFlow.note, F.text)
async def shop_with_note(m: Message, state: FSMContext, bot: Bot):
    await _finish_shop_purchase(m.from_user.id, state, bot, m.answer, m.text.strip())


@router.callback_query(F.data == "g_orders")
async def my_gift_orders(cb: CallbackQuery):
    g_rows = await db.fetchall("SELECT * FROM gift_orders WHERE user_id=? ORDER BY id DESC LIMIT 6", (cb.from_user.id,))
    s_rows = await db.fetchall("SELECT * FROM shop_orders WHERE user_id=? ORDER BY id DESC LIMIT 6", (cb.from_user.id,))
    if not g_rows and not s_rows:
        await cb.answer("📦 Sizda hali buyurtmalar yo'q.", show_alert=True)
        return
    status_map = {"pending": "⏳ Kutilmoqda", "delivered": "✅ Bajarildi", "cancelled": "❌ Bekor"}
    lines = []
    for r in g_rows:
        lines.append(f"• <b>Gift #{r['id']}</b> {r['gift_emoji']} ({r['gift_stars']}⭐) — {gc.fmt_som(r['price_som'])} so'm | {status_map.get(r['status'], r['status'])}")
    for r in s_rows:
        lines.append(f"• <b>Buyurtma #{r['id']}</b> {h.esc(r['title'])} — {gc.fmt_som(r['price_som'])} so'm | {status_map.get(r['status'], r['status'])}")
    mk = kb.markup([[kb.ib("⬅️ Do'konga qaytish", cb="g_shop", style=kb.PRIMARY)]])
    await h.safe_edit(cb.message, "📦 <b>Oxirgi buyurtmalaringiz</b>\n\n" + "\n".join(lines), mk)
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
        [kb.ib("3 000 so'm", cb="tu_amt:3000", style=kb.SUCCESS), kb.ib("5 000 so'm", cb="tu_amt:5000", style=kb.SUCCESS)],
        [kb.ib("11 000 so'm", cb="tu_amt:11000", style=kb.PRIMARY), kb.ib("18 000 so'm", cb="tu_amt:18000", style=kb.PRIMARY)],
        [kb.ib("50 000 so'm", cb="tu_amt:50000", style=kb.PRIMARY), kb.ib("80 000 so'm", cb="tu_amt:80000", style=kb.SUCCESS)],
        [kb.ib("✏️ Boshqa summa", cb="tu_custom"), kb.ib("❌ Bekor qilish", cb="cancel", style=kb.DANGER)],
    ])


async def start_topup_prompt(uid: int, send_fn, state: FSMContext):
    await state.clear()
    u = await db.get_user(uid)
    card = (await db.get_setting("pay_card") or "").strip() or "Hali karta sozlanmagan — adminga murojaat qiling."
    await send_fn(
        f"{h.pe('💳')} <b>Hisobni to'ldirish</b>\n\n"
        f"{h.pe('💵')} <b>Joriy hisobingiz:</b> {gc.fmt_som(u['som_balance'])} so'm\n\n"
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
    photo_id = ""
    proof_kind = "💬 Matn"
    if m.photo:
        photo_id = m.photo[-1].file_id
        proof_kind = "📸 Rasm (chek)"
    elif m.document:
        photo_id = "doc:" + m.document.file_id
        proof_kind = f"📄 Fayl ({m.document.file_name or 'chek'})"
    note = (m.caption or m.text or "").strip()[:300]
    if not photo_id and not note:
        return await m.answer(
            "❗ To'lov <b>chek rasmi</b>, <b>PDF fayl</b> yoki to'lov izohini yuboring.",
            reply_markup=kb.cancel_kb(),
        )

    await state.clear()
    now_ts = int(time.time())
    tid = await db.execute(
        "INSERT INTO topups(user_id,amount,proof_file_id,note,status,created_at) VALUES(?,?,?,?,?,?)",
        (m.from_user.id, amt, photo_id, note, "pending", now_ts),
    )
    u_row = await db.get_user(m.from_user.id)
    cur_som = int(u_row["som_balance"] if u_row else 0)
    cur_stars = int(u_row["stars"] if u_row else 0)
    after_som = cur_som + amt

    await m.answer(
        f"<blockquote>✅ <b>To'lov chekingiz qabul qilindi! (#{tid})</b></blockquote>\n\n"
        f"💵 <b>Summa:</b> {gc.fmt_som(amt)} so'm\n"
        f"🧾 <b>Chek turi:</b> {h.esc(proof_kind)}\n"
        f"💰 <b>Hozirgi balans:</b> {gc.fmt_som(cur_som)} so'm\n"
        f"📈 <b>Tasdiqlangach:</b> {gc.fmt_som(after_som)} so'm\n"
        f"🕐 <b>Vaqt:</b> {h.fmt_ts(now_ts)}\n\n"
        "⏳ Admin tekshirib tasdiqlashi bilan hisobingizga tushadi va sizga xabar keladi.",
        reply_markup=await h.menu_for(m.from_user.id),
    )

    u = m.from_user
    uname = f"@{u.username}" if u.username else "username yo'q"
    caption = (
        f"📥 <b>Yangi to'lov cheki #{tid}</b>\n\n"
        f"<blockquote>"
        f"👤 <b>Foydalanuvchi:</b> {h.user_link(u.id, u.full_name)}\n"
        f"🔗 <b>Username:</b> {h.esc(uname)}\n"
        f"🆔 <b>ID:</b> <code>{u.id}</code>\n"
        f"💵 <b>So'ralgan summa:</b> <b>+{gc.fmt_som(amt)} so'm</b>\n"
        f"💰 <b>Joriy so'm balansi:</b> {gc.fmt_som(cur_som)} so'm\n"
        f"📈 <b>Tasdiqlansa bo'ladi:</b> {gc.fmt_som(after_som)} so'm\n"
        f"⭐ <b>Stars balansi:</b> {cur_stars} Stars\n"
        f"🧾 <b>Chek turi:</b> {h.esc(proof_kind)}\n"
        f"🕐 <b>Vaqt:</b> {h.fmt_ts(now_ts)}"
        + (f"\n💬 <b>Izoh:</b> <i>{h.esc(note)}</i>" if note else "")
        + f"</blockquote>"
    )
    mk = kb.markup([[
        kb.ib("✅ Tasdiqlash", cb=f"tu_ok:{tid}", style=kb.SUCCESS),
        kb.ib("❌ Rad etish", cb=f"tu_no:{tid}", style=kb.DANGER),
    ]])
    for aid in await h.all_admins():
        try:
            if photo_id.startswith("doc:"):
                await bot.send_document(aid, photo_id[4:], caption=caption, reply_markup=mk)
            elif photo_id:
                await bot.send_photo(aid, photo_id, caption=caption, reply_markup=mk)
            else:
                await bot.send_message(aid, caption, reply_markup=mk)
        except Exception:
            pass
