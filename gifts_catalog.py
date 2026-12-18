import time
import logging

from aiogram import Bot

import db
import helpers as h
import kb

GIFTS = [
    {
        "key": "heart_15",
        "emoji": "💝",
        "name": "Yurak",
        "stars": 15,
        "price_som": 2500,
        "tg_gift_id": "5170145012310081615",
        "custom_emoji_id": "5465263910414195580",
    },
    {
        "key": "bear_15",
        "emoji": "🧸",
        "name": "Ayiqcha",
        "stars": 15,
        "price_som": 2500,
        "tg_gift_id": "5170233102089322756",
        "custom_emoji_id": "5397915559037785261",
    },
    {
        "key": "box_25",
        "emoji": "🎁",
        "name": "Sovg'a",
        "stars": 25,
        "price_som": 4500,
        "tg_gift_id": "5170250947678437525",
        "custom_emoji_id": "5203996991054432397",
    },
    {
        "key": "rose_25",
        "emoji": "🌹",
        "name": "Atirgul",
        "stars": 25,
        "price_som": 4500,
        "tg_gift_id": "5168103777563050263",
        "custom_emoji_id": "5440911110838425969",
    },
    {
        "key": "rocket_50",
        "emoji": "🚀",
        "name": "Raketa",
        "stars": 50,
        "price_som": 9000,
        "tg_gift_id": "5170564780938756245",
        "custom_emoji_id": "5445284980978621387",
    },
    {
        "key": "bouquet_50",
        "emoji": "💐",
        "name": "Guldasta",
        "stars": 50,
        "price_som": 9000,
        "tg_gift_id": "5170314324215857265",
        "custom_emoji_id": "5395347834314696158",
    },
    {
        "key": "ring_100",
        "emoji": "💍",
        "name": "Uzuk",
        "stars": 100,
        "price_som": 18000,
        "tg_gift_id": "5170690322832818290",
        "custom_emoji_id": "5402100905883488232",
    },
    {
        "key": "gem_100",
        "emoji": "💎",
        "name": "Olmos",
        "stars": 100,
        "price_som": 18000,
        "tg_gift_id": "5170521118301225164",
        "custom_emoji_id": "5471952986970267163",
    },
    {
        "key": "trophy_100",
        "emoji": "🏆",
        "name": "Kubok",
        "stars": 100,
        "price_som": 18000,
        "tg_gift_id": "5168043875654172773",
        "custom_emoji_id": "5409008750893734809",
    },
]

_GIFT_BY_KEY = {g["key"]: g for g in GIFTS}


def get_gift(key: str):
    return _GIFT_BY_KEY.get(key)


def fmt_som(amount: int) -> str:
    return f"{int(amount or 0):,}".replace(",", " ")


def tg_emoji(emoji: str, cid: str | None = None) -> str:
    if cid:
        return f'<tg-emoji emoji-id="{cid}">{emoji}</tg-emoji>'
    return emoji


async def purchase_gift(bot: Bot, user_row, gift_key: str, target: str, note: str = ""):
    gift = get_gift(gift_key)
    if not gift:
        return False, "Gift topilmadi.", None

    price = gift["price_som"]
    uid = user_row["id"]
    if not await db.exec_rc(
        "UPDATE users SET som_balance=som_balance-? WHERE id=? AND som_balance>=?",
        (price, uid, price),
    ):
        return False, f"Hisobingizda mablag' yetarli emas. Kerak: {fmt_som(price)} so'm", None

    target_clean = (target or "").strip() or str(uid)
    note_clean = (note or "").strip()[:128]
    oid = await db.execute(
        "INSERT INTO gift_orders(user_id,target,gift_key,gift_emoji,gift_stars,price_som,note,status,created_at) "
        "VALUES(?,?,?,?,?,?,?,?,?)",
        (uid, target_clean, gift["key"], gift["emoji"], gift["stars"], price, note_clean, "pending", int(time.time())),
    )

    auto_sent = False
    target_uid = int(target_clean) if target_clean.isdigit() else None
    if target_uid:
        try:
            await bot.send_gift(user_id=target_uid, gift_id=gift["tg_gift_id"], text=note_clean or None)
            auto_sent = True
        except Exception as e:
            logging.info("Auto send_gift bajarilmadi (admin tasdiqlashiga o'tkazildi): %s", e)

    if auto_sent:
        await db.execute("UPDATE gift_orders SET status='delivered' WHERE id=?", (oid,))
        pay_ch = (await db.get_setting("pay_channel") or "").strip()
        if pay_ch:
            try:
                await bot.send_message(
                    pay_ch,
                    f"{tg_emoji(gift['emoji'], gift['custom_emoji_id'])} <b>Gift yetkazildi! (#{oid})</b>\n\n"
                    f"🎁 <b>{gift['name']}</b> ({gift['stars']} ⭐)\n"
                    f"👤 Xaridor: {h.esc(user_row['full_name'])}\n"
                    f"🎯 Qabul qiluvchi: <code>{h.esc(target_clean)}</code>",
                )
            except Exception:
                pass
        return True, "delivered", oid

    admin_text = (
        f"{tg_emoji(gift['emoji'], gift['custom_emoji_id'])} <b>Yangi Gift buyurtmasi #{oid}</b>\n\n"
        f"🎁 Gift: <b>{gift['emoji']} {gift['name']}</b> ({gift['stars']} ⭐)\n"
        f"💵 Narxi: <b>{fmt_som(price)} so'm</b>\n"
        f"👤 Xaridor: {h.user_link(uid, user_row['full_name'])}"
        f"{' (@' + user_row['username'] + ')' if user_row['username'] else ''}\n"
        f"🎯 Kimga: <code>{h.esc(target_clean)}</code>"
        + (f"\n💬 Izoh: <i>{h.esc(note_clean)}</i>" if note_clean else "")
    )
    mk = kb.markup([[
        kb.ib("✅ Yuborildi", cb=f"gift_ok:{oid}", style=kb.SUCCESS),
        kb.ib("❌ Bekor (qaytarish)", cb=f"gift_no:{oid}", style=kb.DANGER),
    ]])
    for aid in await h.all_admins():
        try:
            await bot.send_message(aid, admin_text, reply_markup=mk)
        except Exception:
            pass
    return True, "pending", oid
