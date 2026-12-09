# Ovoz Battle / Stars Referral Bot

aiogram 3 + PostgreSQL / SQLite. Rangli tugmalar (ko'k / yashil / qizil) — Telegram Bot API `style` maydoni orqali.

## Lokal ishga tushirish
```bash
pip install -r requirements.txt
python main.py
```
`.env` faylida `BOT_TOKEN` va `ADMIN_IDS` (vergul bilan) bo'ladi. Lokal rejimda `DATABASE_URL` bo'lmasa avtomatik `bot.db` (SQLite) ishlaydi.

## Admin panel — menyudagi «🛠 Admin panel» tugmasi yoki /admin
Statistika, xabar yuborish, majburiy kanallar (qo'shish/o'chirish), adminlar, to'lov kanali,
sozlamalar (taklif uchun Stars, minimal yechish, batl davomiyligi), Boost berish, so'rovlar, Ban/Unban.

## Ovoz batl
Botni kanalga admin qiling va kanalda yozing: `#ovozbatl Ali vs Vali`

---

## Render BEPUL serveriga qo'yish (ma'lumotlar o'chib ketmasligi uchun)

Render'ning bepul (Free) serverida fayl tizimi vaqtinchalik bo'ladi — server qayta ishga tushganda oddiy `bot.db` o'chib ketadi.
Shuning uchun loyiha **tashqi bepul PostgreSQL** (masalan, **Neon.tech** — muddatsiz bepul) bilan ishlaydigan qilib sozlangan:

### 1. Bepul doimiy PostgreSQL bazasi oling (Neon.tech)
1. [neon.tech](https://neon.tech) saytiga kiring (bepul, karta so'ramaydi, 30 kunda o'chib ketmaydi).
2. Yangi loyiha yarating va **Connection string** (`postgresql://...`) ni nusxalab oling.

### 2. Kodni GitHub'ga yuklang
```bash
git init
git add .
git commit -m "Deploy to Render free tier"
# GitHub'da yangi repo ochib push qiling
```
(`.env` va `*.db` fayllar `.gitignore` da — GitHub'ga yuklanmaydi.)

### 3. Render'da ishga tushiring
1. [render.com](https://render.com) → **New** → **Blueprint** (yoki **Web Service**) → GitHub reponi tanlang (`render.yaml` avtomatik `plan: free` ni qo'llaydi).
2. **Environment Variables** bo'limiga qo'shing:
   - `BOT_TOKEN` = BotFather'dan olingan token
   - `ADMIN_IDS` = admin Telegram ID (masalan `8783600599`)
   - `DATABASE_URL` = Neon'dan olingan `postgresql://...` manzil
3. Deploy tugagach bot avtomatik **Webhook** rejimida ishlaydi (`RENDER_EXTERNAL_URL` orqali), qotmasdan va `getUpdates` to'qnashuvisiz ishlaydi.

### 4. Har 5 daqiqada «Men ishlayapman» keep-alive
- Botning o'zi har 5 daqiqada (`KEEP_ALIVE_INTERVAL=300`) `/ping?msg=men_ishlayapman` ga so'rov yuborib turadi va `/`, `/ping`, `/health` manzillari `"Men ishlayapman"` javobini qaytaradi.
- Render bepul serveri 15 daqiqada uxlab qolmasligi uchun **tashqi ping** ham qo'shish tavsiya etiladi (100% kafolat):
  - **1-usul (tayyor GitHub Actions):** GitHub repo → *Settings → Secrets and variables → Actions → Variables* → `RENDER_APP_URL` ga Render URL'ingizni yozing (masalan `https://ovoz-battle-bot.onrender.com`). `.github/workflows/keepalive.yml` har 5 daqiqada ping yuboradi.
  - **2-usul (cron-job.org / UptimeRobot):** Bepul monitor qo'shib har 5 daqiqada `https://SIZNING-APP.onrender.com/ping` manzilini ping qildiring.

---

## Premium emoji (tugmalarda)
1. Botga admin sifatida `/emojiid` yozing, keyin premium emoji(lar) yuboring — bot ID va tayyor JSON qaytaradi.
2. `emoji.json` da shu emoji qarshisiga ID ni yozing, botni qayta ishga tushiring.
