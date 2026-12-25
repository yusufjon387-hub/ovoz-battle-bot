import time
from urllib.parse import quote

from aiogram import Router, F, Bot
import re
from aiogram.filters import CommandStart, Command, CommandObject
from aiogram.fsm.context import FSMContext
from aiogram.types import Message, CallbackQuery, ChatMemberUpdated

import db
import kb
import config
import gifts_catalog as gc
import helpers as h
from handlers import contests, auction_nft

router = Router()

LINE = "━━━━━━━━━━━━━━━━━━"


async def build_welcome(uid: int) -> str:
    u = await db.get_user(uid)
    som = gc.fmt_som(u["som_balance"] if u else 0)
    stars = u["stars"] if u else 0
    pay_ch = (await db.get_setting("pay_channel") or "").strip()
    ch_line = f"{pay_ch} orqali buyurtmalar va to'lovlarni kuzatishingiz mumkin" if pay_ch else f"{config.OFFICIAL_CHANNEL} — rasmiy kanalimiz"
    return (
        f"<blockquote>{h.pe('🏆')} <b>Eng tezkor, sifatli va ishonchli xizmatlardan foydalaning!</b></blockquote>\n"
        f"<blockquote>{h.pe('👤')} <b>Sizning ID:</b> <code>{uid}</code>\n"
        f"{h.pe('💵')} <b>So'm hisobingiz:</b> {som} so'm\n"
        f"{h.pe('⭐')} <b>Stars balansingiz:</b> {stars} Stars</blockquote>\n"
        f"<blockquote>{h.pe('📢')} {h.esc(ch_line)}</blockquote>\n\n"
        f"{h.pe('✨')} <b>Bot va Web Ilova imkoniyatlari:</b>\n"
        f"• {h.pe('🎁')} <b>Do'kon:</b> Gift (3 000+), Stars (11 000+), Premium (+bonus), NFT (80 000+)\n"
        f"• {h.pe('🔨')} <b>Auksion:</b> Jonli stavkalar va yutuqlar\n"
        f"• {h.pe('👑')} <b>NFT Batl</b> va {h.pe('🎙')} <b>Ovoz Battle</b> + {h.pe('⏳')} Vaqt nazorati\n"
        f"• {h.pe('🎉')} <b>Konkurslar</b> va {h.pe('⭐')} Referaldan Stars ishlash\n"
        f"• {h.pe('🚀')} <b>Web Ilova</b> — hammasi bitta zamonaviy oynada!"
    )


@router.chat_member()
async def on_chat_member(event: ChatMemberUpdated, bot: Bot):
    """Real-time detection when a user leaves or rejoins a mandatory channel/group."""
    ch_title = await h.is_mandatory_channel(event.chat.id)
    if ch_title is None:
        return
    uid = event.new_chat_member.user.id
    h.invalidate_channel_user(uid, event.chat.id)
    status = event.new_chat_member.status
    is_member = status in ("creator", "administrator", "member") or (
        status == "restricted" and getattr(event.new_chat_member, "is_member", False)
    )
    if not is_member:
        await h.clawback_referral(bot, uid, ch_title)


@router.message(CommandStart())
async def start(m: Message, state: FSMContext, command: CommandObject, bot: Bot):
    await state.clear()
    arg = command.args or ""
    mt = re.fullmatch(r"v(\d+)_(\d+)", arg)
    if mt:
        return await contests.vote_link(m, bot, int(mt.group(1)), int(mt.group(2)))
    mt = re.fullmatch(r"j(\d+)", arg)
    if mt:
        return await contests.join_link(m, bot, int(mt.group(1)))
    mt = re.fullmatch(r"auc(\d+)", arg)
    if mt:
        return await auction_nft.start_auc_link(m, int(mt.group(1)))
    mt = re.fullmatch(r"nv(\d+)_(\d+)", arg)
    if mt:
        return await auction_nft.start_nft_vote_link(m, bot, int(mt.group(1)), int(mt.group(2)))
    mt = re.fullmatch(r"nj(\d+)", arg)
    if mt:
        return await auction_nft.start_nft_join_link(m, state, int(mt.group(1)))
    await m.answer(await build_welcome(m.from_user.id), reply_markup=await h.menu_for(m.from_user.id))


