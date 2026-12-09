import random
import re

from aiogram import Router, F
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import Message, CallbackQuery

import kb
import helpers as h

router = Router()
rnd = random.SystemRandom()


class Rnd(StatesGroup):
    range = State()
    items = State()
    count = State()


def menu_kb():
    return kb.markup([
        [kb.ib("🔢 Oraliqdan son tanlash", cb="rnd_range", style=kb.SUCCESS)],
        [kb.ib("📝 Ro'yxatdan g'olib tanlash", cb="rnd_list", style=kb.PRIMARY)],
        [kb.ib("🪙 Tanga tashlash", cb="rnd_coin"), kb.ib("🎲 Kub tashlash", cb="rnd_dice")],
    ])


MENU_TEXT = "🎲 <b>Random Son</b>\n\nNimani tasodifiy tanlashni xohlaysiz? O'zingiz tanlang 👇"


@router.message(F.text.in_(kb.both(kb.BTN_RANDOM)))
async def menu(m: Message, state: FSMContext):
    await state.clear()
    await m.answer(MENU_TEXT, reply_markup=menu_kb())


# ---------- oraliqdan son ----------
@router.callback_query(F.data == "rnd_range")
async def ask_range(cb: CallbackQuery, state: FSMContext):
    await state.set_state(Rnd.range)
    await cb.message.answer("🔢 Oraliq va nechta son kerakligini yuboring:\n<code>MIN MAX SONI</code>\n\n"
                            "Masalan: <code>1 100</code> — bitta son\n<code>1 100 5</code> — 5 ta turli son",
                            reply_markup=kb.cancel_kb())
    await cb.answer()


def draw(lo, hi, cnt):
    if cnt == 1:
        return [rnd.randint(lo, hi)]
    return rnd.sample(range(lo, hi + 1), cnt)


def range_result(lo, hi, cnt):
    nums = draw(lo, hi, cnt)
    body = f"<b>{nums[0]}</b>" if cnt == 1 else "\n".join(f"{i}. <b>{n}</b>" for i, n in enumerate(nums, 1))
    text = f"🎲 <b>Random natija</b> ({lo}–{hi})\n\n{body}"
    return text, kb.markup([[kb.ib("🔄 Yana", cb=f"rr:{lo}:{hi}:{cnt}", style=kb.SUCCESS)]])


@router.message(Rnd.range, F.text)
async def got_range(m: Message, state: FSMContext):
    p = [int(x) for x in re.findall(r"-?\d+", m.text)]
    if len(p) not in (2, 3):
        return await m.answer("❗ Format: <code>MIN MAX</code> yoki <code>MIN MAX SONI</code>", reply_markup=kb.cancel_kb())
    lo, hi = p[0], p[1]
    cnt = p[2] if len(p) == 3 else 1
    if lo > hi or hi - lo > 10 ** 12:
        return await m.answer("❗ MIN MAX dan kichik bo'lishi va oraliq juda katta bo'lmasligi kerak.", reply_markup=kb.cancel_kb())
    if not 1 <= cnt <= min(100, hi - lo + 1):
        return await m.answer(f"❗ Soni 1 dan {min(100, hi - lo + 1)} gacha bo'lishi kerak.", reply_markup=kb.cancel_kb())
    await state.clear()
    text, mk = range_result(lo, hi, cnt)
    await m.answer(text, reply_markup=mk)


@router.callback_query(F.data.startswith("rr:"))
async def again_range(cb: CallbackQuery):
    _, lo, hi, cnt = cb.data.split(":")
    text, mk = range_result(int(lo), int(hi), int(cnt))
    await h.safe_edit(cb.message, text, mk)
    await cb.answer("🎲")


# ---------- ro'yxatdan tanlash ----------
@router.callback_query(F.data == "rnd_list")
async def ask_list(cb: CallbackQuery, state: FSMContext):
    await state.set_state(Rnd.items)
    await cb.message.answer("📝 Variantlar ro'yxatini yuboring (ismlar, raqamlar — har birini yangi qatordan yoki vergul bilan):\n"
                            "<code>Ali\nVali\nSardor</code>", reply_markup=kb.cancel_kb())
    await cb.answer()


@router.message(Rnd.items, F.text)
async def got_items(m: Message, state: FSMContext):
    items = [x.strip() for x in re.split(r"\n|,", m.text) if x.strip()]
    if len(items) < 2:
        return await m.answer("❗ Kamida 2 ta variant yuboring.", reply_markup=kb.cancel_kb())
    await state.update_data(items=items[:500])
    await state.set_state(Rnd.count)
    await m.answer(f"✅ {min(len(items), 500)} ta variant qabul qilindi.\n\n🏅 Nechta g'olib tanlansin? (1–{min(len(items), 500)})",
                   reply_markup=kb.cancel_kb())


@router.message(Rnd.count, F.text)
async def got_count(m: Message, state: FSMContext):
    d = await state.get_data()
    n = len(d["items"])
    if not m.text.strip().isdigit() or not 1 <= int(m.text) <= n:
        return await m.answer(f"❗ 1 dan {n} gacha son yuboring.", reply_markup=kb.cancel_kb())
    win = rnd.sample(d["items"], int(m.text))
    await m.answer("🏆 <b>Tasodifiy tanlangan:</b>\n\n" + "\n".join(f"{i}. <b>{h.esc(w)}</b>" for i, w in enumerate(win, 1)))
    await state.set_state(Rnd.count)


# ---------- tanga / kub ----------
@router.callback_query(F.data == "rnd_coin")
async def coin(cb: CallbackQuery):
    r = rnd.choice(["🦅 Gerb", "🔢 Raqam"])
    await h.safe_edit(cb.message, f"🪙 <b>Tanga tashlandi:</b> {r}", kb.markup([[kb.ib("🔄 Yana", cb="rnd_coin", style=kb.SUCCESS)]]))
    await cb.answer(r)


@router.callback_query(F.data == "rnd_dice")
async def dice(cb: CallbackQuery):
    n = rnd.randint(1, 6)
    await h.safe_edit(cb.message, f"🎲 <b>Kub tashlandi:</b> {n}", kb.markup([[kb.ib("🔄 Yana", cb="rnd_dice", style=kb.SUCCESS)]]))
    await cb.answer(str(n))
