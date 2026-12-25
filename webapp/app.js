(() => {
  const tg = window.Telegram && window.Telegram.WebApp ? window.Telegram.WebApp : null;
  if (tg) {
    tg.ready();
    tg.expand();
    try {
      tg.setHeaderColor('#070b14');
      tg.setBackgroundColor('#070b14');
    } catch (_) {}
  }

  const startParam = (tg && tg.initDataUnsafe && tg.initDataUnsafe.start_param) || '';
  const state = {
    tab: startParam.startsWith('auc_') ? 'arena' : 'cabinet',
    shopTab: 'gifts',
    arenaTab: startParam.startsWith('auc_') ? 'auctions' : 'battles',
    contestSub: 'contests',
    battleFilter: 'active',
    nftFilter: 'active',
    aucFilter: 'active',
    contestFilter: 'active',
    showBattleForm: false,
    showNftForm: false,
    showAucForm: false,
    showContestForm: false,
    showTopupForm: false,
    selectedGift: null,
    selectedShopKey: null,
    refFilter: 'all',
    joinNftId: null,
    joinNftEmoji: '💎',
    data: null,
    emojiJsonCache: new Map(),
    rndResult: null,
    rndListResult: null,
    rndCoin: null,
    rndDice: null,
  };

  function fmtSom(n) {
    return String(Math.round(Number(n) || 0)).replace(/\B(?=(\d{3})+(?!\d))/g, ' ');
  }

  function fmtPrice(amount, cur) {
    return cur === 'stars' ? `${amount} ⭐` : `${fmtSom(amount)} so'm`;
  }

  const $ = (id) => document.getElementById(id);

  function haptic(type = 'light') {
    try {
      if (!tg || !tg.HapticFeedback) return;
      if (type === 'success' || type === 'error' || type === 'warning') {
        tg.HapticFeedback.notificationOccurred(type);
      } else {
        tg.HapticFeedback.impactOccurred(type);
      }
    } catch (_) {}
  }

  let toastTimer = null;
  function showToast(msg) {
    const el = $('toast');
    el.textContent = msg;
    el.classList.remove('hidden');
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => el.classList.add('hidden'), 3000);
  }

  function esc(str) {
    return String(str || '').replace(/[&<>"']/g, (c) => (
      { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]
    ));
  }

  function pe(emoji, cls = '') {
    return `<span class="pe ${cls}" data-emoji="${esc(emoji)}">${esc(emoji)}</span>`;
  }

  function openLink(url) {
    if (!url) return;
    if (tg && url.startsWith('https://t.me/')) {
      tg.openTelegramLink(url);
    } else if (tg) {
      tg.openLink(url);
    } else {
      window.open(url, '_blank', 'noopener');
    }
  }

  async function api(path, opts = {}) {
    const headers = Object.assign({}, opts.headers || {}, {
      'X-Telegram-Init-Data': tg ? tg.initData : '',
    });
    if (opts.body && typeof opts.body === 'object') {
      headers['Content-Type'] = 'application/json';
      opts.body = JSON.stringify(opts.body);
    }
    const res = await fetch(path, Object.assign({}, opts, { headers }));
    const data = await res.json().catch(() => ({ ok: false, error: 'Server xatoligi' }));
    if (!res.ok || data.ok === false) {
      const err = new Error(data.error || `HTTP ${res.status}`);
      err.payload = data;
      err.status = res.status;
      throw err;
    }
    return data;
  }

  async function loadEmojiJson(eid) {
    if (state.emojiJsonCache.has(eid)) return state.emojiJsonCache.get(eid);
    const p = fetch(`/api/emoji/${eid}`)
      .then(async (r) => {
        if (!r.ok) return null;
        const kind = r.headers.get('X-Emoji-Type') || 'lottie';
        if (kind === 'lottie') {
          return { kind: 'lottie', data: await r.json() };
        }
        return { kind, url: `/api/emoji/${eid}` };
      })
      .catch(() => null);
    state.emojiJsonCache.set(eid, p);
    return p;
  }

  async function mountPremiumEmojis(root = document) {
    if (!window.lottie) return;
    const map = (state.data && state.data.emoji_map) || {};
    const nodes = root.querySelectorAll('.pe[data-emoji]:not([data-mounted])');
    nodes.forEach(async (el) => {
      const key = (el.getAttribute('data-emoji') || '').replace(/\ufe0f/g, '');
      const eid = map[key];
      if (!eid) return;
      el.setAttribute('data-mounted', '1');
      const asset = await loadEmojiJson(eid);
      if (!asset || !document.contains(el)) return;
      try {
        if (asset.kind === 'lottie' && window.lottie) {
          el.innerHTML = '';
          window.lottie.loadAnimation({
            container: el,
            renderer: 'svg',
            loop: true,
            autoplay: true,
            animationData: JSON.parse(JSON.stringify(asset.data)),
          });
        } else if (asset.kind === 'webp') {
          el.innerHTML = `<img src="${asset.url}" alt="${esc(key)}" />`;
        }
      } catch (_) {}
    });
  }

  function fmtLeft(endsAt) {
    const diff = Math.max(0, endsAt - Math.floor(Date.now() / 1000));
    if (!diff) return 'Yakunlandi';
    const d = Math.floor(diff / 86400);
    const h = Math.floor((diff % 86400) / 3600);
    const m = Math.floor((diff % 3600) / 60);
    if (d > 0) return `${d}k ${h}s`;
    if (h > 0) return `${h}s ${m}d`;
    return `${Math.max(1, m)} daqiqa`;
  }

  function renderHeader() {
    const { user } = state.data;
    $('user-name').textContent = user.full_name;
    $('user-handle').textContent = user.username ? `@${user.username}` : `ID: ${user.id}`;
    $('top-som-val').textContent = fmtSom(user.som_balance);
    $('top-stars-val').textContent = user.stars;
    const av = $('user-avatar');
    if (user.photo_url) {
      av.innerHTML = `<img src="${esc(user.photo_url)}" alt="" />`;
    } else {
      av.textContent = (user.full_name || 'U').trim().charAt(0).toUpperCase();
    }
    $('nav-admin').classList.toggle('hidden', !user.is_admin);
    document.querySelectorAll('.nav-item').forEach((n) => {
      n.classList.toggle('active', n.getAttribute('data-tab') === state.tab);
    });
  }

  function renderSubGate() {
    const miss = state.data.user.missing_channels || [];
    const gate = $('sub-gate');
    if (!miss.length) {
      gate.classList.add('hidden');
      $('view-root').classList.remove('hidden');
      return;
    }
    $('view-root').classList.add('hidden');
    gate.classList.remove('hidden');
    gate.innerHTML = `
      <div class="gate-icon">${pe('📡', 'pe-lg')}</div>
      <h2>Majburiy kanallar</h2>
      <p>Bot va Web Ilovadan foydalanish uchun quyidagi kanallarga obuna bo'ling:</p>
      <div class="chan-list">
        ${miss.map((c) => `
          <a class="chan-item" href="#" data-open-url="${esc(c.url || '')}">
            <span>${pe('📢')} ${esc(c.title)}</span>
            <span class="badge badge-primary">Kirish →</span>
          </a>
        `).join('')}
      </div>
      <button id="check-sub-btn" class="btn btn-success">${pe('✅')} Obunani tekshirish</button>
    `;
    gate.querySelectorAll('[data-open-url]').forEach((a) => {
      a.addEventListener('click', (e) => {
        e.preventDefault();
        haptic('light');
        openLink(a.getAttribute('data-open-url'));
      });
    });
    $('check-sub-btn').addEventListener('click', async () => {
      haptic('medium');
      try {
        await api('/api/check-sub', { method: 'POST' });
        haptic('success');
        showToast('✅ Obuna tasdiqlandi!');
        await reload();
      } catch (e) {
        haptic('error');
        showToast(e.message);
      }
    });
    mountPremiumEmojis(gate);
  }

  function renderTopupBox(settings) {
    const card = settings.pay_card || "Karta hali sozlanmagan — adminga murojaat qiling";
    return `
      <div class="card glass stack">
        <div class="section-head" style="margin:0">
          <h3 class="section-title">${pe('💳')} Hisob to'ldirish</h3>
          <button id="close-topup-btn" class="chip-del">Yopish</button>
        </div>
        <div class="ref-box" style="margin:0">💳 <b>Rekvizit:</b><br/>${esc(card)}</div>
        <div class="time-pills">
          <button class="time-pill plus" data-tu-preset="3000">3 000</button>
          <button class="time-pill plus" data-tu-preset="5000">5 000</button>
          <button class="time-pill plus" data-tu-preset="11000">11 000</button>
          <button class="time-pill plus" data-tu-preset="18000">18 000</button>
          <button class="time-pill plus" data-tu-preset="50000">50 000</button>
          <button class="time-pill plus" data-tu-preset="80000">80 000</button>
        </div>
        <div><div class="field-lbl">Summa (so'm) *</div><input id="tu-amount" class="input" type="number" value="11000" min="1000" /></div>
        <div><div class="field-lbl">To'lov cheki / izoh (karta oxirgi 4 raqami va vaqt) *</div><input id="tu-note" class="input" placeholder="Masalan: 8600...1234 dan 20:55 da o'tkazdim" /></div>
        <button id="tu-submit-btn" class="btn btn-success btn-sm">${pe('✅')} So'rov yuborish</button>
      </div>
    `;
  }

  function fmtTs(ts) {
    if (!ts) return '';
    const d = new Date((Number(ts) + 5 * 3600) * 1000);
    const pad = (n) => String(n).padStart(2, '0');
    return `${pad(d.getUTCDate())}.${pad(d.getUTCMonth() + 1)}.${d.getUTCFullYear()} ${pad(d.getUTCHours())}:${pad(d.getUTCMinutes())}`;
  }

  function renderCabinet() {
    const { user, settings } = state.data;
    const rd = state.data.referrals_detail || { total: 0, active_count: 0, left_count: 0, pending_count: 0, items: [] };
    const minW = settings.min_withdraw || 15;
    const pct = Math.min(100, Math.round((user.stars / minW) * 100));
    const canWithdraw = user.stars >= minW;
    const payUser = settings.pay_channel ? settings.pay_channel.replace(/^@/, '') : '';
    const refItems = (rd.items || []).filter((r) => {
      if (state.refFilter === 'active') return r.credited === 1;
      if (state.refFilter === 'left') return r.credited === -1;
      if (state.refFilter === 'pending') return r.credited === 0;
      return true;
    });

    return `
      <div class="card hero-card glass">
        <div class="hero-top">
          <div>
            <div class="hero-label">Sizning balansingiz</div>
            <div class="hero-balance" style="font-size:28px">${pe('💵', 'pe-lg')} <span>${fmtSom(user.som_balance)}</span> <span style="font-size:15px;color:#6ee7b7">so'm</span></div>
            <div class="hero-sub">⭐ Stars: <b>${user.stars}</b> • 🆔 <code>${user.id}</code></div>
          </div>
          ${user.boost_active
            ? `<span class="badge badge-gold">${pe('⚡')} Boost ${user.boost_value}⭐ (${user.boost_days}k)</span>`
            : `<span class="badge badge-primary">${pe('⚡')} ${user.reward}⭐ / do'st</span>`}
        </div>
        <div class="btn-row" style="margin-top:12px">
          <button id="cab-topup-btn" class="btn btn-danger btn-sm">${pe('💳')} Hisob to'ldirish</button>
          <button id="cab-gift-btn" class="btn btn-success btn-sm">${pe('🎁')} Do'kon</button>
        </div>
        <div class="progress-track"><div class="progress-fill" style="width:${pct}%"></div></div>
        <div class="progress-meta">
          <span>Stars yechish chegarasi</span>
          <span>${user.stars} / ${minW} Stars (${pct}%)</span>
        </div>
        <button id="withdraw-btn" class="btn ${canWithdraw ? 'btn-gold' : 'btn-ghost'}" ${canWithdraw ? '' : 'disabled'}>
          ${pe('💸')} ${canWithdraw ? `Stars yechish (${user.stars} ⭐)` : `Yechish uchun yana ${minW - user.stars} ⭐ kerak`}
        </button>
      </div>

      ${state.showTopupForm ? renderTopupBox(settings) : ''}

      <div class="stats-row">
        <div class="stat-box glass">
          <div>${pe('👥', 'pe-md')}</div>
          <div class="stat-val">${rd.total}</div>
          <div class="stat-lbl">Jami taklif</div>
        </div>
        <div class="stat-box glass">
          <div>${pe('✅', 'pe-md')}</div>
          <div class="stat-val" style="color:#6ee7b7">${rd.active_count}</div>
          <div class="stat-lbl">Faol referal</div>
        </div>
        <div class="stat-box glass">
          <div>${pe('🚫', 'pe-md')}</div>
          <div class="stat-val" style="color:#fca5a5">${rd.left_count}</div>
          <div class="stat-lbl">Chiqib ketgan</div>
        </div>
      </div>

      <div class="card glass">
        <div class="section-head">
          <h3 class="section-title">${pe('🚀')} Do'stlarni taklif qilish</h3>
          <span class="badge badge-success">+${user.reward} ⭐</span>
        </div>
        <div class="hero-sub">Do'stingiz majburiy kanallarga obuna bo'lsa Stars qo'shiladi (chiqib ketsa avtomatik qaytariladi).</div>
        <div class="ref-box" id="ref-link-box">${esc(user.ref_link)}</div>
        <div class="btn-row">
          <button id="copy-ref-btn" class="btn btn-ghost btn-sm">${pe('📝')} Nusxalash</button>
          <button id="share-ref-btn" class="btn btn-success btn-sm">${pe('🚀')} Ulashish</button>
        </div>
      </div>

      <div class="card glass stack">
        <div class="section-head" style="margin:0">
          <h3 class="section-title">${pe('👥')} Taklif qilinganlar (batafsil)</h3>
          <span class="badge badge-primary">${rd.total} ta</span>
        </div>
        <div class="segmented" style="margin:0">
          <button class="seg-btn ${state.refFilter === 'all' ? 'active' : ''}" data-rfilter="all">Hammasi (${rd.total})</button>
          <button class="seg-btn ${state.refFilter === 'active' ? 'active' : ''}" data-rfilter="active">✅ (${rd.active_count})</button>
          <button class="seg-btn ${state.refFilter === 'left' ? 'active' : ''}" data-rfilter="left">🚪 (${rd.left_count})</button>
          <button class="seg-btn ${state.refFilter === 'pending' ? 'active' : ''}" data-rfilter="pending">⏳ (${rd.pending_count})</button>
        </div>
        ${refItems.length ? `<div class="rank-list">${refItems.map((r) => {
          const uname = r.username ? `@${esc(r.username)}` : "username yo'q";
          let badge = '<span class="badge">⏳ Obuna emas</span>';
          let extra = '';
          if (r.credited === 1) {
            badge = '<span class="badge badge-success">✅ Faol</span>';
          } else if (r.credited === -1) {
            badge = '<span class="badge badge-danger">🚪 Chiqib ketgan</span>';
            const parts = [];
            if (r.left_channel) parts.push(`Kanal: ${esc(r.left_channel)}`);
            if (r.left_at) parts.push(fmtTs(r.left_at));
            if (parts.length) extra = `<div class="rank-sub" style="color:#fca5a5">${parts.join(' • ')}</div>`;
          }
          return `
            <div class="rank-row" ${r.username ? `data-open-url="https://t.me/${esc(r.username)}" style="cursor:pointer"` : ''}>
              <div style="min-width:0">
                <div class="rank-name">${esc(r.full_name)}</div>
                <div class="rank-sub">${uname} • ID: <code>${r.id}</code></div>
                ${extra}
              </div>
              ${badge}
            </div>
          `;
        }).join('')}</div>` : `<div class="empty-box" style="padding:14px">Bu ro'yxat hozircha bo'sh.</div>`}
      </div>

      <div class="card glass">
        <div class="section-head">
          <h3 class="section-title">${pe('📢')} To'lov kanali va ma'lumot</h3>
        </div>
        <div class="hero-sub" style="margin-bottom:10px">
          Minimal yechib olish: <b>${minW} Stars</b> • Har bir taklif: <b>${settings.ref_reward} Stars</b>
        </div>
        ${payUser
          ? `<button id="pay-ch-btn" class="btn btn-primary btn-sm">${pe('📢')} @${esc(payUser)} kanaliga o'tish</button>`
          : `<div class="badge">To'lov kanali hali sozlanmagan</div>`}
      </div>
    `;
  }

  function renderShop() {
    const { user, settings, gifts, stars_packs, premium_packs, nft_packs, my_gift_orders, my_shop_orders } = state.data;
    const selGift = (gifts || []).find((g) => g.key === state.selectedGift);
    const allShop = [...(stars_packs || []), ...(premium_packs || []), ...(nft_packs || [])];
    const selShop = allShop.find((x) => x.key === state.selectedShopKey);
    const stMap = { pending: '⏳ Kutilmoqda', delivered: '✅ Bajarildi', cancelled: '❌ Bekor' };

    let catalogHtml = '';
    if (state.shopTab === 'gifts') {
      catalogHtml = `
        <div class="gift-grid">
          ${(gifts || []).map((g) => `
            <div class="gift-card ${state.selectedGift === g.key ? 'selected' : ''}" data-gpick="${esc(g.key)}">
              <div>${pe(g.emoji, 'pe-lg')}</div>
              <div class="gift-name">${esc(g.name)}</div>
              <div class="gift-stars">⭐ ${g.stars} talik</div>
              <div class="gift-price">${fmtSom(g.price_som)} so'm</div>
            </div>
          `).join('')}
        </div>
      `;
    } else {
      const list = state.shopTab === 'stars' ? stars_packs : state.shopTab === 'premium' ? premium_packs : nft_packs;
      catalogHtml = `
        <div class="rank-list">
          ${(list || []).map((x) => `
            <div class="gift-card ${state.selectedShopKey === x.key ? 'selected' : ''}" style="text-align:left;display:flex;align-items:center;justify-content:space-between;gap:10px" data-spick="${esc(x.key)}">
              <div class="rank-left">
                <div>${pe(x.emoji, 'pe-md')}</div>
                <div>
                  <div class="rank-name">${esc(x.name)}</div>
                  ${x.bonus ? `<div class="rank-sub" style="color:#fcd34d">${esc(x.bonus)}</div>` : ''}
                </div>
              </div>
              <div class="gift-price" style="margin:0;white-space:nowrap">${fmtSom(x.price_som)} so'm</div>
            </div>
          `).join('')}
        </div>
      `;
    }

    return `
      <div class="card hero-card glass">
        <div class="hero-top">
          <div>
            <div class="hero-label">Do'kon balansingiz</div>
            <div class="hero-balance" style="font-size:28px">${pe('💵', 'pe-lg')} <span>${fmtSom(user.som_balance)}</span> <span style="font-size:15px;color:#6ee7b7">so'm</span></div>
          </div>
          <button id="gifts-topup-btn" class="btn btn-danger btn-sm" style="width:auto">${pe('💳')} To'ldirish</button>
        </div>
      </div>

      ${state.showTopupForm ? renderTopupBox(settings) : ''}

      <div class="segmented">
        <button class="seg-btn ${state.shopTab === 'gifts' ? 'active' : ''}" data-stab="gifts">${pe('🎁')} Gift</button>
        <button class="seg-btn ${state.shopTab === 'stars' ? 'active' : ''}" data-stab="stars">${pe('⭐')} Stars</button>
        <button class="seg-btn ${state.shopTab === 'premium' ? 'active' : ''}" data-stab="premium">${pe('😎')} Premium</button>
        <button class="seg-btn ${state.shopTab === 'nft' ? 'active' : ''}" data-stab="nft">${pe('💎')} NFT</button>
      </div>

      <div class="card glass stack">
        ${catalogHtml}
      </div>

      ${selGift && state.shopTab === 'gifts' ? `
        <div class="card glass stack" id="gift-buy-box">
          <div class="section-head" style="margin:0">
            <h3 class="section-title">${pe(selGift.emoji)} ${esc(selGift.name)} — ${fmtSom(selGift.price_som)} so'm</h3>
          </div>
          <div><div class="field-lbl">Kimga yuborilsin? (bo'sh = o'zingizga, yoki @username / ID)</div><input id="gf-target" class="input" placeholder="O'zimga (yoki @username / ID)" /></div>
          <div><div class="field-lbl">Tabrik / izoh (ixtiyoriy)</div><input id="gf-note" class="input" placeholder="Tabriklayman!" /></div>
          <button id="gf-buy-btn" class="btn btn-success btn-sm">${pe('🚀')} Sotib olish (${fmtSom(selGift.price_som)} so'm)</button>
        </div>
      ` : ''}

      ${selShop && state.shopTab !== 'gifts' ? `
        <div class="card glass stack" id="shop-buy-box">
          <div class="section-head" style="margin:0">
            <h3 class="section-title">${pe(selShop.emoji)} ${esc(selShop.name)} — ${fmtSom(selShop.price_som)} so'm</h3>
          </div>
          ${selShop.bonus ? `<div class="badge badge-gold">${esc(selShop.bonus)}</div>` : ''}
          <div><div class="field-lbl">Kimga tushirilsin? (@username yoki ID)</div><input id="sf-target" class="input" placeholder="${user.username ? '@' + esc(user.username) : esc(user.id)}" /></div>
          <div><div class="field-lbl">Izoh (masalan, qaysi NFT kerakligi)</div><input id="sf-note" class="input" placeholder="Ixtiyoriy izoh..." /></div>
          <button id="sf-buy-btn" class="btn btn-success btn-sm">${pe('🚀')} Buyurtma berish (${fmtSom(selShop.price_som)} so'm)</button>
        </div>
      ` : ''}

      <div class="card glass">
        <div class="section-head"><h3 class="section-title">${pe('📦')} Buyurtmalaringiz</h3></div>
        ${((my_gift_orders || []).length || (my_shop_orders || []).length) ? `<div class="rank-list">
          ${(my_gift_orders || []).map((o) => `
            <div class="rank-row">
              <div class="rank-left">
                <div class="rank-num">${pe(o.gift_emoji)}</div>
                <div>
                  <div class="rank-name">Gift #${o.id} • ${o.gift_stars}⭐ (${fmtSom(o.price_som)} so'm)</div>
                  <div class="rank-sub">Kimga: ${esc(o.target)}</div>
                </div>
              </div>
              <span class="badge">${stMap[o.status] || o.status}</span>
            </div>
          `).join('')}
          ${(my_shop_orders || []).map((o) => `
            <div class="rank-row">
              <div class="rank-left">
                <div class="rank-num">${pe('🛒')}</div>
                <div>
                  <div class="rank-name">#${o.id} • ${esc(o.title)} (${fmtSom(o.price_som)} so'm)</div>
                  <div class="rank-sub">${esc(o.target)}${o.bonus_text ? ` • ${esc(o.bonus_text)}` : ''}</div>
                </div>
              </div>
              <span class="badge">${stMap[o.status] || o.status}</span>
            </div>
          `).join('')}
        </div>` : `<div class="empty-box">Hali buyurtmalar yo'q.</div>`}
      </div>
    `;
  }

  function renderArena() {
    let body = '';
    if (state.arenaTab === 'battles') {
      const items = (state.data.battles || []).filter((b) => b.status === state.battleFilter);
      const defHours = (state.data.settings && state.data.settings.battle_hours) || 24;
      body = `
        <div class="btn-row" style="margin-bottom:10px">
          <button id="toggle-bform-btn" class="btn btn-primary btn-sm">${pe('⚔️')} ${state.showBattleForm ? 'Yopish' : 'Yangi Batl'}</button>
          <button id="ovoz-guide-btn" class="btn btn-ghost btn-sm">${pe('🎙')} #ovozbatl info</button>
        </div>
        ${state.showBattleForm ? `
          <div class="card glass stack">
            <div class="section-head" style="margin:0"><h3 class="section-title">${pe('⚔️')} Yangi Ovoz Batl</h3></div>
            <div><div class="field-lbl">Kanal @username yoki ID *</div><input id="bf-ch" class="input" placeholder="@mening_kanalim" /></div>
            <div><div class="field-lbl">Batl sarlavhasi</div><input id="bf-title" class="input" placeholder="XAYRULLAYEV CMBK !" /></div>
            <div><div class="field-lbl">Post matni ({soni}, {vaqt} ishlaydi)</div><textarea id="bf-body" class="textarea" rows="2" placeholder="Standart matn uchun bo'sh qoldiring"></textarea></div>
            <div><div class="field-lbl">Oldindan ishtirokchilar</div><textarea id="bf-names" class="textarea" rows="2" placeholder="@ali&#10;@vali"></textarea></div>
            <div class="input-grid-2">
              <div><div class="field-lbl">Maks. (2-90)</div><input id="bf-max" class="input" type="number" value="50" min="2" max="90" /></div>
              <div><div class="field-lbl">Soat</div><input id="bf-hrs" class="input" type="number" value="${defHours}" min="1" max="720" /></div>
            </div>
            <button id="bf-submit-btn" class="btn btn-success btn-sm">${pe('🚀')} Kanalga joylash</button>
          </div>
        ` : ''}
        <div class="segmented">
          <button class="seg-btn ${state.battleFilter === 'active' ? 'active' : ''}" data-bfilter="active">${pe('🔥')} Faol</button>
          <button class="seg-btn ${state.battleFilter === 'done' ? 'active' : ''}" data-bfilter="done">${pe('🏁')} Yakunlangan</button>
        </div>
        ${items.length ? items.map((b) => `
          <div class="card glass">
            <div class="battle-meta">
              ${b.status === 'active'
                ? `<span class="badge badge-success">${pe('🎙')} Faol • ${fmtLeft(b.ends_at)}</span>`
                : `<span class="badge">${pe('🏁')} Yakunlangan</span>`}
              <span class="badge badge-gold">${b.total_votes} ovoz</span>
              ${b.channel_username ? `<a href="#" class="badge badge-primary" data-open-url="https://t.me/${esc(b.channel_username)}">@${esc(b.channel_username)}</a>` : ''}
            </div>
            <div class="battle-title">${esc(b.title)}</div>
            ${b.status === 'active' && !b.user_joined && b.options.length < b.max_part
              ? `<button class="btn btn-success btn-sm" style="margin:8px 0 4px" data-bjoin="${b.id}">${pe('➕')} Batlga qo'shilish (${b.options.length}/${b.max_part})</button>`
              : (b.user_joined ? `<div class="badge badge-success" style="margin:6px 0">${pe('✅')} Siz qatnashyapsiz</div>` : '')}
            <div class="opt-list">
              ${b.options.length ? b.options.map((o, i) => {
                const isVoted = b.user_vote === o.idx;
                const medal = i === 0 ? '🥇' : i === 1 ? '🥈' : i === 2 ? '🥉' : `${i + 1}.`;
                return `
                  <div class="opt-row ${isVoted ? 'voted' : ''}" data-bvote="${b.id}" data-idx="${o.idx}" data-active="${b.status === 'active' ? '1' : '0'}">
                    <div class="opt-bar" style="width:${o.pct}%"></div>
                    <div class="opt-inner">
                      <div class="opt-name"><span>${medal}</span><span>${esc(o.name)}</span>${isVoted ? pe('✅') : ''}</div>
                      <div class="opt-score">${o.votes} (${o.pct}%)</div>
                    </div>
                  </div>
                `;
              }).join('') : `<div class="empty-box">Hali ishtirokchilar yo'q.</div>`}
            </div>
            ${b.status === 'active' && b.can_finish ? `
              <div class="time-ctrl">
                <div class="field-lbl">${pe('⏳')} Batl vaqtini nazorat qilish:</div>
                <div class="time-pills">
                  <button class="time-pill plus" data-btime="${b.id}" data-delta="3600">+1 soat</button>
                  <button class="time-pill plus" data-btime="${b.id}" data-delta="21600">+6 soat</button>
                  <button class="time-pill plus" data-btime="${b.id}" data-delta="86400">+24 soat</button>
                  <button class="time-pill minus" data-btime="${b.id}" data-delta="-3600">-1 soat</button>
                  <button class="time-pill" data-btime-custom="${b.id}">✏️ Soat</button>
                </div>
              </div>
              <button class="btn btn-danger btn-sm divider-gap" data-bfinish="${b.id}">${pe('🏁')} Batlni yakunlash</button>
            ` : ''}
          </div>
        `).join('') : `<div class="card glass empty-box">${pe('🎙', 'pe-lg')}<br/><br/>Hozircha batllar yo'q.</div>`}
      `;
    } else if (state.arenaTab === 'nft') {
      const items = (state.data.nft_battles || []).filter((b) => b.status === state.nftFilter);
      const emojis = ['💎', '👑', '🎁', '💍', '🚀', '🧸', '🏆', '🌹', '🔥'];
      body = `
        <button id="toggle-nform-btn" class="btn btn-success btn-sm" style="margin-bottom:10px">${pe('👑')} ${state.showNftForm ? 'Yopish' : 'Yangi NFT Batl yaratish'}</button>
        ${state.showNftForm ? `
          <div class="card glass stack">
            <div class="section-head" style="margin:0"><h3 class="section-title">${pe('👑')} Yangi NFT Batl</h3></div>
            <div><div class="field-lbl">Kanal @username (bo'sh = faqat bot/ilova)</div><input id="nf-ch" class="input" placeholder="@kanalingiz (ixtiyoriy)" /></div>
            <div><div class="field-lbl">Sarlavha *</div><input id="nf-title" class="input" placeholder="ENG CHIROYLI NFT BATTLE" /></div>
            <div><div class="field-lbl">Sovrin</div><input id="nf-prize" class="input" placeholder="50 Stars / Gift" /></div>
            <div class="input-grid-2">
              <div><div class="field-lbl">Maks. (2-50)</div><input id="nf-max" class="input" type="number" value="30" min="2" max="50" /></div>
              <div><div class="field-lbl">Soat</div><input id="nf-hrs" class="input" type="number" value="24" min="1" max="720" /></div>
            </div>
            <button id="nf-submit-btn" class="btn btn-success btn-sm">${pe('🚀')} NFT Batl boshlash</button>
          </div>
        ` : ''}
        <div class="segmented">
          <button class="seg-btn ${state.nftFilter === 'active' ? 'active' : ''}" data-nfilter="active">${pe('🔥')} Faol</button>
          <button class="seg-btn ${state.nftFilter === 'done' ? 'active' : ''}" data-nfilter="done">${pe('🏁')} Yakunlangan</button>
        </div>
        ${items.length ? items.map((nb) => `
          <div class="card glass">
            <div class="battle-meta">
              ${nb.status === 'active'
                ? `<span class="badge badge-success">${pe('👑')} Faol • ${fmtLeft(nb.ends_at)}</span>`
                : `<span class="badge">${pe('🏁')} Yakunlangan</span>`}
              <span class="badge badge-gold">${nb.total_votes} 💎 ovoz</span>
              ${nb.prize ? `<span class="badge badge-primary">${pe('🏆')} ${esc(nb.prize)}</span>` : ''}
            </div>
            <div class="battle-title">${esc(nb.title)}</div>
            ${nb.status === 'active' && !nb.user_joined && nb.entries.length < nb.max_part
              ? `<button class="btn btn-primary btn-sm" style="margin:8px 0" data-njoin-open="${nb.id}">${pe('➕')} NFT imni qo'shish (${nb.entries.length}/${nb.max_part})</button>`
              : (nb.user_joined ? `<div class="badge badge-success" style="margin:6px 0">${pe('✅')} NFT ingiz qo'shilgan</div>` : '')}
            ${state.joinNftId === nb.id ? `
              <div class="stack divider-gap" style="padding:10px;border-radius:14px;background:rgba(0,0,0,0.28)">
                <input id="nj-name" class="input" placeholder="NFT nomi (masalan: Plush Pepe #124)" />
                <input id="nj-link" class="input" placeholder="https://t.me/nft/... (ixtiyoriy)" />
                <div class="time-pills">
                  ${emojis.map((em) => `<button class="time-pill ${state.joinNftEmoji === em ? 'plus' : ''}" data-njem="${em}">${pe(em)}</button>`).join('')}
                </div>
                <button class="btn btn-success btn-sm" id="nj-submit-btn">${pe('🚀')} Qo'shish</button>
              </div>
            ` : ''}
            <div class="opt-list">
              ${nb.entries.length ? nb.entries.map((e, i) => {
                const isVoted = nb.user_vote === e.idx;
                const medal = i === 0 ? '🥇' : i === 1 ? '🥈' : i === 2 ? '🥉' : `${i + 1}.`;
                return `
                  <div class="opt-row ${isVoted ? 'voted' : ''}" data-nvote="${nb.id}" data-idx="${e.idx}" data-active="${nb.status === 'active' ? '1' : '0'}">
                    <div class="opt-bar" style="width:${e.pct}%"></div>
                    <div class="opt-inner">
                      <div class="opt-name"><span>${medal}</span>${pe(e.emoji)}<span>${esc(e.name)}</span>${e.link ? `<a href="#" class="badge" data-open-url="${esc(e.link)}" onclick="event.stopPropagation()">🔗</a>` : ''}${isVoted ? pe('✅') : ''}</div>
                      <div class="opt-score">${e.votes} 💎 (${e.pct}%)</div>
                    </div>
                  </div>
                `;
              }).join('') : `<div class="empty-box">Hali NFT lar qo'shilmagan.</div>`}
            </div>
            ${nb.status === 'active' && nb.can_finish ? `
              <div class="time-ctrl">
                <div class="time-pills">
                  <button class="time-pill plus" data-ntime="${nb.id}" data-delta="3600">+1 soat</button>
                  <button class="time-pill plus" data-ntime="${nb.id}" data-delta="21600">+6 soat</button>
                  <button class="time-pill minus" data-ntime="${nb.id}" data-delta="-3600">-1 soat</button>
                </div>
              </div>
              <button class="btn btn-danger btn-sm divider-gap" data-nfinish="${nb.id}">${pe('🏁')} Yakunlash</button>
            ` : ''}
          </div>
        `).join('') : `<div class="card glass empty-box">${pe('👑', 'pe-lg')}<br/><br/>Hozircha NFT Batllar yo'q.</div>`}
      `;
    } else {
      const items = (state.data.auctions || []).filter((a) => a.status === state.aucFilter);
      const isAdm = state.data.user.is_admin;
      body = `
        ${isAdm ? `<button id="toggle-aform-btn" class="btn btn-gold btn-sm" style="margin-bottom:10px">${pe('🔨')} ${state.showAucForm ? 'Yopish' : 'Yangi Auksion yaratish'}</button>` : ''}
        ${isAdm && state.showAucForm ? `
          <div class="card glass stack">
            <div class="section-head" style="margin:0"><h3 class="section-title">${pe('🔨')} Yangi Auksion</h3></div>
            <div><div class="field-lbl">Kanal @username (bo'sh = faqat bot/ilova)</div><input id="af-ch" class="input" placeholder="@kanalingiz (ixtiyoriy)" /></div>
            <div><div class="field-lbl">Lot nomi *</div><input id="af-title" class="input" placeholder="Plush Pepe NFT #45" /></div>
            <div><div class="field-lbl">Tavsif</div><textarea id="af-desc" class="textarea" rows="2" placeholder="Qisqacha ma'lumot..."></textarea></div>
            <div class="input-grid-2">
              <div><div class="field-lbl">Valyuta</div><select id="af-cur" class="input"><option value="som">So'm</option><option value="stars">Stars ⭐</option></select></div>
              <div><div class="field-lbl">Soat</div><input id="af-hrs" class="input" type="number" step="0.5" value="24" /></div>
            </div>
            <div class="input-grid-2">
              <div><div class="field-lbl">Boshlang'ich narx *</div><input id="af-start" class="input" type="number" value="10000" /></div>
              <div><div class="field-lbl">Min. qadam *</div><input id="af-step" class="input" type="number" value="2000" /></div>
            </div>
            <button id="af-submit-btn" class="btn btn-success btn-sm">${pe('🚀')} Auksionni boshlash</button>
          </div>
        ` : ''}
        <div class="segmented">
          <button class="seg-btn ${state.aucFilter === 'active' ? 'active' : ''}" data-afilter="active">${pe('🔥')} Faol</button>
          <button class="seg-btn ${state.aucFilter === 'done' ? 'active' : ''}" data-afilter="done">${pe('🏁')} Yakunlangan</button>
        </div>
        ${items.length ? items.map((a) => `
          <div class="card glass stack">
            <div class="battle-meta" style="margin:0">
              ${a.status === 'active'
                ? `<span class="badge badge-success">${pe('🔨')} Faol • ${fmtLeft(a.ends_at)}</span>`
                : `<span class="badge">${pe('🏁')} Yakunlangan</span>`}
              <span class="badge badge-gold">${a.bids_count} stavka</span>
            </div>
            <div class="battle-title" style="margin:0">${esc(a.title)}</div>
            ${a.item_desc ? `<div class="hero-sub">${esc(a.item_desc)}</div>` : ''}
            <div class="ref-box" style="margin:0">
              💰 <b>Joriy narx:</b> ${fmtPrice(a.bids_count ? a.current_price : a.start_price, a.currency)}<br/>
              ⚡ <b>Keyingi min:</b> ${fmtPrice(a.next_min, a.currency)}<br/>
              👑 <b>Yetakchi:</b> ${a.highest_bidder ? esc(a.leader_name || a.highest_bidder) : "Hali yo'q"}
            </div>
            ${a.status === 'active' ? `
              <div style="display:flex;gap:8px">
                <input id="auc-in-${a.id}" class="input" type="number" value="${a.next_min}" min="${a.next_min}" />
                <button class="btn btn-success btn-sm" style="width:auto;white-space:nowrap" data-auc-bid="${a.id}">${pe('🔨')} Stavka</button>
              </div>
            ` : ''}
            ${a.status === 'active' && a.can_finish
              ? `<button class="btn btn-danger btn-sm" data-auc-fin="${a.id}">${pe('🏁')} Auksionni yakunlash</button>`
              : ''}
          </div>
        `).join('') : `<div class="card glass empty-box">${pe('🔨', 'pe-lg')}<br/><br/>Hozircha auksionlar yo'q.</div>`}
      `;
    }

    return `
      <div class="segmented">
        <button class="seg-btn ${state.arenaTab === 'battles' ? 'active' : ''}" data-atab="battles">${pe('🎙')} Ovoz Batl</button>
        <button class="seg-btn ${state.arenaTab === 'nft' ? 'active' : ''}" data-atab="nft">${pe('👑')} NFT Batl</button>
        <button class="seg-btn ${state.arenaTab === 'auctions' ? 'active' : ''}" data-atab="auctions">${pe('🔨')} Auksion</button>
      </div>
      ${body}
    `;
  }

  function renderContestsTab() {
    let body = '';
    if (state.contestSub === 'contests') {
      const items = (state.data.contests || []).filter((c) => c.status === state.contestFilter);
      body = `
        <button id="toggle-cform-btn" class="btn btn-success btn-sm" style="margin-bottom:10px">${pe('🎉')} ${state.showContestForm ? 'Yopish' : 'Yangi Konkurs yaratish'}</button>
        ${state.showContestForm ? `
          <div class="card glass stack">
            <div class="section-head" style="margin:0"><h3 class="section-title">${pe('🎉')} Yangi Konkurs</h3></div>
            <div><div class="field-lbl">Kanal @username *</div><input id="cf-ch" class="input" placeholder="@mening_kanalim" /></div>
            <div><div class="field-lbl">Konkurs nomi *</div><input id="cf-title" class="input" placeholder="TOP 1 GIFT" /></div>
            <div><div class="field-lbl">Sovrin *</div><input id="cf-prize" class="input" placeholder="Telegram Premium / Stars" /></div>
            <div><div class="field-lbl">Qo'shimcha kanallar</div><input id="cf-extra" class="input" placeholder="@kanal2 @kanal3" /></div>
            <div class="input-grid-2">
              <div><div class="field-lbl">Maks. ishtirokchi</div><input id="cf-max" class="input" type="number" value="100" min="2" max="100000" /></div>
              <div><div class="field-lbl">G'oliblar soni</div><input id="cf-win" class="input" type="number" value="1" min="1" max="50" /></div>
            </div>
            <button id="cf-submit-btn" class="btn btn-success btn-sm">${pe('🚀')} Konkursni joylash</button>
          </div>
        ` : ''}
        <div class="segmented">
          <button class="seg-btn ${state.contestFilter === 'active' ? 'active' : ''}" data-cfilter="active">${pe('🎉')} Faol</button>
          <button class="seg-btn ${state.contestFilter === 'done' ? 'active' : ''}" data-cfilter="done">${pe('🏁')} Yakunlangan</button>
        </div>
        ${items.length ? items.map((c) => {
          const pct = c.max_part ? Math.min(100, Math.round((c.participants / c.max_part) * 100)) : 0;
          return `
            <div class="card glass">
              <div class="battle-meta">
                ${c.status === 'active' ? `<span class="badge badge-success">${pe('🎉')} Faol</span>` : `<span class="badge">${pe('🏁')} Yakunlangan</span>`}
                <span class="badge badge-gold">${pe('🏆')} ${esc(c.prize)}</span>
                <span class="badge badge-primary">${c.winners} ta g'olib</span>
              </div>
              <div class="battle-title">${esc(c.title)}</div>
              <div class="progress-track"><div class="progress-fill green" style="width:${pct}%"></div></div>
              <div class="progress-meta"><span>Ishtirokchilar</span><span>${c.participants} / ${c.max_part} (${pct}%)</span></div>
              <div class="battle-meta">
                ${(c.required_channels || []).map((ch) => ch.url
                  ? `<a href="#" class="badge" data-open-url="${esc(ch.url)}">${pe('📢')} @${esc(ch.username)}</a>`
                  : `<span class="badge">${pe('📢')} ${esc(ch.title)}</span>`
                ).join('')}
              </div>
              ${c.status === 'active'
                ? (c.user_joined
                  ? `<button class="btn btn-ghost btn-sm" disabled>${pe('✅')} Siz qatnashyapsiz</button>`
                  : `<button class="btn btn-success btn-sm" data-cjoin="${c.id}">${pe('✅')} Ishtirok etish</button>`)
                : ''}
              ${c.status === 'active' && c.can_finish
                ? `<button class="btn btn-danger btn-sm divider-gap" data-cfinish="${c.id}">${pe('🏁')} Hozir yakunlash</button>`
                : ''}
            </div>
          `;
        }).join('') : `<div class="card glass empty-box">${pe('🎉', 'pe-lg')}<br/><br/>Hozircha konkurslar yo'q.</div>`}
      `;
    } else if (state.contestSub === 'rating') {
      const { rating } = state.data;
      body = `
        <div class="card glass">
          <div class="section-head"><h3 class="section-title">${pe('🏆')} Haftalik Top Taklifchilar</h3></div>
          ${rating.length ? `<div class="rank-list">${rating.map((r, i) => `
            <div class="rank-row ${i < 3 ? `top-${i + 1}` : ''}">
              <div class="rank-left">
                <div class="rank-num">${i === 0 ? '🥇' : i === 1 ? '🥈' : i === 2 ? '🥉' : `${i + 1}.`}</div>
                <div style="min-width:0">
                  <div class="rank-name">${esc(r.name)}</div>
                  ${r.username ? `<div class="rank-sub">@${esc(r.username)}</div>` : ''}
                </div>
              </div>
              <span class="badge badge-gold">${r.count} ta</span>
            </div>
          `).join('')}</div>` : `<div class="empty-box">Hozircha reyting bo'sh.</div>`}
        </div>
      `;
    } else if (state.contestSub === 'channels') {
      const { top_channels } = state.data;
      body = `
        <div class="card glass">
          <div class="section-head"><h3 class="section-title">${pe('🔥')} Top-10 Batl Kanallar</h3></div>
          ${top_channels.length ? `<div class="rank-list">${top_channels.map((ch, i) => `
            <div class="rank-row ${i < 3 ? `top-${i + 1}` : ''}" ${ch.url ? `data-open-url="${esc(ch.url)}" style="cursor:pointer"` : ''}>
              <div class="rank-left">
                <div class="rank-num">${i === 0 ? '🥇' : i === 1 ? '🥈' : i === 2 ? '🥉' : `${i + 1}.`}</div>
                <div style="min-width:0">
                  <div class="rank-name">${esc(ch.title)}</div>
                  ${ch.username ? `<div class="rank-sub">@${esc(ch.username)}</div>` : ''}
                </div>
              </div>
              <span class="badge badge-primary">${ch.count} batl</span>
            </div>
          `).join('')}</div>` : `<div class="empty-box">Hozircha batl kanallari yo'q.</div>`}
        </div>
      `;
    } else {
      body = `
        <div class="card glass">
          <div class="section-head"><h3 class="section-title">${pe('🔢')} Oraliqdan Random Son</h3></div>
          <div class="input-grid-3">
            <input id="rnd-min" class="input" type="number" value="1" placeholder="Min" />
            <input id="rnd-max" class="input" type="number" value="100" placeholder="Max" />
            <input id="rnd-cnt" class="input" type="number" value="1" placeholder="Soni" />
          </div>
          <button id="rnd-num-btn" class="btn btn-primary btn-sm">${pe('🎲')} Tanlash</button>
          ${state.rndResult ? `<div class="rnd-result">${esc(state.rndResult)}</div>` : ''}
        </div>
        <div class="card glass">
          <div class="section-head"><h3 class="section-title">${pe('📝')} Ro'yxatdan g'olib</h3></div>
          <textarea id="rnd-items" class="textarea" rows="3" placeholder="Ali&#10;Vali&#10;Sardor"></textarea>
          <div style="display:flex;gap:8px;margin-top:8px">
            <input id="rnd-win-cnt" class="input" style="max-width:95px" type="number" value="1" min="1" />
            <button id="rnd-list-btn" class="btn btn-success btn-sm">${pe('🏆')} G'olib tanlash</button>
          </div>
          ${state.rndListResult ? `<div class="rnd-result" style="font-size:15px">${esc(state.rndListResult)}</div>` : ''}
        </div>
        <div class="card glass">
          <div class="btn-row">
            <button id="rnd-coin-btn" class="btn btn-gold btn-sm">${pe('🪙')} Tanga</button>
            <button id="rnd-dice-btn" class="btn btn-primary btn-sm">${pe('🎲')} Kubik</button>
          </div>
          ${(state.rndCoin || state.rndDice) ? `<div class="rnd-result" style="font-size:17px">${esc(state.rndCoin || state.rndDice)}</div>` : ''}
        </div>
      `;
    }

    return `
      <div class="segmented">
        <button class="seg-btn ${state.contestSub === 'contests' ? 'active' : ''}" data-csub="contests">${pe('🎉')} Konkurs</button>
        <button class="seg-btn ${state.contestSub === 'rating' ? 'active' : ''}" data-csub="rating">${pe('🏆')} Reyting</button>
        <button class="seg-btn ${state.contestSub === 'channels' ? 'active' : ''}" data-csub="channels">${pe('🔥')} Kanallar</button>
        <button class="seg-btn ${state.contestSub === 'random' ? 'active' : ''}" data-csub="random">${pe('🎲')} Random</button>
      </div>
      ${body}
    `;
  }

  function renderAdmin() {
    const adm = state.data.admin;
    const st = state.data.settings;
    if (!adm) return '';
    const s = adm.stats;
    return `
      <div class="admin-grid">
        <div class="admin-stat glass"><div class="lbl">${pe('👥')} Foydalanuvchilar</div><div class="val">${s.users} <span style="font-size:12px;color:#34d399">+${s.today}</span></div></div>
        <div class="admin-stat glass"><div class="lbl">${pe('💵')} So'm balanslar</div><div class="val">${fmtSom(s.som)}</div></div>
        <div class="admin-stat glass"><div class="lbl">${pe('💰')} Stars balans</div><div class="val">${s.stars} ⭐</div></div>
        <div class="admin-stat glass"><div class="lbl">${pe('📥')} To'ldirish / Buyurtma</div><div class="val">${s.tu_pend || 0} / ${s.g_pend || 0}</div></div>
        <div class="admin-stat glass"><div class="lbl">${pe('🔨')} Auksion / NFT</div><div class="val">${s.auctions || 0} / ${s.nft_battles || 0}</div></div>
        <div class="admin-stat glass"><div class="lbl">${pe('🎙')} Batl / Konkurs</div><div class="val">${s.battles} / ${s.contests}</div></div>
      </div>

      <div class="card glass">
        <div class="section-head"><h3 class="section-title">${pe('📥')} To'ldirish so'rovlari</h3></div>
        ${(adm.topups || []).length ? adm.topups.map((t) => `
          <div class="rank-row" style="flex-direction:column;align-items:stretch;margin-bottom:8px">
            <div style="display:flex;justify-content:space-between;align-items:center">
              <div><div class="rank-name">#${t.id} • ${esc(t.full_name)}</div><div class="rank-sub">ID: ${t.user_id}${t.note ? ` • ${esc(t.note)}` : ''}</div></div>
              <span class="badge badge-success">${fmtSom(t.amount)} so'm</span>
            </div>
            <div class="btn-row" style="margin-top:6px">
              <button class="btn btn-success btn-sm" data-adm-tu="${t.id}" data-act="approved">${pe('✅')} Tasdiqlash</button>
              <button class="btn btn-danger btn-sm" data-adm-tu="${t.id}" data-act="rejected">${pe('❌')} Rad etish</button>
            </div>
          </div>
        `).join('') : `<div class="empty-box">Kutilayotgan to'ldirishlar yo'q.</div>`}
      </div>

      <div class="card glass">
        <div class="section-head"><h3 class="section-title">${pe('🎁')} Gift &amp; Do'kon buyurtmalari</h3></div>
        ${((adm.gift_orders || []).length || (adm.shop_orders || []).length) ? `
          ${(adm.gift_orders || []).map((g) => `
            <div class="rank-row" style="flex-direction:column;align-items:stretch;margin-bottom:8px">
              <div style="display:flex;justify-content:space-between;align-items:center">
                <div><div class="rank-name">Gift #${g.id} ${pe(g.gift_emoji)} (${g.gift_stars}⭐) • ${esc(g.full_name)}</div><div class="rank-sub">Kimga: ${esc(g.target)}${g.note ? ` • ${esc(g.note)}` : ''}</div></div>
                <span class="badge badge-gold">${fmtSom(g.price_som)} so'm</span>
              </div>
              <div class="btn-row" style="margin-top:6px">
                <button class="btn btn-success btn-sm" data-adm-gf="${g.id}" data-act="delivered">${pe('✅')} Yuborildi</button>
                <button class="btn btn-danger btn-sm" data-adm-gf="${g.id}" data-act="cancelled">${pe('❌')} Bekor</button>
              </div>
            </div>
          `).join('')}
          ${(adm.shop_orders || []).map((o) => `
            <div class="rank-row" style="flex-direction:column;align-items:stretch;margin-bottom:8px">
              <div style="display:flex;justify-content:space-between;align-items:center">
                <div><div class="rank-name">#${o.id} ${esc(o.title)} • ${esc(o.full_name)}</div><div class="rank-sub">Kimga: ${esc(o.target)}${o.bonus_text ? ` • ${esc(o.bonus_text)}` : ''}${o.note ? ` • ${esc(o.note)}` : ''}</div></div>
                <span class="badge badge-gold">${fmtSom(o.price_som)} so'm</span>
              </div>
              <div class="btn-row" style="margin-top:6px">
                <button class="btn btn-success btn-sm" data-adm-sh="${o.id}" data-act="delivered">${pe('✅')} Bajarildi</button>
                <button class="btn btn-danger btn-sm" data-adm-sh="${o.id}" data-act="cancelled">${pe('❌')} Bekor</button>
              </div>
            </div>
          `).join('')}
        ` : `<div class="empty-box">Kutilayotgan buyurtmalar yo'q.</div>`}
      </div>

      <div class="card glass">
        <div class="section-head"><h3 class="section-title">${pe('💸')} Stars yechish so'rovlari</h3></div>
        ${adm.withdrawals.length ? adm.withdrawals.map((w) => `
          <div class="rank-row" style="flex-direction:column;align-items:stretch;margin-bottom:8px">
            <div style="display:flex;justify-content:space-between;align-items:center">
              <div><div class="rank-name">#${w.id} • ${esc(w.full_name)}</div><div class="rank-sub">ID: ${w.user_id}</div></div>
              <span class="badge badge-gold">${w.amount} ⭐</span>
            </div>
            <div class="btn-row" style="margin-top:6px">
              <button class="btn btn-success btn-sm" data-adm-wd="${w.id}" data-act="paid">${pe('✅')} To'landi</button>
              <button class="btn btn-danger btn-sm" data-adm-wd="${w.id}" data-act="rejected">${pe('❌')} Rad etish</button>
            </div>
          </div>
        `).join('') : `<div class="empty-box">Kutilayotgan so'rovlar yo'q.</div>`}
      </div>

      <div class="card glass stack">
        <div class="section-head" style="margin:0"><h3 class="section-title">${pe('💵')} To'lov kartasi &amp; So'm balans</h3></div>
        <div style="display:flex;gap:8px">
          <input id="adm-card-in" class="input" value="${esc(st.pay_card || '')}" placeholder="8600 .... .... .... (Ism)" />
          <button id="adm-card-btn" class="btn btn-gold btn-sm" style="width:auto;white-space:nowrap">Saqlash</button>
        </div>
        <div class="input-grid-2">
          <input id="adm-som-uid" class="input" type="number" placeholder="User ID" />
          <input id="adm-som-amt" class="input" type="number" placeholder="Summa (so'm)" />
        </div>
        <button id="adm-som-btn" class="btn btn-success btn-sm">${pe('💰')} So'm balans qo'shish</button>
      </div>

      <div class="card glass stack">
        <div class="section-head" style="margin:0"><h3 class="section-title">${pe('📢')} Xabar yuborish (Broadcast)</h3></div>
        <textarea id="adm-bc-text" class="textarea" rows="3" placeholder="Barcha foydalanuvchilarga yuboriladigan xabar..."></textarea>
        <button id="adm-bc-btn" class="btn btn-success btn-sm">${pe('📢')} Hammaga yuborish</button>
      </div>

      <div class="card glass stack">
        <div class="section-head" style="margin:0"><h3 class="section-title">${pe('🚫')} Majburiy kanaldan chiqib ketganlar</h3><span class="badge badge-danger">${(adm.left_users || []).length} ta</span></div>
        ${(adm.left_users || []).length ? `<div class="rank-list">${adm.left_users.map((u) => `
          <div class="rank-row" ${u.username ? `data-open-url="https://t.me/${esc(u.username)}" style="cursor:pointer"` : ''}>
            <div style="min-width:0">
              <div class="rank-name">${esc(u.full_name)} ${u.username ? `(@${esc(u.username)})` : ''}</div>
              <div class="rank-sub">ID: ${u.id} • Taklifchi: ${u.ref_username ? `@${esc(u.ref_username)}` : (u.referred_by || "yo'q")}</div>
              <div class="rank-sub" style="color:#fca5a5">${u.left_channel ? `Kanal: ${esc(u.left_channel)}` : ''}${u.left_at ? ` • ${fmtTs(u.left_at)}` : ''}</div>
            </div>
            <span class="badge badge-danger">🚪</span>
          </div>
        `).join('')}</div>` : `<div class="empty-box" style="padding:14px">Chiqib ketganlar yo'q.</div>`}
      </div>

      <div class="card glass stack">
        <div class="section-head" style="margin:0"><h3 class="section-title">${pe('📡')} Majburiy kanallar</h3></div>
        ${(adm.channels || []).length ? `<div class="rank-list">${adm.channels.map((c) => `
          <div class="rank-row">
            <div style="min-width:0"><div class="rank-name">${esc(c.title)}</div><div class="rank-sub">${c.username ? '@' + esc(c.username) : c.chat_id}</div></div>
            <button class="chip-del" data-adm-chdel="${c.id}">O'chirish</button>
          </div>
        `).join('')}</div>` : `<div class="hero-sub">Hozircha majburiy kanal yo'q.</div>`}
        <div style="display:flex;gap:8px">
          <input id="adm-ch-in" class="input" placeholder="@kanal yoki ID" />
          <button id="adm-ch-add" class="btn btn-primary btn-sm" style="width:auto;white-space:nowrap">${pe('➕')} Qo'shish</button>
        </div>
      </div>

      <div class="card glass stack">
        <div class="section-head" style="margin:0"><h3 class="section-title">${pe('👮')} Adminlar</h3></div>
        <div class="rank-list">
          ${(adm.primary_admins || []).map((id) => `<div class="rank-row"><div class="rank-name"><code>${id}</code></div><span class="badge badge-primary">Asosiy</span></div>`).join('')}
          ${(adm.db_admins || []).map((id) => `<div class="rank-row"><div class="rank-name"><code>${id}</code></div><button class="chip-del" data-adm-addel="${id}">O'chirish</button></div>`).join('')}
        </div>
        <div style="display:flex;gap:8px">
          <input id="adm-adm-in" class="input" type="number" placeholder="Admin Telegram ID" />
          <button id="adm-adm-add" class="btn btn-primary btn-sm" style="width:auto;white-space:nowrap">${pe('➕')} Qo'shish</button>
        </div>
      </div>

      <div class="card glass stack">
        <div class="section-head" style="margin:0"><h3 class="section-title">${pe('⚙️')} Sozlamalar &amp; To'lov kanali</h3></div>
        <div style="display:flex;gap:8px">
          <input id="adm-pay-in" class="input" value="${esc(st.pay_channel || '')}" placeholder="@tolov_kanali" />
          <button id="adm-pay-btn" class="btn btn-gold btn-sm" style="width:auto;white-space:nowrap">Saqlash</button>
        </div>
        <div class="input-grid-3">
          <div><div class="field-lbl">Taklif ⭐</div><input id="set-ref" class="input" type="number" value="${st.ref_reward}" /></div>
          <div><div class="field-lbl">Min yechish</div><input id="set-min" class="input" type="number" value="${st.min_withdraw}" /></div>
          <div><div class="field-lbl">Batl (soat)</div><input id="set-hrs" class="input" type="number" value="${st.battle_hours}" /></div>
        </div>
        <button id="save-set-btn" class="btn btn-primary btn-sm">${pe('✅')} Sozlamalarni saqlash</button>
      </div>

      <div class="card glass stack">
        <div class="section-head" style="margin:0"><h3 class="section-title">${pe('⚡')} Boost &amp; ${pe('🚫')} Ban</h3></div>
        <div class="input-grid-3">
          <input id="adm-boost-uid" class="input" type="number" placeholder="User ID" />
          <input id="adm-boost-val" class="input" type="number" placeholder="Stars" />
          <input id="adm-boost-days" class="input" type="number" placeholder="Kun" />
        </div>
        <button id="adm-boost-btn" class="btn btn-gold btn-sm">${pe('⚡')} Boost yangilash</button>
        <div style="display:flex;gap:8px">
          <input id="adm-ban-uid" class="input" type="number" placeholder="Foydalanuvchi ID" />
          <button id="adm-ban-btn" class="btn btn-danger btn-sm" style="width:auto;white-space:nowrap">${pe('🚫')} Ban / Unban</button>
        </div>
      </div>
    `;
  }

  function bindViewEvents() {
    const root = $('view-root');
    root.querySelectorAll('[data-open-url]').forEach((el) => {
      el.addEventListener('click', (e) => {
        e.preventDefault();
        haptic('light');
        openLink(el.getAttribute('data-open-url'));
      });
    });

    const onClick = (id, fn) => { const el = $(id); if (el) el.addEventListener('click', fn); };

    onClick('withdraw-btn', async () => {
      haptic('medium');
      $('withdraw-btn').disabled = true;
      try {
        const r = await api('/api/withdraw', { method: 'POST' });
        haptic('success');
        showToast(`✅ #${r.wid} so'rov yuborildi (${r.amount} ⭐)!`);
        await reload();
      } catch (e) { haptic('error'); showToast(e.message); $('withdraw-btn').disabled = false; }
    });

    onClick('copy-ref-btn', async () => {
      haptic('light');
      try { await navigator.clipboard.writeText(state.data.user.ref_link); showToast('📋 Taklif havolasi nusxalandi!'); }
      catch (_) { showToast(state.data.user.ref_link); }
    });
    onClick('share-ref-btn', () => { haptic('light'); openLink(state.data.user.share_url); });
    onClick('pay-ch-btn', () => { haptic('light'); openLink(`https://t.me/${state.data.settings.pay_channel.replace(/^@/, '')}`); });

    const toggleTu = () => { haptic('light'); state.showTopupForm = !state.showTopupForm; renderView(); };
    onClick('cab-topup-btn', toggleTu);
    onClick('gifts-topup-btn', toggleTu);
    onClick('close-topup-btn', () => { state.showTopupForm = false; renderView(); });
    onClick('cab-gift-btn', () => { haptic('light'); switchTab('gifts'); });

    root.querySelectorAll('[data-tu-preset]').forEach((b) => b.addEventListener('click', () => { $('tu-amount').value = b.getAttribute('data-tu-preset'); }));
    onClick('tu-submit-btn', async () => {
      haptic('medium'); $('tu-submit-btn').disabled = true;
      try {
        const r = await api('/api/topup', { method: 'POST', body: { amount: Number($('tu-amount').value), note: $('tu-note').value } });
        haptic('success'); state.showTopupForm = false; showToast(`✅ #${r.tid} to'ldirish so'rovi yuborildi!`); await reload();
      } catch (e) { haptic('error'); showToast(e.message); $('tu-submit-btn').disabled = false; }
    });

    root.querySelectorAll('[data-stab]').forEach((b) => b.addEventListener('click', () => { haptic('light'); state.shopTab = b.getAttribute('data-stab'); renderView(); }));
    root.querySelectorAll('[data-rfilter]').forEach((b) => b.addEventListener('click', () => { haptic('light'); state.refFilter = b.getAttribute('data-rfilter'); renderView(); }));
    root.querySelectorAll('[data-atab]').forEach((b) => b.addEventListener('click', () => { haptic('light'); state.arenaTab = b.getAttribute('data-atab'); renderView(); }));
    root.querySelectorAll('[data-csub]').forEach((b) => b.addEventListener('click', () => { haptic('light'); state.contestSub = b.getAttribute('data-csub'); renderView(); }));
    root.querySelectorAll('[data-bfilter]').forEach((b) => b.addEventListener('click', () => { state.battleFilter = b.getAttribute('data-bfilter'); renderView(); }));
    root.querySelectorAll('[data-nfilter]').forEach((b) => b.addEventListener('click', () => { state.nftFilter = b.getAttribute('data-nfilter'); renderView(); }));
    root.querySelectorAll('[data-afilter]').forEach((b) => b.addEventListener('click', () => { state.aucFilter = b.getAttribute('data-afilter'); renderView(); }));
    root.querySelectorAll('[data-cfilter]').forEach((b) => b.addEventListener('click', () => { state.contestFilter = b.getAttribute('data-cfilter'); renderView(); }));

    root.querySelectorAll('[data-gpick]').forEach((c) => c.addEventListener('click', () => {
      haptic('light'); state.selectedGift = c.getAttribute('data-gpick'); renderView();
      const box = $('gift-buy-box'); if (box) box.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
    }));
    root.querySelectorAll('[data-spick]').forEach((c) => c.addEventListener('click', () => {
      haptic('light'); state.selectedShopKey = c.getAttribute('data-spick'); renderView();
      const box = $('shop-buy-box'); if (box) box.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
    }));

    onClick('gf-buy-btn', async () => {
      haptic('medium'); $('gf-buy-btn').disabled = true;
      try {
        const r = await api('/api/gifts/buy', { method: 'POST', body: { gift_key: state.selectedGift, target: $('gf-target').value, note: $('gf-note').value } });
        haptic('success'); state.selectedGift = null;
        showToast(r.status === 'delivered' ? `✅ Gift yuborildi (#${r.order_id})!` : `✅ Buyurtma #${r.order_id} qabul qilindi!`);
        await reload();
      } catch (e) { haptic('error'); showToast(e.message); $('gf-buy-btn').disabled = false; }
    });

    onClick('sf-buy-btn', async () => {
      haptic('medium'); $('sf-buy-btn').disabled = true;
      try {
        const r = await api('/api/shop/buy', { method: 'POST', body: { item_key: state.selectedShopKey, target: $('sf-target').value, note: $('sf-note').value } });
        haptic('success'); state.selectedShopKey = null; showToast(`✅ Buyurtma #${r.order_id} qabul qilindi!`); await reload();
      } catch (e) { haptic('error'); showToast(e.message); $('sf-buy-btn').disabled = false; }
    });

    // Battles
    onClick('toggle-bform-btn', () => { state.showBattleForm = !state.showBattleForm; renderView(); });
    onClick('ovoz-guide-btn', () => showToast("Kanalda #ovozbatl Sarlavha deb yozing (bot admin bo'lishi shart)"));
    onClick('bf-submit-btn', async () => {
      haptic('medium'); $('bf-submit-btn').disabled = true;
      try {
        await api('/api/battles', { method: 'POST', body: { channel: $('bf-ch').value, title: $('bf-title').value, body: $('bf-body').value, names: $('bf-names').value, max_part: Number($('bf-max').value), hours: Number($('bf-hrs').value) } });
        haptic('success'); state.showBattleForm = false; showToast('✅ Batl kanalga joylandi!'); await reload();
      } catch (e) { haptic('error'); showToast(e.message); $('bf-submit-btn').disabled = false; }
    });
    root.querySelectorAll('[data-bvote]').forEach((row) => row.addEventListener('click', async () => {
      if (row.getAttribute('data-active') !== '1') return;
      haptic('medium');
      try {
        await api(`/api/battles/${row.getAttribute('data-bvote')}/vote`, { method: 'POST', body: { idx: Number(row.getAttribute('data-idx')) } });
        haptic('success'); showToast('✅ Ovozingiz qabul qilindi!'); await reload();
      } catch (e) { haptic('error'); showToast(e.message); if (e.payload && e.payload.channel && e.payload.channel.url) openLink(e.payload.channel.url); }
    }));
    root.querySelectorAll('[data-bjoin]').forEach((b) => b.addEventListener('click', async () => {
      b.disabled = true;
      try { await api(`/api/battles/${b.getAttribute('data-bjoin')}/join`, { method: 'POST' }); haptic('success'); showToast("✅ Qo'shildingiz!"); await reload(); }
      catch (e) { showToast(e.message); b.disabled = false; }
    }));
    root.querySelectorAll('[data-btime]').forEach((b) => b.addEventListener('click', async () => {
      try { await api(`/api/battles/${b.getAttribute('data-btime')}/time`, { method: 'POST', body: { delta_sec: Number(b.getAttribute('data-delta')) } }); haptic('success'); showToast('⏳ Vaqt yangilandi!'); await reload(); }
      catch (e) { showToast(e.message); }
    }));
    root.querySelectorAll('[data-btime-custom]').forEach((b) => b.addEventListener('click', async () => {
      const val = window.prompt('Hozirdan necha soatdan keyin tugasin? (masalan: 12 yoki 0.5)', '24');
      if (!val) return;
      const hrs = parseFloat(val.replace(',', '.'));
      if (Number.isNaN(hrs)) return showToast("❗ Noto'g'ri son");
      try { await api(`/api/battles/${b.getAttribute('data-btime-custom')}/time`, { method: 'POST', body: { hours: hrs } }); haptic('success'); showToast('⏳ Vaqt yangilandi!'); await reload(); }
      catch (e) { showToast(e.message); }
    }));
    root.querySelectorAll('[data-bfinish]').forEach((b) => b.addEventListener('click', async () => {
      b.disabled = true;
      try { await api(`/api/battles/${b.getAttribute('data-bfinish')}/finish`, { method: 'POST' }); showToast('🏁 Yakunlandi!'); await reload(); }
      catch (e) { showToast(e.message); b.disabled = false; }
    }));

    // NFT Battles
    onClick('toggle-nform-btn', () => { state.showNftForm = !state.showNftForm; renderView(); });
    onClick('nf-submit-btn', async () => {
      haptic('medium'); $('nf-submit-btn').disabled = true;
      try {
        await api('/api/nft-battles', { method: 'POST', body: { channel: $('nf-ch').value, title: $('nf-title').value, prize: $('nf-prize').value, max_part: Number($('nf-max').value), hours: Number($('nf-hrs').value) } });
        haptic('success'); state.showNftForm = false; showToast('✅ NFT Batl yaratildi!'); await reload();
      } catch (e) { haptic('error'); showToast(e.message); $('nf-submit-btn').disabled = false; }
    });
    root.querySelectorAll('[data-njoin-open]').forEach((b) => b.addEventListener('click', () => {
      const id = Number(b.getAttribute('data-njoin-open'));
      state.joinNftId = state.joinNftId === id ? null : id; renderView();
    }));
    root.querySelectorAll('[data-njem]').forEach((b) => b.addEventListener('click', () => { state.joinNftEmoji = b.getAttribute('data-njem'); renderView(); }));
    onClick('nj-submit-btn', async () => {
      $('nj-submit-btn').disabled = true;
      try {
        await api(`/api/nft-battles/${state.joinNftId}/join`, { method: 'POST', body: { nft_name: $('nj-name').value, nft_link: $('nj-link').value, emoji: state.joinNftEmoji } });
        haptic('success'); state.joinNftId = null; showToast('✅ NFT qo\'shildi!'); await reload();
      } catch (e) { haptic('error'); showToast(e.message); $('nj-submit-btn').disabled = false; }
    });
    root.querySelectorAll('[data-nvote]').forEach((row) => row.addEventListener('click', async () => {
      if (row.getAttribute('data-active') !== '1') return;
      try {
        await api(`/api/nft-battles/${row.getAttribute('data-nvote')}/vote`, { method: 'POST', body: { idx: Number(row.getAttribute('data-idx')) } });
        haptic('success'); showToast('✅ Ovozingiz qabul qilindi!'); await reload();
      } catch (e) { haptic('error'); showToast(e.message); if (e.payload && e.payload.channel && e.payload.channel.url) openLink(e.payload.channel.url); }
    }));
    root.querySelectorAll('[data-ntime]').forEach((b) => b.addEventListener('click', async () => {
      try { await api(`/api/nft-battles/${b.getAttribute('data-ntime')}/time`, { method: 'POST', body: { delta_sec: Number(b.getAttribute('data-delta')) } }); showToast('⏳ Vaqt yangilandi!'); await reload(); }
      catch (e) { showToast(e.message); }
    }));
    root.querySelectorAll('[data-nfinish]').forEach((b) => b.addEventListener('click', async () => {
      b.disabled = true;
      try { await api(`/api/nft-battles/${b.getAttribute('data-nfinish')}/finish`, { method: 'POST' }); showToast('🏁 Yakunlandi!'); await reload(); }
      catch (e) { showToast(e.message); b.disabled = false; }
    }));

    // Auctions
    onClick('toggle-aform-btn', () => { state.showAucForm = !state.showAucForm; renderView(); });
    onClick('af-submit-btn', async () => {
      $('af-submit-btn').disabled = true;
      try {
        await api('/api/auctions', { method: 'POST', body: { channel: $('af-ch').value, title: $('af-title').value, desc: $('af-desc').value, currency: $('af-cur').value, start_price: Number($('af-start').value), min_step: Number($('af-step').value), hours: Number($('af-hrs').value) } });
        haptic('success'); state.showAucForm = false; showToast('✅ Auksion ishga tushirildi!'); await reload();
      } catch (e) { haptic('error'); showToast(e.message); $('af-submit-btn').disabled = false; }
    });
    root.querySelectorAll('[data-auc-bid]').forEach((b) => b.addEventListener('click', async () => {
      const aid = b.getAttribute('data-auc-bid');
      b.disabled = true;
      try {
        const r = await api(`/api/auctions/${aid}/bid`, { method: 'POST', body: { amount: Number($(`auc-in-${aid}`).value) } });
        haptic('success'); showToast(r.message || '✅ Stavka qabul qilindi!'); await reload();
      } catch (e) { haptic('error'); showToast(e.message); b.disabled = false; }
    }));
    root.querySelectorAll('[data-auc-fin]').forEach((b) => b.addEventListener('click', async () => {
      b.disabled = true;
      try { await api(`/api/auctions/${b.getAttribute('data-auc-fin')}/finish`, { method: 'POST' }); showToast('🏁 Auksion yakunlandi!'); await reload(); }
      catch (e) { showToast(e.message); b.disabled = false; }
    }));

    // Contests & Random
    onClick('toggle-cform-btn', () => { state.showContestForm = !state.showContestForm; renderView(); });
    onClick('cf-submit-btn', async () => {
      $('cf-submit-btn').disabled = true;
      try {
        await api('/api/contests', { method: 'POST', body: { channel: $('cf-ch').value, title: $('cf-title').value, prize: $('cf-prize').value, extra: $('cf-extra').value, max_part: Number($('cf-max').value), winners: Number($('cf-win').value) } });
        haptic('success'); state.showContestForm = false; showToast('✅ Konkurs joylandi!'); await reload();
      } catch (e) { haptic('error'); showToast(e.message); $('cf-submit-btn').disabled = false; }
    });
    root.querySelectorAll('[data-cjoin]').forEach((b) => b.addEventListener('click', async () => {
      b.disabled = true;
      try { await api(`/api/contests/${b.getAttribute('data-cjoin')}/join`, { method: 'POST' }); haptic('success'); showToast('✅ Omad!'); await reload(); }
      catch (e) { showToast(e.message); b.disabled = false; }
    }));
    root.querySelectorAll('[data-cfinish]').forEach((b) => b.addEventListener('click', async () => {
      b.disabled = true;
      try { await api(`/api/contests/${b.getAttribute('data-cfinish')}/finish`, { method: 'POST' }); showToast('🏁 Yakunlandi!'); await reload(); }
      catch (e) { showToast(e.message); b.disabled = false; }
    }));

    onClick('rnd-num-btn', () => {
      const lo = parseInt($('rnd-min').value, 10), hi = parseInt($('rnd-max').value, 10), cnt = parseInt($('rnd-cnt').value, 10) || 1;
      if (Number.isNaN(lo) || Number.isNaN(hi) || lo > hi || hi - lo > 1e9) return showToast("❗ Oraliq noto'g'ri");
      if (cnt < 1 || cnt > Math.min(50, hi - lo + 1)) return showToast("❗ Soni noto'g'ri");
      const picked = new Set();
      while (picked.size < cnt) picked.add(lo + Math.floor(Math.random() * (hi - lo + 1)));
      state.rndResult = Array.from(picked).join(', '); renderView();
    });
    onClick('rnd-list-btn', () => {
      const items = $('rnd-items').value.split(/[\n,]+/).map((s) => s.trim()).filter(Boolean);
      const cnt = parseInt($('rnd-win-cnt').value, 10) || 1;
      if (items.length < 2) return showToast('❗ Kamida 2 ta variant kiriting');
      if (cnt < 1 || cnt > items.length) return showToast(`❗ 1 dan ${items.length} gacha`);
      const copy = items.slice();
      for (let i = copy.length - 1; i > 0; i--) { const j = Math.floor(Math.random() * (i + 1)); [copy[i], copy[j]] = [copy[j], copy[i]]; }
      state.rndListResult = '🏆 ' + copy.slice(0, cnt).join(', '); renderView();
    });
    onClick('rnd-coin-btn', () => { state.rndDice = null; state.rndCoin = Math.random() < 0.5 ? '🦅 Gerb' : '🔢 Raqam'; renderView(); });
    onClick('rnd-dice-btn', () => { state.rndCoin = null; state.rndDice = `🎲 Kubik: ${1 + Math.floor(Math.random() * 6)}`; renderView(); });

    // Admin actions
    const admAct = (attr, urlFn, msg) => root.querySelectorAll(`[${attr}]`).forEach((b) => b.addEventListener('click', async () => {
      b.disabled = true;
      try { await api(urlFn(b.getAttribute(attr)), { method: 'POST', body: { action: b.getAttribute('data-act') } }); haptic('success'); showToast(msg); await reload(); }
      catch (e) { showToast(e.message); b.disabled = false; }
    }));
    admAct('data-adm-tu', (id) => `/api/admin/topup/${id}`, "✅ To'ldirish yangilandi");
    admAct('data-adm-gf', (id) => `/api/admin/gift/${id}`, '✅ Gift buyurtma yangilandi');
    admAct('data-adm-sh', (id) => `/api/admin/shop/${id}`, '✅ Buyurtma yangilandi');
    admAct('data-adm-wd', (id) => `/api/admin/withdraw/${id}`, "✅ So'rov yangilandi");

    onClick('adm-card-btn', async () => {
      try { await api('/api/admin/pay-card', { method: 'POST', body: { card: $('adm-card-in').value } }); showToast('✅ Karta saqlandi'); await reload(); }
      catch (e) { showToast(e.message); }
    });
    onClick('adm-som-btn', async () => {
      try { await api('/api/admin/som', { method: 'POST', body: { user_id: Number($('adm-som-uid').value), amount: Number($('adm-som-amt').value) } }); showToast("✅ So'm balans yangilandi"); await reload(); }
      catch (e) { showToast(e.message); }
    });
    onClick('adm-bc-btn', async () => {
      $('adm-bc-btn').disabled = true;
      try { const r = await api('/api/admin/broadcast', { method: 'POST', body: { text: $('adm-bc-text').value } }); $('adm-bc-text').value = ''; showToast(`📢 Yuborildi (${r.total} ta)`); }
      catch (e) { showToast(e.message); } finally { $('adm-bc-btn').disabled = false; }
    });
    onClick('adm-ch-add', async () => {
      try { await api('/api/admin/channels', { method: 'POST', body: { channel: $('adm-ch-in').value } }); showToast("✅ Kanal qo'shildi"); await reload(); }
      catch (e) { showToast(e.message); }
    });
    root.querySelectorAll('[data-adm-chdel]').forEach((b) => b.addEventListener('click', async () => {
      try { await api(`/api/admin/channels/${b.getAttribute('data-adm-chdel')}/delete`, { method: 'POST' }); showToast("🗑 O'chirildi"); await reload(); }
      catch (e) { showToast(e.message); }
    }));
    onClick('adm-adm-add', async () => {
      try { await api('/api/admin/admins', { method: 'POST', body: { user_id: $('adm-adm-in').value } }); showToast("✅ Admin qo'shildi"); await reload(); }
      catch (e) { showToast(e.message); }
    });
    root.querySelectorAll('[data-adm-addel]').forEach((b) => b.addEventListener('click', async () => {
      try { await api(`/api/admin/admins/${b.getAttribute('data-adm-addel')}/delete`, { method: 'POST' }); showToast("🗑 O'chirildi"); await reload(); }
      catch (e) { showToast(e.message); }
    }));
    onClick('adm-pay-btn', async () => {
      try { await api('/api/admin/pay-channel', { method: 'POST', body: { channel: $('adm-pay-in').value } }); showToast('✅ Saqlandi'); await reload(); }
      catch (e) { showToast(e.message); }
    });
    onClick('save-set-btn', async () => {
      try { await api('/api/admin/settings', { method: 'POST', body: { ref_reward: Number($('set-ref').value), min_withdraw: Number($('set-min').value), battle_hours: Number($('set-hrs').value) } }); showToast('✅ Sozlamalar saqlandi'); await reload(); }
      catch (e) { showToast(e.message); }
    });
    onClick('adm-boost-btn', async () => {
      try { await api('/api/admin/boost', { method: 'POST', body: { user_id: Number($('adm-boost-uid').value), stars: Number($('adm-boost-val').value || 0), days: Number($('adm-boost-days').value || 0) } }); showToast('⚡ Boost yangilandi'); }
      catch (e) { showToast(e.message); }
    });
    onClick('adm-ban-btn', async () => {
      try { const r = await api('/api/admin/ban', { method: 'POST', body: { user_id: $('adm-ban-uid').value } }); showToast(r.banned ? '🚫 Bloklandi' : '✅ Blokdan chiqarildi'); }
      catch (e) { showToast(e.message); }
    });
  }

  function switchTab(tab) {
    state.tab = tab;
    document.querySelectorAll('.nav-item').forEach((n) => n.classList.toggle('active', n.getAttribute('data-tab') === tab));
    renderView();
  }

  function renderView() {
    const root = $('view-root');
    if (state.tab === 'cabinet') root.innerHTML = renderCabinet();
    else if (state.tab === 'gifts') root.innerHTML = renderShop();
    else if (state.tab === 'arena') root.innerHTML = renderArena();
    else if (state.tab === 'contests') root.innerHTML = renderContestsTab();
    else if (state.tab === 'admin') root.innerHTML = renderAdmin();
    bindViewEvents();
    mountPremiumEmojis(root);
  }

  async function reload() {
    $('refresh-btn').classList.add('spinning');
    try {
      const data = await api('/api/bootstrap');
      state.data = data;
      $('loader').classList.add('hidden');
      $('auth-error').classList.add('hidden');
      $('bottom-nav').classList.remove('hidden');
      renderHeader();
      renderSubGate();
      renderView();
      mountPremiumEmojis(document);
    } catch (e) {
      $('loader').classList.add('hidden');
      if (e.status === 401 || e.status === 403) {
        $('auth-error').classList.remove('hidden');
        $('auth-error-msg').textContent = e.message;
        mountPremiumEmojis($('auth-error'));
      } else {
        showToast(e.message);
      }
    } finally {
      $('refresh-btn').classList.remove('spinning');
    }
  }

  document.querySelectorAll('.nav-item').forEach((btn) => {
    btn.addEventListener('click', () => {
      haptic('light');
      switchTab(btn.getAttribute('data-tab'));
    });
  });

  $('refresh-btn').addEventListener('click', () => {
    haptic('light');
    reload();
  });

  reload();
})();