@router.message(Command("app"))
async def open_app(m: Message):
    if not config.WEBAPP_URL:
        return await m.answer("ℹ️ Web Ilova hozircha faqat serverda (HTTPS manzil bilan) ishlaydi.")
    await m.answer(
        "🚀 <b>Ovoz Battle &amp; Stars — Web Ilova</b>\n\n"
        "Barcha funksiyalar (Balans, Ovoz Battle, Konkurslar, Reyting, Random Son) bitta zamonaviy ilovada 👇",
        reply_markup=kb.markup([[kb.ib("🚀 Web Ilovani ochish", web_app=config.WEBAPP_URL, style=kb.SUCCESS)]]),
    )


@router.message(Command("cancel"))
async def cancel(m: Message, state: FSMContext):
    await state.clear()
    await m.answer("❌ Bekor qilindi.", reply_markup=await h.menu_for(m.from_user.id))


@router.callback_query(F.data == "cancel")
async def cancel_cb(cb: CallbackQuery, state: FSMContext):
    await state.clear()
    await h.safe_edit(cb.message, "❌ Bekor qilindi.")
    await cb.answer()


@router.callback_query(F.data == "check_sub")
async def check_sub(cb: CallbackQuery, bot: Bot):
    if await h.missing_channels(bot, cb.from_user.id, use_cache=False):
        await cb.answer("❌ Siz hali hamma kanalga obuna bo'lmadingiz!", show_alert=True)
        return
    await h.credit_referral(bot, cb.from_user.id)
    try:
        await cb.message.delete()
    except Exception:
        pass
    await cb.message.answer(await build_welcome(cb.from_user.id), reply_markup=await h.menu_for(cb.from_user.id))
    await cb.answer()


