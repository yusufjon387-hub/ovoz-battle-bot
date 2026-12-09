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

  const state = {
    tab: 'cabinet',
    battleFilter: 'active',
    contestFilter: 'active',
    exploreTab: 'rating',
    showBattleForm: false,
    showContestForm: false,
    data: null,
    emojiJsonCache: new Map(),
    rndResult: null,
    rndListResult: null,
    rndCoin: null,
    rndDice: null,
  };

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
    toastTimer = setTimeout(() => el.classList.add('hidden'), 2800);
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
    const map = (state.data && state.data.emoji_map) || {};
    const nodes = root.querySelectorAll('.pe[data-emoji]:not([data-mounted])');
    nodes.forEach(async (el) => {
      el.setAttribute('data-mounted', '1');
      const key = (el.getAttribute('data-emoji') || '').replace(/\ufe0f/g, '');
      const eid = map[key];
      if (!eid) return;
      const asset = await loadEmojiJson(eid);
      if (!asset) return;
      if (asset.kind === 'lottie' && window.lottie) {
        el.innerHTML = '';
        window.lottie.loadAnimation({
          container: el,
          renderer: 'svg',
          loop: true,
          autoplay: true,
          animationData: asset.data,
        });
      } else if (asset.kind === 'webp') {
        el.innerHTML = `<img src="${asset.url}" alt="${esc(key)}" />`;
      }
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
    $('top-stars-val').textContent = user.stars;
    const av = $('user-avatar');
    if (user.photo_url) {
      av.innerHTML = `<img src="${esc(user.photo_url)}" alt="" />`;
    } else {
      av.textContent = (user.full_name || 'U').trim().charAt(0).toUpperCase();
    }
    $('nav-admin').classList.toggle('hidden', !user.is_admin);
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

  function renderCabinet() {
    const { user, settings } = state.data;
    const minW = settings.min_withdraw || 15;
    const pct = Math.min(100, Math.round((user.stars / minW) * 100));
    const canWithdraw = user.stars >= minW;
    const payUser = settings.pay_channel ? settings.pay_channel.replace(/^@/, '') : '';

    return `
      <div class="card hero-card glass">
        <div class="hero-top">
          <div>
            <div class="hero-label">Sizning balansingiz</div>
            <div class="hero-balance">${pe('💰', 'pe-lg')} <span>${user.stars}</span> <span style="font-size:17px;color:#fcd34d">Stars</span></div>
          </div>
          ${user.boost_active
            ? `<span class="badge badge-gold">${pe('⚡')} Boost ${user.boost_value}⭐ (${user.boost_days}k)</span>`
            : `<span class="badge badge-primary">${pe('⚡')} ${user.reward}⭐ / do'st</span>`}
        </div>
        <div class="progress-track"><div class="progress-fill" style="width:${pct}%"></div></div>
        <div class="progress-meta">
          <span>Yechib olish chegarasi</span>
          <span>${user.stars} / ${minW} Stars (${pct}%)</span>
        </div>
        <button id="withdraw-btn" class="btn ${canWithdraw ? 'btn-gold' : 'btn-ghost'}" ${canWithdraw ? '' : 'disabled'}>
          ${pe('💸')} ${canWithdraw ? `Stars yechish (${user.stars} ⭐)` : `Yechish uchun yana ${minW - user.stars} ⭐ kerak`}
        </button>
      </div>

      <div class="stats-row">
        <div class="stat-box glass">
          <div>${pe('👥', 'pe-md')}</div>
          <div class="stat-val">${user.referrals}</div>
          <div class="stat-lbl">Takliflar</div>
        </div>
        <div class="stat-box glass">
          <div>${pe('🔥', 'pe-md')}</div>
          <div class="stat-val">${user.earned}</div>
          <div class="stat-lbl">Jami topilgan</div>
        </div>
        <div class="stat-box glass">
          <div>${pe('⚡', 'pe-md')}</div>
          <div class="stat-val">+${user.reward}</div>
          <div class="stat-lbl">Har do'stga</div>
        </div>
      </div>

      <div class="card glass">
        <div class="section-head">
          <h3 class="section-title">${pe('🚀')} Do'stlarni taklif qilish</h3>
          <span class="badge badge-success">+${user.reward} ⭐</span>
        </div>
        <div class="hero-sub">Havolani do'stlaringizga ulashing — botga kirib kanallarga obuna bo'lishsa hisobingizga Stars qo'shiladi.</div>
        <div class="ref-box" id="ref-link-box">${esc(user.ref_link)}</div>
        <div class="btn-row">
          <button id="copy-ref-btn" class="btn btn-ghost btn-sm">${pe('📝')} Nusxalash</button>
          <button id="share-ref-btn" class="btn btn-success btn-sm">${pe('🚀')} Ulashish</button>
        </div>
      </div>

      <div class="card glass">
        <div class="section-head">
          <h3 class="section-title">${pe('💳')} To'lov kanali va ma'lumot</h3>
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

  function renderBattles() {
    const items = (state.data.battles || []).filter((b) => b.status === state.battleFilter);
    const defHours = (state.data.settings && state.data.settings.battle_hours) || 24;
    return `
      <div class="btn-row" style="margin-bottom:10px">
        <button id="toggle-bform-btn" class="btn btn-primary btn-sm">${pe('⚔️')} ${state.showBattleForm ? 'Yopish' : 'Yangi Batl yaratish'}</button>
        <button id="ovoz-guide-btn" class="btn btn-ghost btn-sm">${pe('🎙')} #ovozbatl info</button>
      </div>
      ${state.showBattleForm ? `
        <div class="card glass stack">
          <div class="section-head" style="margin:0"><h3 class="section-title">${pe('⚔️')} Yangi Ovoz Batl</h3></div>
          <div class="hero-sub">Bot kanalingizda admin bo'lishi shart.</div>
          <div><div class="field-lbl">Kanal @username yoki ID *</div><input id="bf-ch" class="input" placeholder="@mening_kanalim" /></div>
          <div><div class="field-lbl">Batl sarlavhasi (ixtiyoriy)</div><input id="bf-title" class="input" placeholder="XAYRULLAYEV CMBK !" /></div>
          <div><div class="field-lbl">Post matni (ixtiyoriy, {soni} ishlaydi)</div><textarea id="bf-body" class="textarea" rows="2" placeholder="Standart matn uchun bo'sh qoldiring"></textarea></div>
          <div><div class="field-lbl">Oldindan ishtirokchilar (ixtiyoriy, yangi qator/vergul)</div><textarea id="bf-names" class="textarea" rows="2" placeholder="@ali&#10;@vali"></textarea></div>
          <div class="input-grid-2">
            <div><div class="field-lbl">Maks. ishtirokchi (2-90)</div><input id="bf-max" class="input" type="number" value="50" min="2" max="90" /></div>
            <div><div class="field-lbl">Davomiyligi (soat)</div><input id="bf-hrs" class="input" type="number" value="${defHours}" min="1" max="720" /></div>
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
            ${b.channel_username
              ? `<a href="#" class="badge badge-primary" data-open-url="https://t.me/${esc(b.channel_username)}">@${esc(b.channel_username)}</a>`
              : (b.channel_title ? `<span class="badge">${esc(b.channel_title)}</span>` : '')}
          </div>
          <div class="battle-title">${esc(b.title)}</div>
          ${b.status === 'active' && !b.user_joined && b.options.length < b.max_part
            ? `<button class="btn btn-success btn-sm" style="margin:8px 0 4px" data-bjoin="${b.id}">${pe('➕')} Batlga qo'shilish (${b.options.length}/${b.max_part})</button>`
            : (b.user_joined ? `<div class="badge badge-success" style="margin:6px 0">${pe('✅')} Siz batlda qatnashyapsiz</div>` : '')}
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
            }).join('') : `<div class="empty-box">Hali ishtirokchilar yo'q — birinchi bo'lib qo'shiling!</div>`}
          </div>
          ${b.status === 'active' && b.can_finish
            ? `<button class="btn btn-danger btn-sm divider-gap" data-bfinish="${b.id}">${pe('🏁')} Batlni yakunlash</button>`
            : ''}
        </div>
      `).join('') : `
        <div class="card glass empty-box">
          ${pe('🎙', 'pe-lg')}<br/><br/>
          Hozircha ${state.battleFilter === 'active' ? 'faol' : 'yakunlangan'} batllar yo'q.<br/>
          Yuqoridagi <b>«Yangi Batl yaratish»</b> tugmasi orqali boshlang.
        </div>
      `}
    `;
  }

  function renderContests() {
    const items = (state.data.contests || []).filter((c) => c.status === state.contestFilter);
    return `
      <button id="toggle-cform-btn" class="btn btn-success btn-sm" style="margin-bottom:10px">${pe('🎉')} ${state.showContestForm ? 'Yopish' : 'Yangi Konkurs yaratish'}</button>
      ${state.showContestForm ? `
        <div class="card glass stack">
          <div class="section-head" style="margin:0"><h3 class="section-title">${pe('🎉')} Yangi Konkurs</h3></div>
          <div class="hero-sub">Bot kanalingizda admin bo'lishi shart.</div>
          <div><div class="field-lbl">Kanal @username *</div><input id="cf-ch" class="input" placeholder="@mening_kanalim" /></div>
          <div><div class="field-lbl">Konkurs nomi *</div><input id="cf-title" class="input" placeholder="TOP 1 GIFT" /></div>
          <div><div class="field-lbl">Sovrin *</div><input id="cf-prize" class="input" placeholder="Telegram Premium / Stars" /></div>
          <div><div class="field-lbl">Qo'shimcha majburiy kanallar (ixtiyoriy, bo'sh joy bilan)</div><input id="cf-extra" class="input" placeholder="@kanal2 @kanal3" /></div>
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
              ${c.status === 'active'
                ? `<span class="badge badge-success">${pe('🎉')} Faol</span>`
                : `<span class="badge">${pe('🏁')} Yakunlangan</span>`}
              <span class="badge badge-gold">${pe('🏆')} ${esc(c.prize)}</span>
              <span class="badge badge-primary">${c.winners} ta g'olib</span>
            </div>
            <div class="battle-title">${esc(c.title)}</div>
            <div class="progress-track"><div class="progress-fill green" style="width:${pct}%"></div></div>
            <div class="progress-meta">
              <span>Ishtirokchilar</span>
              <span>${c.participants} / ${c.max_part} (${pct}%)</span>
            </div>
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
      }).join('') : `
        <div class="card glass empty-box">
          ${pe('🎉', 'pe-lg')}<br/><br/>
          Hozircha ${state.contestFilter === 'active' ? 'faol' : 'yakunlangan'} konkurslar yo'q.
        </div>
      `}
    `;
  }

  function renderExplore() {
    const { rating, top_channels } = state.data;
    let body = '';
    if (state.exploreTab === 'rating') {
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
    } else if (state.exploreTab === 'channels') {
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
        <button class="seg-btn ${state.exploreTab === 'rating' ? 'active' : ''}" data-etab="rating">${pe('🏆')} Reyting</button>
        <button class="seg-btn ${state.exploreTab === 'channels' ? 'active' : ''}" data-etab="channels">${pe('🔥')} Kanallar</button>
        <button class="seg-btn ${state.exploreTab === 'random' ? 'active' : ''}" data-etab="random">${pe('🎲')} Random</button>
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
        <div class="admin-stat glass"><div class="lbl">${pe('🚀')} Takliflar</div><div class="val">${s.refs}</div></div>
        <div class="admin-stat glass"><div class="lbl">${pe('💰')} Balanslardagi</div><div class="val">${s.stars} ⭐</div></div>
        <div class="admin-stat glass"><div class="lbl">${pe('✅')} To'langan</div><div class="val">${s.paid} ⭐</div></div>
        <div class="admin-stat glass"><div class="lbl">${pe('💸')} Kutilayotgan</div><div class="val">${s.pend}</div></div>
        <div class="admin-stat glass"><div class="lbl">${pe('🎙')} Batl / Konkurs</div><div class="val">${s.battles} / ${s.contests}</div></div>
      </div>

      <div class="card glass">
        <div class="section-head"><h3 class="section-title">${pe('💸')} Yechib olish so'rovlari</h3></div>
        ${adm.withdrawals.length ? adm.withdrawals.map((w) => `
          <div class="rank-row" style="flex-direction:column;align-items:stretch;margin-bottom:8px">
            <div style="display:flex;justify-content:space-between;align-items:center">
              <div>
                <div class="rank-name">#${w.id} • ${esc(w.full_name)}</div>
                <div class="rank-sub">ID: ${w.user_id}${w.username ? ` • @${esc(w.username)}` : ''}</div>
              </div>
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
        <div class="section-head" style="margin:0"><h3 class="section-title">${pe('📢')} Xabar yuborish (Broadcast)</h3></div>
        <textarea id="adm-bc-text" class="textarea" rows="3" placeholder="Barcha foydalanuvchilarga yuboriladigan xabar..."></textarea>
        <button id="adm-bc-btn" class="btn btn-success btn-sm">${pe('📢')} Hammaga yuborish</button>
      </div>

      <div class="card glass stack">
        <div class="section-head" style="margin:0"><h3 class="section-title">${pe('📡')} Majburiy kanallar</h3></div>
        ${(adm.channels || []).length ? `<div class="rank-list">${adm.channels.map((c) => `
          <div class="rank-row">
            <div style="min-width:0">
              <div class="rank-name">${esc(c.title)}</div>
              <div class="rank-sub">${c.username ? '@' + esc(c.username) : c.chat_id}</div>
            </div>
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
          ${(adm.primary_admins || []).map((id) => `
            <div class="rank-row">
              <div class="rank-name"><code>${id}</code></div>
              <span class="badge badge-primary">Asosiy</span>
            </div>
          `).join('')}
          ${(adm.db_admins || []).map((id) => `
            <div class="rank-row">
              <div class="rank-name"><code>${id}</code></div>
              <button class="chip-del" data-adm-addel="${id}">O'chirish</button>
            </div>
          `).join('')}
        </div>
        <div style="display:flex;gap:8px">
          <input id="adm-adm-in" class="input" type="number" placeholder="Admin Telegram ID" />
          <button id="adm-adm-add" class="btn btn-primary btn-sm" style="width:auto;white-space:nowrap">${pe('➕')} Qo'shish</button>
        </div>
      </div>

      <div class="card glass stack">
        <div class="section-head" style="margin:0"><h3 class="section-title">${pe('💳')} To'lov kanali &amp; ${pe('⚙️')} Sozlamalar</h3></div>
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
        <div class="section-head" style="margin:0"><h3 class="section-title">${pe('⚡')} Boost berish</h3></div>
        <div class="input-grid-3">
          <input id="adm-boost-uid" class="input" type="number" placeholder="User ID" />
          <input id="adm-boost-val" class="input" type="number" placeholder="Stars" />
          <input id="adm-boost-days" class="input" type="number" placeholder="Kun (0=off)" />
        </div>
        <button id="adm-boost-btn" class="btn btn-gold btn-sm">${pe('⚡')} Boost yangilash</button>
      </div>

      <div class="card glass stack">
        <div class="section-head" style="margin:0"><h3 class="section-title">${pe('🚫')} Ban / Unban</h3></div>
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

    const wBtn = $('withdraw-btn');
    if (wBtn) {
      wBtn.addEventListener('click', async () => {
        haptic('medium');
        wBtn.disabled = true;
        try {
          const r = await api('/api/withdraw', { method: 'POST' });
          haptic('success');
          showToast(`✅ #${r.wid} so'rov yuborildi (${r.amount} ⭐)!`);
          await reload();
        } catch (e) {
          haptic('error');
          showToast(e.message);
          wBtn.disabled = false;
        }
      });
    }

    const copyBtn = $('copy-ref-btn');
    if (copyBtn) {
      copyBtn.addEventListener('click', async () => {
        haptic('light');
        try {
          await navigator.clipboard.writeText(state.data.user.ref_link);
          showToast('📋 Taklif havolasi nusxalandi!');
        } catch (_) {
          showToast(state.data.user.ref_link);
        }
      });
    }

    const shareBtn = $('share-ref-btn');
    if (shareBtn) {
      shareBtn.addEventListener('click', () => {
        haptic('light');
        openLink(state.data.user.share_url);
      });
    }

    const payBtn = $('pay-ch-btn');
    if (payBtn) {
      payBtn.addEventListener('click', () => {
        haptic('light');
        const ch = state.data.settings.pay_channel.replace(/^@/, '');
        openLink(`https://t.me/${ch}`);
      });
    }

    root.querySelectorAll('[data-bfilter]').forEach((btn) => {
      btn.addEventListener('click', () => {
        haptic('light');
        state.battleFilter = btn.getAttribute('data-bfilter');
        renderView();
      });
    });

    root.querySelectorAll('[data-cfilter]').forEach((btn) => {
      btn.addEventListener('click', () => {
        haptic('light');
        state.contestFilter = btn.getAttribute('data-cfilter');
        renderView();
      });
    });

    root.querySelectorAll('[data-etab]').forEach((btn) => {
      btn.addEventListener('click', () => {
        haptic('light');
        state.exploreTab = btn.getAttribute('data-etab');
        renderView();
      });
    });

    root.querySelectorAll('[data-bvote]').forEach((row) => {
      row.addEventListener('click', async () => {
        if (row.getAttribute('data-active') !== '1') return;
        const bid = row.getAttribute('data-bvote');
        const idx = Number(row.getAttribute('data-idx'));
        haptic('medium');
        try {
          await api(`/api/battles/${bid}/vote`, { method: 'POST', body: { idx } });
          haptic('success');
          showToast('✅ Ovozingiz qabul qilindi!');
          await reload();
        } catch (e) {
          haptic('error');
          showToast(e.message);
          if (e.payload && e.payload.channel && e.payload.channel.url) {
            openLink(e.payload.channel.url);
          }
        }
      });
    });

    root.querySelectorAll('[data-bjoin]').forEach((btn) => {
      btn.addEventListener('click', async () => {
        haptic('medium');
        btn.disabled = true;
        try {
          await api(`/api/battles/${btn.getAttribute('data-bjoin')}/join`, { method: 'POST' });
          haptic('success');
          showToast('✅ Batlga qo\'shildingiz!');
          await reload();
        } catch (e) {
          haptic('error');
          showToast(e.message);
          btn.disabled = false;
        }
      });
    });

    root.querySelectorAll('[data-cjoin]').forEach((btn) => {
      btn.addEventListener('click', async () => {
        haptic('medium');
        btn.disabled = true;
        try {
          await api(`/api/contests/${btn.getAttribute('data-cjoin')}/join`, { method: 'POST' });
          haptic('success');
          showToast('✅ Konkursga qo\'shildingiz! Omad!');
          await reload();
        } catch (e) {
          haptic('error');
          showToast(e.message);
          btn.disabled = false;
        }
      });
    });

    const rndNumBtn = $('rnd-num-btn');
    if (rndNumBtn) {
      rndNumBtn.addEventListener('click', () => {
        haptic('medium');
        const lo = parseInt($('rnd-min').value, 10);
        const hi = parseInt($('rnd-max').value, 10);
        const cnt = parseInt($('rnd-cnt').value, 10) || 1;
        if (Number.isNaN(lo) || Number.isNaN(hi) || lo > hi || hi - lo > 1e9) {
          return showToast('❗ Oraliq noto\'g\'ri');
        }
        if (cnt < 1 || cnt > Math.min(50, hi - lo + 1)) {
          return showToast('❗ Soni noto\'g\'ri');
        }
        const picked = new Set();
        while (picked.size < cnt) {
          picked.add(lo + Math.floor(Math.random() * (hi - lo + 1)));
        }
        state.rndResult = Array.from(picked).join(', ');
        renderView();
      });
    }

    const rndListBtn = $('rnd-list-btn');
    if (rndListBtn) {
      rndListBtn.addEventListener('click', () => {
        haptic('medium');
        const items = $('rnd-items').value.split(/[\n,]+/).map((s) => s.trim()).filter(Boolean);
        const cnt = parseInt($('rnd-win-cnt').value, 10) || 1;
        if (items.length < 2) return showToast('❗ Kamida 2 ta variant kiriting');
        if (cnt < 1 || cnt > items.length) return showToast(`❗ 1 dan ${items.length} gacha`);
        const copy = items.slice();
        for (let i = copy.length - 1; i > 0; i--) {
          const j = Math.floor(Math.random() * (i + 1));
          [copy[i], copy[j]] = [copy[j], copy[i]];
        }
        state.rndListResult = '🏆 ' + copy.slice(0, cnt).join(', ');
        renderView();
      });
    }

    const coinBtn = $('rnd-coin-btn');
    if (coinBtn) {
      coinBtn.addEventListener('click', () => {
        haptic('medium');
        state.rndDice = null;
        state.rndCoin = Math.random() < 0.5 ? '🦅 Gerb' : '🔢 Raqam';
        renderView();
      });
    }

    const diceBtn = $('rnd-dice-btn');
    if (diceBtn) {
      diceBtn.addEventListener('click', () => {
        haptic('medium');
        state.rndCoin = null;
        state.rndDice = `🎲 Kubik: ${1 + Math.floor(Math.random() * 6)}`;
        renderView();
      });
    }

    root.querySelectorAll('[data-adm-wd]').forEach((btn) => {
      btn.addEventListener('click', async () => {
        haptic('medium');
        btn.disabled = true;
        try {
          await api(`/api/admin/withdraw/${btn.getAttribute('data-adm-wd')}`, {
            method: 'POST',
            body: { action: btn.getAttribute('data-act') },
          });
          haptic('success');
          showToast('✅ So\'rov yangilandi');
          await reload();
        } catch (e) {
          haptic('error');
          showToast(e.message);
          btn.disabled = false;
        }
      });
    });

    const saveSetBtn = $('save-set-btn');
    if (saveSetBtn) {
      saveSetBtn.addEventListener('click', async () => {
        haptic('medium');
        try {
          await api('/api/admin/settings', {
            method: 'POST',
            body: {
              ref_reward: Number($('set-ref').value),
              min_withdraw: Number($('set-min').value),
              battle_hours: Number($('set-hrs').value),
            },
          });
          haptic('success');
          showToast('✅ Sozlamalar saqlandi');
          await reload();
        } catch (e) {
          haptic('error');
          showToast(e.message);
        }
      });
    }

    const togBForm = $('toggle-bform-btn');
    if (togBForm) {
      togBForm.addEventListener('click', () => {
        haptic('light');
        state.showBattleForm = !state.showBattleForm;
        renderView();
      });
    }

    const ovozGuide = $('ovoz-guide-btn');
    if (ovozGuide) {
      ovozGuide.addEventListener('click', () => {
        haptic('light');
        showToast('Kanalda #ovozbatl Sarlavha deb yozing (bot admin bo\'lishi shart)');
      });
    }

    const bfSubmit = $('bf-submit-btn');
    if (bfSubmit) {
      bfSubmit.addEventListener('click', async () => {
        haptic('medium');
        bfSubmit.disabled = true;
        try {
          await api('/api/battles', {
            method: 'POST',
            body: {
              channel: $('bf-ch').value,
              title: $('bf-title').value,
              body: $('bf-body').value,
              names: $('bf-names').value,
              max_part: Number($('bf-max').value),
              hours: Number($('bf-hrs').value),
            },
          });
          haptic('success');
          state.showBattleForm = false;
          showToast('✅ Batl kanalga joylandi!');
          await reload();
        } catch (e) {
          haptic('error');
          showToast(e.message);
          bfSubmit.disabled = false;
        }
      });
    }

    root.querySelectorAll('[data-bfinish]').forEach((btn) => {
      btn.addEventListener('click', async () => {
        haptic('medium');
        btn.disabled = true;
        try {
          await api(`/api/battles/${btn.getAttribute('data-bfinish')}/finish`, { method: 'POST' });
          haptic('success');
          showToast('🏁 Batl yakunlandi!');
          await reload();
        } catch (e) {
          haptic('error');
          showToast(e.message);
          btn.disabled = false;
        }
      });
    });

    const togCForm = $('toggle-cform-btn');
    if (togCForm) {
      togCForm.addEventListener('click', () => {
        haptic('light');
        state.showContestForm = !state.showContestForm;
        renderView();
      });
    }

    const cfSubmit = $('cf-submit-btn');
    if (cfSubmit) {
      cfSubmit.addEventListener('click', async () => {
        haptic('medium');
        cfSubmit.disabled = true;
        try {
          await api('/api/contests', {
            method: 'POST',
            body: {
              channel: $('cf-ch').value,
              title: $('cf-title').value,
              prize: $('cf-prize').value,
              extra: $('cf-extra').value,
              max_part: Number($('cf-max').value),
              winners: Number($('cf-win').value),
            },
          });
          haptic('success');
          state.showContestForm = false;
          showToast('✅ Konkurs kanalga joylandi!');
          await reload();
        } catch (e) {
          haptic('error');
          showToast(e.message);
          cfSubmit.disabled = false;
        }
      });
    }

    root.querySelectorAll('[data-cfinish]').forEach((btn) => {
      btn.addEventListener('click', async () => {
        haptic('medium');
        btn.disabled = true;
        try {
          await api(`/api/contests/${btn.getAttribute('data-cfinish')}/finish`, { method: 'POST' });
          haptic('success');
          showToast('🏁 Konkurs yakunlandi!');
          await reload();
        } catch (e) {
          haptic('error');
          showToast(e.message);
          btn.disabled = false;
        }
      });
    });

    const bcBtn = $('adm-bc-btn');
    if (bcBtn) {
      bcBtn.addEventListener('click', async () => {
        haptic('medium');
        bcBtn.disabled = true;
        try {
          const r = await api('/api/admin/broadcast', {
            method: 'POST',
            body: { text: $('adm-bc-text').value },
          });
          haptic('success');
          $('adm-bc-text').value = '';
          showToast(`📢 Yuborish boshlandi (${r.total} ta foydalanuvchi)`);
        } catch (e) {
          haptic('error');
          showToast(e.message);
        } finally {
          bcBtn.disabled = false;
        }
      });
    }

    const chAdd = $('adm-ch-add');
    if (chAdd) {
      chAdd.addEventListener('click', async () => {
        haptic('medium');
        try {
          await api('/api/admin/channels', { method: 'POST', body: { channel: $('adm-ch-in').value } });
          haptic('success');
          showToast('✅ Majburiy kanal qo\'shildi');
          await reload();
        } catch (e) {
          haptic('error');
          showToast(e.message);
        }
      });
    }

    root.querySelectorAll('[data-adm-chdel]').forEach((btn) => {
      btn.addEventListener('click', async () => {
        haptic('medium');
        try {
          await api(`/api/admin/channels/${btn.getAttribute('data-adm-chdel')}/delete`, { method: 'POST' });
          showToast('🗑 Kanal o\'chirildi');
          await reload();
        } catch (e) {
          showToast(e.message);
        }
      });
    });

    const admAdd = $('adm-adm-add');
    if (admAdd) {
      admAdd.addEventListener('click', async () => {
        haptic('medium');
        try {
          await api('/api/admin/admins', { method: 'POST', body: { user_id: $('adm-adm-in').value } });
          haptic('success');
          showToast('✅ Admin qo\'shildi');
          await reload();
        } catch (e) {
          haptic('error');
          showToast(e.message);
        }
      });
    }

    root.querySelectorAll('[data-adm-addel]').forEach((btn) => {
      btn.addEventListener('click', async () => {
        haptic('medium');
        try {
          await api(`/api/admin/admins/${btn.getAttribute('data-adm-addel')}/delete`, { method: 'POST' });
          showToast('🗑 Admin o\'chirildi');
          await reload();
        } catch (e) {
          showToast(e.message);
        }
      });
    });

    const paySave = $('adm-pay-btn');
    if (paySave) {
      paySave.addEventListener('click', async () => {
        haptic('medium');
        try {
          await api('/api/admin/pay-channel', { method: 'POST', body: { channel: $('adm-pay-in').value } });
          haptic('success');
          showToast('✅ To\'lov kanali yangilandi');
          await reload();
        } catch (e) {
          haptic('error');
          showToast(e.message);
        }
      });
    }

    const boostBtn = $('adm-boost-btn');
    if (boostBtn) {
      boostBtn.addEventListener('click', async () => {
        haptic('medium');
        try {
          await api('/api/admin/boost', {
            method: 'POST',
            body: {
              user_id: Number($('adm-boost-uid').value),
              stars: Number($('adm-boost-val').value || 0),
              days: Number($('adm-boost-days').value || 0),
            },
          });
          haptic('success');
          showToast('⚡ Boost yangilandi');
        } catch (e) {
          haptic('error');
          showToast(e.message);
        }
      });
    }

    const banBtn = $('adm-ban-btn');
    if (banBtn) {
      banBtn.addEventListener('click', async () => {
        haptic('medium');
        try {
          const r = await api('/api/admin/ban', { method: 'POST', body: { user_id: $('adm-ban-uid').value } });
          haptic('success');
          showToast(r.banned ? '🚫 Foydalanuvchi bloklandi' : '✅ Blokdan chiqarildi');
        } catch (e) {
          haptic('error');
          showToast(e.message);
        }
      });
    }
  }

  function renderView() {
    const root = $('view-root');
    if (state.tab === 'cabinet') root.innerHTML = renderCabinet();
    else if (state.tab === 'battles') root.innerHTML = renderBattles();
    else if (state.tab === 'contests') root.innerHTML = renderContests();
    else if (state.tab === 'explore') root.innerHTML = renderExplore();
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
      state.tab = btn.getAttribute('data-tab');
      document.querySelectorAll('.nav-item').forEach((n) => n.classList.remove('active'));
      btn.classList.add('active');
      renderView();
    });
  });

  $('refresh-btn').addEventListener('click', () => {
    haptic('light');
    reload();
  });

  reload();
})();
