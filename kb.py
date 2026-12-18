from aiogram.types import KeyboardButton, ReplyKeyboardMarkup, InlineKeyboardButton, InlineKeyboardMarkup, WebAppInfo

import json
import os

from dotenv import load_dotenv

import config

load_dotenv()

PRIMARY, SUCCESS, DANGER = "primary", "success", "danger"  # ko'k, yashil, qizil

# emoji.json: {"👤": "premium_emoji_id", ...} — tugma matni shu emoji bilan boshlansa, premium emoji qo'yiladi
_EMOJI = {}
try:
    with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "emoji.json"), encoding="utf-8") as _f:
        for _k, _v in json.load(_f).items():
            if _v and not _k.startswith("_"):
                _EMOJI[_k.replace("\ufe0f", "")] = str(_v).strip()
except Exception:
    pass

if os.getenv("PREMIUM_EMOJI", "1") == "0":  # .env: PREMIUM_EMOJI=0 — oddiy emojiga qaytarish
    _EMOJI = {}


def _icon(text):
    parts = text.split(" ", 1)
    cid = _EMOJI.get(parts[0].replace("\ufe0f", ""))
    if cid and len(parts) == 2:
        return cid, parts[1]
    return None, text


def both(text):
    """Reply tugma bosilganda Telegram faqat matnni yuboradi (premium emoji matnda bo'lmaydi) — ikkala variantni qabul qilamiz."""
    return {text, _icon(text)[1]}


def rb(text, style=None, web_app=None):
    icon, text = _icon(text)
    d = {"text": text}
    if icon:
        d["icon_custom_emoji_id"] = icon
    if style:
        d["style"] = style
    if web_app:
        d["web_app"] = WebAppInfo(url=web_app)
    return KeyboardButton(**d)


def ib(text, cb=None, url=None, style=None, web_app=None):
    icon, text = _icon(text)
    d = {"text": text}
    if icon:
        d["icon_custom_emoji_id"] = icon
    if cb:
        d["callback_data"] = cb
    if url:
        d["url"] = url
    if style:
        d["style"] = style
    if web_app:
        d["web_app"] = WebAppInfo(url=web_app)
    return InlineKeyboardButton(**d)


def markup(rows):
    return InlineKeyboardMarkup(inline_keyboard=rows)


BTN_APP = "🚀 Web Ilova"
BTN_CAB = "👤 Shaxsiy kabinet"
BTN_BAL = "💰 Balans"
BTN_TOPUP = "💳 Hisob to'ldirish"
BTN_GIFT = "🎁 Gift olish"
BTN_RATE = "🏆 Reyting"
BTN_TOP = "🔥 Top Kanallar"
BTN_PAY = "📢 To'lov kanali"
BTN_ABOUT = "🟣 Bot haqida"
BTN_CONTEST = "🎉 Konkurs yaratish"
BTN_BTIME = "⏳ Batl vaqti"
BTN_RANDOM = "🎲 Random Son"


BTN_ADMIN = "🛠 Admin panel"
A_STATS = "📊 Statistika"
A_BC = "📢 Xabar yuborish"
A_CH = "📡 Majburiy kanallar"
A_ADM = "👮 Adminlar"
A_PAY = "💳 To'lov kanalini o'zgartirish"
A_PAYCARD = "💵 To'lov kartasi"
A_SOM = "💰 So'm balans berish"
A_TOPUPS = "📥 To'ldirishlar"
A_GIFTS = "🎁 Gift buyurtmalar"
A_BTIME = "⏳ Batllar vaqti"
A_SET = "⚙️ Sozlamalar"
A_BOOST = "⚡ Boost berish"
A_WD = "💸 So'rovlar"
A_BAN = "🚫 Ban / Unban"
A_HOME = "🏠 Asosiy menyu"


def main_menu(admin=False):
    rows = []
    if config.WEBAPP_URL:
        rows.append([rb(BTN_APP, SUCCESS, web_app=config.WEBAPP_URL)])
    rows.extend([
        [rb(BTN_TOPUP, DANGER), rb(BTN_GIFT, SUCCESS)],
        [rb(BTN_CAB, PRIMARY), rb(BTN_BAL, SUCCESS)],
        [rb(BTN_CONTEST, SUCCESS), rb(BTN_BTIME, PRIMARY)],
        [rb(BTN_RATE, SUCCESS), rb(BTN_TOP, PRIMARY)],
        [rb(BTN_PAY, PRIMARY), rb(BTN_ABOUT, PRIMARY)],
        [rb(BTN_RANDOM, PRIMARY)],
    ])
    if admin:
        rows.append([rb(BTN_ADMIN, DANGER)])
    return ReplyKeyboardMarkup(resize_keyboard=True, keyboard=rows)


def admin_menu():
    return ReplyKeyboardMarkup(resize_keyboard=True, keyboard=[
        [rb(A_STATS, PRIMARY), rb(A_BC, SUCCESS)],
        [rb(A_TOPUPS, DANGER), rb(A_GIFTS, SUCCESS)],
        [rb(A_SOM, SUCCESS), rb(A_PAYCARD, PRIMARY)],
        [rb(A_BTIME, PRIMARY), rb(A_WD, PRIMARY)],
        [rb(A_CH, PRIMARY), rb(A_ADM, PRIMARY)],
        [rb(A_PAY, SUCCESS), rb(A_SET, SUCCESS)],
        [rb(A_BOOST, PRIMARY), rb(A_BAN, DANGER)],
        [rb(A_HOME, DANGER)],
    ])


def contest_menu():
    return markup([
        [ib("🎉 Konkurs yaratish (Botda)", cb="c_new", style=SUCCESS)],
        [ib("🎙 Ovoz Battle (Kanalda #ovozbatl)", cb="c_ovoz_info")],
        [ib("⚔️ 1 vs 1 Batl yaratish", cb="b_new", style=PRIMARY)],
        [ib("⏳ Batl vaqtini nazorat qilish", cb="bt_list", style=SUCCESS)],
        [ib("🔥 TOP-10 Batl Kanallar", cb="top_channels")],
    ])


def cancel_kb():
    return markup([[ib("❌ Bekor qilish", cb="cancel", style=DANGER)]])