# ---------- Shaxsiy kabinet ----------
async def _build_cabinet(uid: int, bot: Bot):
    u = await db.get_user(uid)
    me = await h.bot_username(bot)
    link = f"https://t.me/{me}?start=ref_{uid}"
    base = await h.base_reward()
    if h.boost_active(u):
        days = max(1, int((u["boost_until"] - time.time()) // 86400) + 1)
        boost = f"Mavjud ✅ ({u['boost_value']} Stars, {days} kun qoldi)"
        reward = u["boost_value"]
    else:
        boost = f"Mavjud emas (Oddiy: {base} Stars)"
        reward = base
    rs = await h.get_referral_summary(uid)
    uname_line = f" (@{u['username']})" if u["username"] else ""
    text = (
        f"{h.pe('👤')} <b>Shaxsiy kabinet</b>\n\n"
        f"<blockquote>"
        f"👤 <b>Profil:</b> {h.esc(u['full_name'])}{h.esc(uname_line)}\n"
        f"🆔 <b>Sizning ID:</b> <code>{uid}</code>\n"
        f"💵 <b>So'm hisobingiz:</b> {gc.fmt_som(u['som_balance'])} so'm\n"
        f"⭐ <b>Stars balansingiz:</b> {u['stars']} Stars (jami: {u['earned']})\n"
        f"⚡ <b>Faol Boost:</b> {boost}"
        f"</blockquote>\n\n"
        f"<blockquote>"
        f"📊 <b>Referal statistikasi:</b>\n"
        f"• 👥 Jami taklif qilganlar: <b>{rs['total']} ta</b>\n"
        f"• ✅ Faol (kanalda qolgan): <b>{rs['active_count']} ta</b>\n"
        f"• 🚪 Chiqib ketgan: <b>{rs['left_count']} ta</b>\n"
        f"• ⏳ Kutilmoqda (obuna emas): <b>{rs['pending_count']} ta</b>"
        f"</blockquote>\n\n"
        f"🔗 <b>Taklif havolangiz:</b>\n<code>{link}</code>\n\n"
        f"Har bir faol do'st uchun ⭐ <b>{reward} Stars</b>. Do'st majburiy kanaldan chiqib ketsa Stars qaytariladi."
    )
    share = f"https://t.me/share/url?url={quote(link)}&text={quote('⭐ Telegram Stars ishlash uchun botga qo`shiling!')}"
    mk = kb.markup([
        [kb.ib("🚀 Do'stlarga ulashish", url=share, style=kb.SUCCESS)],
        [kb.ib(f"👥 Taklif qilganlar ({rs['total']})", cb="my_refs:all", style=kb.PRIMARY),
         kb.ib(f"🚪 Chiqib ketgan ({rs['left_count']})", cb="my_refs:left", style=kb.DANGER)],
    ])
    return text, mk


@router.message(F.text.in_(kb.both(kb.BTN_CAB)))
async def cabinet(m: Message, state: FSMContext, bot: Bot):
    await state.clear()
    text, mk = await _build_cabinet(m.from_user.id, bot)
    await m.answer(text, reply_markup=mk)


@router.callback_query(F.data == "cab_back")
async def cabinet_back(cb: CallbackQuery, bot: Bot):
    text, mk = await _build_cabinet(cb.from_user.id, bot)
    await h.safe_edit(cb.message, text, mk)
    await cb.answer()


@router.callback_query(F.data.startswith("my_refs:"))
async def my_referrals_cb(cb: CallbackQuery):
    mode = cb.data.split(":", 1)[1]
    rs = await h.get_referral_summary(cb.from_user.id)
    if mode == "left":
        items = rs["left"]
        title = f"🚪 <b>Majburiy kanaldan chiqib ketgan referallaringiz ({len(items)})</b>"
    elif mode == "active":
        items = rs["active"]
        title = f"✅ <b>Faol referallaringiz ({len(items)})</b>"
    else:
        mode = "all"
        items = rs["all"]
        title = f"👥 <b>Siz taklif qilganlar ro'yxati ({len(items)})</b>"

    if not items:
        body = "<i>Bu ro'yxat hozircha bo'sh.</i>"
    else:
        lines = []
        for i, r in enumerate(items[:30], 1):
            un = f"@{r['username']}" if r["username"] else "username yo'q"
            if r["credited"] == 1:
                st = "✅ Faol"
            elif r["credited"] == -1:
                ch = f" ({h.esc(r['left_channel'])})" if r["left_channel"] else ""
                tm = f" • {h.fmt_ts(r['left_at'])}" if r["left_at"] else ""
                st = f"🚪 Chiqib ketgan{ch}{tm}"
            else:
                st = "⏳ Obuna emas"
            lines.append(f"{i}. {h.user_link(r['id'], r['full_name'])} — <b>{h.esc(un)}</b> (<code>{r['id']}</code>)\n   └ {st}")
        body = "\n".join(lines)
        if len(items) > 30:
            body += f"\n\n<i>...va yana {len(items) - 30} ta (batafsil ro'yxat Web Ilovada).</i>"

    mk = kb.markup([
        [kb.ib(f"👥 Hammasi ({rs['total']})", cb="my_refs:all", style=kb.PRIMARY if mode == "all" else None),
         kb.ib(f"✅ Faol ({rs['active_count']})", cb="my_refs:active", style=kb.SUCCESS if mode == "active" else None)],
        [kb.ib(f"🚪 Chiqib ketgan ({rs['left_count']})", cb="my_refs:left", style=kb.DANGER if mode == "left" else None),
         kb.ib("⬅️ Kabinet", cb="cab_back")],
    ])
    await h.safe_edit(cb.message, f"{title}\n\n{body}", mk)
    await cb.answer()


# ---------- Balans ----------
@router.message(F.text.in_(kb.both(kb.BTN_BAL)))
async def balance(m: Message, state: FSMContext):
    await state.clear()
    u = await db.get_user(m.from_user.id)
    text = (
        "💰 <b>Balans</b>\n\n"
        f"💵 <b>So'm hisobingiz:</b> {gc.fmt_som(u['som_balance'])} so'm\n"
        f"⭐ <b>Yechib olish mumkin:</b> {u['stars']} Stars\n\n"
        f"👥 <b>Taklif qilinganlar:</b> {u['referrals']}\n"
        f"🏅 <b>Jami ishlab topilgan:</b> {u['earned']} Stars"
    )
    mk = kb.markup([
        [kb.ib("💳 Hisob to'ldirish", cb="go_topup", style=kb.DANGER),
         kb.ib("🎁 Gift olish", cb="g_shop", style=kb.SUCCESS)],
        [kb.ib("💸 Stars yechish", cb="withdraw", style=kb.PRIMARY)],
    ])
    await m.answer(text, reply_markup=mk)


@router.callback_query(F.data == "withdraw")
async def withdraw(cb: CallbackQuery, bot: Bot):
    u = await db.get_user(cb.from_user.id)
    min_w = int(await db.get_setting("min_withdraw"))
    if u["stars"] < min_w:
        await cb.answer(f"❗ Minimal yechib olish: {min_w} Stars.\nSizda: {u['stars']} Stars", show_alert=True)
        return
    amount = u["stars"]
    if not await db.exec_rc("UPDATE users SET stars=stars-? WHERE id=? AND stars>=?", (amount, u["id"], amount)):
        await cb.answer("❗ Xatolik, qayta urinib ko'ring.", show_alert=True)
        return
    wid = await db.execute("INSERT INTO withdrawals(user_id,amount,created_at) VALUES(?,?,?)",
                           (u["id"], amount, int(time.time())))
    await cb.answer("✅ So'rov yuborildi!", show_alert=True)
    await cb.message.answer(f"✅ <b>So'rovingiz qabul qilindi!</b>\n\n⭐ {amount} Stars yechib olish uchun adminga yuborildi (#{wid}).\n"
                            "To'lov amalga oshirilgach xabar beramiz.")
    text = (f"💸 <b>Yangi yechib olish so'rovi #{wid}</b>\n\n👤 {h.user_link(u['id'], u['full_name'])}"
            f"{' (@' + u['username'] + ')' if u['username'] else ''}\n🆔 <code>{u['id']}</code>\n⭐ <b>{amount} Stars</b>")
    mk = kb.markup([[kb.ib("✅ To'landi", cb=f"wd_ok:{wid}", style=kb.SUCCESS),
                     kb.ib("❌ Rad etish", cb=f"wd_no:{wid}", style=kb.DANGER)]])
    for aid in await h.all_admins():
        try:
            await bot.send_message(aid, text, reply_markup=mk)
        except Exception:
            pass


# ---------- Reyting ----------
async def build_rating():
    reward = await db.get_setting("ref_reward")
    rows = await db.fetchall(
        "SELECT referrer, COUNT(*) c FROM referral_log WHERE ts>=? GROUP BY referrer ORDER BY c DESC LIMIT 10",
        (int(time.time()) - 7 * 86400,))
    if rows:
        lines = []
        for i, r in enumerate(rows):
            u = await db.get_user(r["referrer"])
            lines.append(f"{h.medal(i)} {h.esc(u['full_name']) if u else r['referrer']} — <b>{r['c']} ta</b>")
        body = "\n".join(lines)
    else:
        body = "<i>Hozircha reyting bo'sh. Birinchi bo'lib do'stlaringizni taklif qiling!</i>"
    text = (f"🏆 <b>ENG FAOL DO'ST TAKLIF QILGANLAR REYTINGI (1 HAFTALIK)</b> 🏆\n\n{LINE}\n{body}\n{LINE}\n\n"
            f"🔗 Do'stlaringizni taklif qiling va reytingda yuqoriga ko'tariling!\n"
            f"Har bir yangi do'st uchun — ⭐ <b>{reward} Stars</b>")
    return text, kb.markup([[kb.ib("🔥 TOP-10 Batl Kanallar", cb="top_channels")]])


@router.message(F.text.in_(kb.both(kb.BTN_RATE)))
async def rating(m: Message, state: FSMContext):
    await state.clear()
    text, mk = await build_rating()
    await m.answer(text, reply_markup=mk)


@router.callback_query(F.data == "rating")
async def rating_cb(cb: CallbackQuery):
    text, mk = await build_rating()
    await h.safe_edit(cb.message, text, mk)
    await cb.answer()


# ---------- Top kanallar ----------
async def build_top():
    rows = await db.fetchall(
        "SELECT bc.chat_id, bc.title, bc.username, COUNT(b.id) c FROM battles b "
        "JOIN bot_channels bc ON bc.chat_id=b.chat_id "
        "GROUP BY bc.chat_id, bc.title, bc.username ORDER BY c DESC LIMIT 10")
    if rows:
        lines = []
        for i, r in enumerate(rows):
            if r["username"]:
                name = f'<a href="https://t.me/{r["username"]}">{h.esc(r["title"])}</a> (@{r["username"]})'
            else:
                name = h.esc(r["title"])
            lines.append(f"{h.medal(i)} {name} — <b>{r['c']} ta batl</b> ⚔️")
        body = "\n".join(lines)
    else:
        body = "<i>Hozircha batl o'tkazgan kanallar yo'q.</i>"
    text = (f"{h.pe('🔥')} <b>TOP-10 ENG KO'P OVOZ BATL O'TKAZGAN KANALLAR</b> {h.pe('🔥')}\n\n{LINE}\n{body}\n{LINE}\n\n"
            "💡 <i>Kanalingizga botni admin qilib, #ovozbatl deb yozing va reytingda yetakchi bo'ling!</i>")
    return text, kb.markup([[kb.ib("🔄 Yangilash", cb="top_channels")],
                            [kb.ib("👥 Do'st taklif qilganlar", cb="rating")]])


@router.message(F.text.in_(kb.both(kb.BTN_TOP)))
async def top_channels(m: Message, state: FSMContext):
    await state.clear()
    text, mk = await build_top()
    await m.answer(text, reply_markup=mk)


@router.callback_query(F.data == "top_channels")
async def top_channels_cb(cb: CallbackQuery):
    text, mk = await build_top()
    await h.safe_edit(cb.message, text, mk)
    await cb.answer("🔄 Yangilandi")


# ---------- To'lov kanali ----------
@router.message(F.text.in_(kb.both(kb.BTN_PAY)))
async def pay_channel(m: Message, state: FSMContext):
    await state.clear()
    ch = (await db.get_setting("pay_channel")).strip()
    if not ch:
        await m.answer("💳 <b>RASMIY TO'LOV KANALI</b>\n\nTo'lov kanali hali sozlanmagan.")
        return
    uname = ch.lstrip("@")
    text = ("💳 <b>RASMIY TO'LOV KANALI</b>\n\nBarcha Stars yechish so'rovlari va to'lov hisobotlari ushbu kanalda "
            f"e'lon qilib boriladi:\n👉 @{uname}\n\nQuyidagi tugma orqali to'lov kanalimizga obuna bo'lishingiz mumkin 👇")
    await m.answer(text, reply_markup=kb.markup([[kb.ib("📢 To'lov kanaliga o'tish", url=f"https://t.me/{uname}")]]))


# ---------- Bot haqida ----------
@router.message(F.text.in_(kb.both(kb.BTN_ABOUT)))
async def about(m: Message, state: FSMContext):
    await state.clear()
    reward = await db.get_setting("ref_reward")
    min_w = await db.get_setting("min_withdraw")
    await m.answer(
        f"{h.pe('🟣')} <b>Bot haqida</b>\n\n"
        "<blockquote>✨ <b>Ushbu bot orqali siz:</b>\n"
        "• ⭐ Do'stlarni taklif qilib Stars ishlashingiz (diqqat: do'st majburiy kanaldan chiqib ketsa Stars qaytariladi);\n"
        "• 🎁 Gift (3 000+), Stars (11 000+), Premium (+Gift bonus), NFT (80 000+) olishingiz;\n"
        "• 🔨 Jonli Auksionlarda qatnashishingiz;\n"
        "• 👑 NFT Batl, 🎙 Ovoz Battle va 🎉 Konkurslar o'tkazishingiz mumkin!</blockquote>\n\n"
        f"⭐ <b>Referal tizimi:</b> har do'st uchun <b>{reward} Stars</b> (min yechish: <b>{min_w} Stars</b>)\n"
        f"📢 <b>Rasmiy kanal:</b> {h.esc(config.OFFICIAL_CHANNEL)}\n"
        f"👤 <b>Bot egasi / Admin:</b> {h.esc(config.BOT_OWNER)}"
    )


# ---------- Konkurs bo'limi ----------
@router.message(F.text.in_(kb.both(kb.BTN_CONTEST)))
async def contest_section(m: Message, state: FSMContext):
    await state.clear()
    await m.answer("🎉 <b>Konkurs &amp; Batl Bo'limi</b>\n\nQuyidagilardan birini tanlang 👇", reply_markup=kb.contest_menu())
