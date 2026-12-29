/* 孩子端灵宠页 + 神秘商人 + 宝石到账动画 */
const PET_ASSET = '/static/assets';
const CERT_META = [
  { key: 'primary', name: '小学毕业证书', tail: 3 },
  { key: 'middle', name: '初中毕业证书', tail: 5 },
  { key: 'high', name: '高中毕业证书', tail: 7 },
  { key: 'university', name: '大学毕业证书', tail: 9 },
];

let _petData = null;
let _shopData = null;
let _petPane = 'pet';

function _petImg(src, alt, cls) {
  return `<img class="${cls || ''}" src="${src}" alt="${escapeAttr(alt)}" ` +
    `onerror="this.removeAttribute('src');this.alt='';this.classList.add('is-missing')">`;
}

function _gemDate(iso) {
  try { return new Date(iso).toLocaleDateString('zh-CN'); } catch (e) { return ''; }
}

async function loadPetPage() {
  const root = document.getElementById('view-pet');
  if (!root) return;
  root.innerHTML = '<p class="muted">正在召唤灵宠…</p>';
  try {
    // 活动跟灵宠数据并行拉 —— 横幅拿不到也要能看灵宠, 不能因此挡住整页。
    const [pet, shop, act] = await Promise.all([
      api('GET', '/kid/pet'),
      api('GET', '/kid/shop'),
      api('GET', '/kid/activities').catch(() => null),
    ]);
    _petData = pet;
    _shopData = shop;
    _actKid = act;
    renderPetPage(root);
    _maybePlayGemAnimation(pet.gem_balance);
  } catch (e) {
    root.innerHTML = `<p class="muted">灵宠走丢了：${escapeAttr(e.message)}</p>`;
  }
}

function renderPetPage(root) {
  const p = _petData;
  if (!p) return;
  // 横幅画在灵宠页顶栏 —— 切到别的页签也一直看得见。
  const banner = (typeof _actBannerHtml === 'function') ? _actBannerHtml() : '';
  root.innerHTML = `
    <div class="pet-page">
      ${banner}
      <header class="pet-head">
        <div>
          <h2>我的灵宠</h2>
          ${p.completed_count ? `<p class="pet-sub">已育成 ${p.completed_count} 只九尾灵狐</p>` : ''}
        </div>
        <div class="pet-wallet">
          <span class="gem-pill">${_petImg(PET_ASSET + '/gems/gem.webp', '宝石', 'gem-ico')} ${p.gem_balance}</span>
          <span class="pet-item">${_petImg(PET_ASSET + '/items/energy_stone.webp', '能量石', 'gem-ico')} 能量石 ${p.energy_stones}</span>
        </div>
      </header>
      <div class="pet-switch">
        <button type="button" data-pet-pane="pet" class="${_petPane === 'pet' ? 'is-active' : ''}">我的灵宠</button>
        <button type="button" data-pet-pane="shop" class="${_petPane === 'shop' ? 'is-active' : ''}">神秘商人</button>
        <button type="button" data-pet-pane="certs" class="${_petPane === 'certs' ? 'is-active' : ''}">证书墙</button>
        <button type="button" data-pet-pane="activity" class="${_petPane === 'activity' ? 'is-active' : ''}">宝石活动</button>
      </div>
      <div class="pet-body"></div>
    </div>`;
  root.querySelectorAll('[data-pet-pane]').forEach(btn => {
    btn.addEventListener('click', () => { _switchPetPane(btn.dataset.petPane, root); });
  });
  // 横幅点了直接切到「宝石活动」页签
  const goAct = root.querySelector('.act-banner[data-go-activity]');
  if (goAct) goAct.addEventListener('click', () => { _switchPetPane('activity', root); });
  _renderPetBody(root.querySelector('.pet-body'));
}

// 切页签。切到「宝石活动」时先同步一次活动 —— 家长可能刚发布了新活动,
// 而灵宠页一直开着, 缓存里的还是旧的, 横幅跟转盘都会是旧内容。
async function _switchPetPane(pane, root) {
  _petPane = pane;
  if (pane === 'activity' && typeof loadActivityKid === 'function') {
    try { await loadActivityKid(); } catch (e) { /* 同步不到就按缓存显示 */ }
  }
  renderPetPage(root);
}

function _renderPetBody(box) {
  if (!box) return;
  if (_petPane === 'shop') {
    box.innerHTML = _shopHtml();
    _bindShop(box);
    return;
  }
  if (_petPane === 'certs') {
    box.innerHTML = _certWallHtml();
    _bindCerts(box);
    return;
  }
  if (_petPane === 'activity') {
    if (typeof renderActivityKid === 'function') renderActivityKid(box);
    else box.innerHTML = '<p class="muted">活动模块未加载。</p>';
    return;
  }
  box.innerHTML = _petHtml();
  _bindPet(box);
}

function _petHtml() {
  const p = _petData;
  if (p.status === 'unclaimed') {
    return `
      <div class="pet-stage">
        <div class="pet-art pet-art--empty">?</div>
        <h3>灵宠未至</h3>
        <p class="muted">先求得一枚神秘蛋，静候灵狐降临</p>
        <button class="primary" data-go="shop">前往神秘商人</button>
      </div>`;
  }
  if (p.status === 'egg') {
    const btn = p.has_thunder
      ? '<button class="primary" data-hatch="open">开启孕育</button>'
      : '<button class="primary" data-go="shop">求取创世雷</button>';
    return `
      <div class="pet-stage">
        <div class="pet-egg">
          ${_petImg(PET_ASSET + '/pets/fox/egg_stage_0.webp', '神秘蛋', 'pet-art pet-art--egg')}
          <span class="pet-egg__motes" aria-hidden="true"><i></i><i></i><i></i><i></i><i></i><i></i></span>
        </div>
        <h3>神秘蛋 · 蕴灵</h3>
        <p class="muted">${p.has_thunder ? '创世雷已入掌中，可随时引雷破壳' : '尚缺一道创世雷，方可引动破壳之机'}</p>
        ${btn}
      </div>`;
  }

  const step = p.fed_total % 10;
  const pct = p.maxed ? 100 : Math.round(step / 10 * 100);
  const remain = p.maxed ? 0 : 10 - step;
  const next = p.maxed ? 9 : p.tails + 1;
  const feed = p.maxed
    ? '<button class="primary" data-restart="1">再育一只灵狐</button>'
    : `<button class="primary" data-feed="1" ${p.energy_stones < 1 ? 'disabled' : ''}>以能量石滋养 · 消耗 1 颗</button>`;
  const goStones = (!p.maxed && p.energy_stones < 1)
    ? '<button data-go="shop">前往神秘商人</button>' : '';
  return `
    <div class="pet-stage">
      ${_petImg(PET_ASSET + `/pets/fox/fox_tail_${String(p.tails).padStart(2, '0')}.webp`,
                `${p.tails} 尾灵狐`, 'pet-art pet-art--fox')}
      <h3>${p.maxed ? '九尾圆满' : `${p.tails} 尾灵狐`}</h3>
      <div class="pet-progress"><div style="width:${pct}%"></div></div>
      <p class="pet-remain-line">${p.maxed ? '灵狐已臻九尾，圆满化形' : `还差 <b class="pet-remain">${remain} 颗</b>能量石，可新生第 ${next} 条尾巴`}</p>
      <div class="pet-actions">${feed}${goStones}</div>
    </div>`;
}

function _certWallHtml() {
  const owned = new Map((_petData.certificates || []).map(c => [c.key, c]));
  return `
    <div class="cert-wall">
      <div class="cert-grid">
        ${CERT_META.map(meta => {
          const got = owned.get(meta.key);
          return `<button type="button" class="cert-card ${got ? 'is-earned' : 'is-locked'}"
                    data-cert="${meta.key}">
            <span class="cert-ribbon"></span>
            <strong>${got ? (got.name || meta.name) : '？？？'}</strong>
            <span>${got ? _gemDate(got.earned_at) : `${meta.tail} 尾可启`}</span>
          </button>`;
        }).join('')}
      </div>
    </div>`;
}

function _shopHtml() {
  const s = _shopData;
  const balance = s ? s.gem_balance : 0;
  return `
    <div class="shop-head">
      ${_petImg(PET_ASSET + '/shop/merchant.webp', '神秘商人', 'shop-merchant')}
      <div class="shop-head__copy">
        <h3>神秘商人</h3>
        <p class="muted">“以宝石易灵物，助小灵狐早登九尾。”</p>
      </div>
      <span class="gem-pill">${_petImg(PET_ASSET + '/gems/gem.webp', '宝石', 'gem-ico')} ${balance}</span>
    </div>
    ${balance < 0 ? '<p class="gem-debt">宝石透支了，先去赚宝石再来易物。</p>' : ''}
    <div class="shop-grid">
      ${(s ? s.items : []).map(item => _shopCard(item, balance)).join('')}
    </div>`;
}

function _shopCard(item, balance) {
  const locked = !!item.locked;
  const limit = locked || (item.max_owned != null && item.owned >= item.max_owned);
  const afford = balance >= item.price_gems;
  let action = '';
  if (item.key === 'energy_stone') {
    action = `<div class="shop-card__buy">${[1, 5, 10].map(qty => {
      const cost = item.price_gems * qty;
      const ok = balance >= cost;
      return `<button class="${ok ? 'primary' : ''}" data-buy="${item.key}" data-qty="${qty}"
        title="${cost} 颗宝石" ${ok ? '' : 'disabled'}>${qty}个</button>`;
    }).join('')}</div>`;
  } else {
    let text = `换取 · ${item.price_gems} 宝石`;
    if (locked) text = '已破壳';
    else if (limit) text = '已得';
    else if (!afford) text = `尚缺 ${item.price_gems - balance} 颗`;
    action = `<button class="${limit || !afford ? '' : 'primary'}" data-buy="${item.key}"
      ${limit || !afford ? 'disabled' : ''}>${text}</button>`;
  }
  return `
    <div class="shop-card">
      ${_petImg(`${PET_ASSET}/items/${item.key}.webp`, item.name, 'shop-ico')}
      <div class="shop-card__main">
        <strong>${escapeAttr(item.name)}</strong>
        <p>${escapeAttr(item.desc)}</p>
        <span class="muted">持有 ${item.owned}${item.max_owned ? ` / ${item.max_owned}` : ''}${item.key === 'energy_stone' ? ` · 每颗 ${item.price_gems} 宝石` : ''}</span>
      </div>
      ${action}
    </div>`;
}

function _bindPet(box) {
  const go = box.querySelector('[data-go="shop"]');
  if (go) go.addEventListener('click', () => { _petPane = 'shop'; renderPetPage(document.getElementById('view-pet')); });
  const hatch = box.querySelector('[data-hatch="open"]');
  if (hatch) hatch.addEventListener('click', _openHatch);
  const feed = box.querySelector('[data-feed]');
  if (feed) feed.addEventListener('click', () => _feedPet(feed));
  const restart = box.querySelector('[data-restart]');
  if (restart) restart.addEventListener('click', () => _restartPet(restart));
}

function _bindCerts(box) {
  box.querySelectorAll('[data-cert]').forEach(card => {
    card.addEventListener('click', () => {
      const owned = (_petData.certificates || []).find(c => c.key === card.dataset.cert);
      if (owned) _showCertificate(owned);
      else toast('继续养，证书会在这里等你');
    });
  });
}

function _bindShop(box) {
  box.querySelectorAll('[data-buy]').forEach(btn => {
    btn.addEventListener('click', () => _buyItem(btn.dataset.buy, btn));
  });
}

async function _feedPet(btn) {
  btn.disabled = true;
  const prevTails = _petData ? _petData.tails : 0;
  let p;
  try {
    p = await api('POST', '/kid/pet/feed');
  } catch (e) {
    toast(e.message);
    btn.disabled = false;
    return;
  }
  _petData = p;
  // 先刷新背后的页面, 再弹进食动画: 关掉弹窗时看到的就是新的尾巴进度。
  try {
    await _reloadPetData();
  } catch (e) {
    // 喂养已经成功, 只是刷新失败: 用已有数据重画, 别把成功说成失败。
    renderPetPage(document.getElementById('view-pet'));
  }
  await _playFeedClip(p, prevTails);
  if (p.earned_certificate) _showCertificate(p.earned_certificate);
}

async function _reloadPetData() {
  const [pet, shop] = await Promise.all([api('GET', '/kid/pet'), api('GET', '/kid/shop')]);
  _petData = pet;
  _shopData = shop;
  renderPetPage(document.getElementById('view-pet'));
}

async function _buyItem(key, btn) {
  const item = (_shopData.items || []).find(i => i.key === key);
  if (!item) return;
  const qty = Number(btn.dataset.qty || 1);
  const cost = item.price_gems * qty;
  if (key !== 'energy_stone') {
    const ok = await confirmDialog({
      title: '易物确认',
      leadHtml: `以 <b class="confirm-strong">${cost}</b> 颗宝石，换取 <b class="confirm-strong">${escapeAttr(item.name)}</b>？`,
      artHtml: _petImg(`${PET_ASSET}/items/${key}.webp`, item.name, 'confirm-art__img'),
      note: `易物后尚余 ${_shopData.gem_balance - cost} 颗宝石。`,
      okText: '换取',
    });
    if (!ok) return;
  }
  btn.disabled = true;
  try {
    const r = await api('POST', '/kid/shop/buy', { item_key: key, quantity: qty });
    _petData = r.pet;
    _shopData = { gem_balance: r.gem_balance, items: r.items };
    if (key === 'divine_egg' || key === 'genesis_thunder') _petPane = 'pet';
    renderPetPage(document.getElementById('view-pet'));
    toast(qty > 1 ? `已得 ${item.name} ×${qty}` : `已得 ${item.name}`);
  } catch (e) {
    toast(e.message);
    btn.disabled = false;
  }
}

async function _restartPet(btn) {
  const ok = await confirmDialog({
    title: '送它回星海',
    lead: '此灵狐将归返星海，下一只灵狐自神秘蛋重新孕育。',
    note: '能量石与证书皆会留存，只需为新灵狐重求神秘蛋与创世雷。',
    okText: '重新孕育',
    danger: true,
  });
  if (!ok) return;
  if (btn) btn.disabled = true;
  try {
    await api('POST', '/kid/pet/restart');
    _petPane = 'pet';
    await _reloadPetData();
    toast('新的神秘蛋已静候');
  } catch (e) {
    toast(e.message);
    if (btn) btn.disabled = false;
  }
}

function _openHatch() {
  const overlay = el(`
    <div class="pet-overlay">
      <div class="hatch-card">
        <button type="button" class="pet-overlay__close" aria-label="关闭">×</button>
        <div class="hatch-stage">
          ${_petImg(PET_ASSET + '/pets/fox/egg_ready.webp', '发光的神秘蛋', 'hatch-egg')}
          <h3>灵蛋孕光待生</h3>
          <p class="muted">以创世雷滋养，助其破壳诞灵</p>
          <button class="primary" data-hatch-go="1">引雷孕育</button>
        </div>
      </div>
    </div>`);
  document.body.appendChild(overlay);
  overlay.querySelector('.pet-overlay__close').addEventListener('click', () => overlay.remove());
  overlay.querySelector('[data-hatch-go]').addEventListener('click', async (ev) => {
    const btn = ev.currentTarget;
    btn.disabled = true;
    btn.textContent = '创世雷已落下…';
    try {
      await api('POST', '/kid/pet/hatch');
      // 先把背后的页面刷新成狐狸, 这样用户点右上角 × 关闭也不会停在蛋。
      await _reloadPetData();
      overlay.querySelector('.hatch-stage').innerHTML = `
        ${_petImg(PET_ASSET + '/pets/fox/fox_tail_01.webp', '一尾狐狸', 'hatch-fox')}
        <h3>灵狐破壳降世</h3>
        <p class="muted">承创世雷力孕育，单尾灵狐初临</p>
        <button class="primary" data-hatch-done="1">抱入怀中</button>`;
      overlay.querySelector('[data-hatch-done]').addEventListener('click', async () => {
        overlay.remove();
        await _reloadPetData();
      });
    } catch (e) {
      toast(e.message);
      btn.disabled = false;
      btn.textContent = '引雷孕育';
    }
  });
}

function _showCertificate(cert) {
  const meta = CERT_META.find(m => m.key === cert.key);
  const fullName = cert.name || (meta && meta.name) || '';
  const stage = String(fullName).replace(/毕业证书$/, '').trim() || '九尾';
  const overlay = el(`
    <div class="pet-overlay cert-overlay">
      <div class="cert-modal">
        <div class="cert-sheet">
          <div class="cert-body">
            <div class="cert-copy">
              <p class="cert-eyebrow">兹 证 明</p>
              <p class="cert-stage">${escapeAttr(stage)}</p>
              <p class="cert-line">已完成本阶段的九尾修行</p>
              <p class="cert-blessing">恭喜你陪它走到这里</p>
            </div>
            <div class="cert-meta">
              <span class="cert-date">${_gemDate(cert.earned_at)}</span>
              <span class="cert-seal" aria-hidden="true">九尾狐<br>学院</span>
            </div>
          </div>
        </div>
        <button class="primary cert-cta" data-cert-done="1">珍藏这份纪念</button>
      </div>
    </div>`);
  document.body.appendChild(overlay);
  overlay.querySelector('[data-cert-done]').addEventListener('click', () => overlay.remove());
}

// 视频弹窗: 宝石到账和灵狐进食共用同一套「首帧 → 播放 → 自动关闭」的骨架。
// - 不传 autoPlay: 弹层停在首帧, 等孩子点 CTA 再播 (宝石到账, 免得动画提前演完)。
// - autoPlay: 打开即播 (喂养按钮本身就是用户手势, 不再多要一次确认)。
// 视频缺失 / 加载失败 / 弱网卡住时退回 fallbackHtml, 1.2 秒后自动关闭, 不阻塞流程。
function _playClipModal(opts) {
  const overlay = el(`
    <div class="clip-overlay">
      <div class="clip-card">
        <video class="clip-video" src="${opts.src}" muted playsinline preload="auto"></video>
        ${opts.introHtml ? `<div class="clip-intro">${opts.introHtml}</div>` : ''}
        <div class="clip-fallback" aria-hidden="true">${opts.fallbackHtml || ''}</div>
        ${opts.captionHtml ? `<div class="clip-caption">${opts.captionHtml}</div>` : ''}
        ${opts.ctaText ? `<div class="clip-actions"><button class="primary" data-clip-done="1">${opts.ctaText}</button></div>` : ''}
      </div>
    </div>`);
  document.body.appendChild(overlay);
  const video = overlay.querySelector('video');
  const intro = overlay.querySelector('.clip-intro');
  const caption = overlay.querySelector('.clip-caption');
  const fallback = overlay.querySelector('.clip-fallback');
  const actions = overlay.querySelector('.clip-actions');
  const btn = overlay.querySelector('[data-clip-done]');
  let done = false;
  let broken = false;
  let timer = null;

  return new Promise(resolve => {
    const close = () => {
      if (done) return;
      done = true;
      if (timer) clearTimeout(timer);
      overlay.remove();
      resolve();
    };
    const showFallback = () => {
      if (done) return;
      if (intro) intro.style.display = 'none';
      if (caption) caption.style.display = 'none';
      if (actions) actions.style.display = 'none';
      video.style.display = 'none';
      fallback.classList.add('is-on');
      timer = setTimeout(close, 1200);
    };
    const play = () => {
      if (done) return;
      if (intro) intro.style.display = 'none';
      if (actions) actions.style.display = 'none';
      if (broken) { showFallback(); return; }
      // 首帧迟迟不来 (弱网) 也要有兜底, 不让孩子卡在黑屏上。
      timer = setTimeout(showFallback, 6000);
      const playPromise = video.play();
      if (playPromise && typeof playPromise.catch === 'function') {
        playPromise.catch(showFallback);
      }
    };

    // 有些浏览器 preload 完会停在黑屏, 显式定位到第 0 帧。
    video.addEventListener('loadeddata', () => {
      try { video.currentTime = 0; } catch (e) { /* 忽略 */ }
    });
    video.addEventListener('error', () => {
      if (done) return;
      broken = true;
      video.style.display = 'none';
      if (opts.autoPlay) { showFallback(); return; }
      // 首帧加载失败时用静态图顶上, 仍然等孩子点 CTA。
      overlay.querySelectorAll('.clip-intro img').forEach(img => { img.hidden = false; });
    });
    video.addEventListener('ended', close);

    if (btn) btn.addEventListener('click', () => { btn.disabled = true; play(); });
    if (opts.autoPlay) play();
  });
}

// 宝石余额基线: 上一次"孩子已经看过"提示时的余额。
// 差值 = 孩子这次进页面新拿到的宝石 (用来决定要不要播到账动画)。
const PET_GEM_SEEN_KEY = 'st.gem_seen';

function _maybePlayGemAnimation(balance) {
  const key = PET_GEM_SEEN_KEY;
  let seen = 0;
  try { seen = Number(localStorage.getItem(key) || 0); } catch (e) { /* 隐私模式 */ }
  try { localStorage.setItem(key, String(balance)); } catch (e) { /* 忽略 */ }
  const delta = Number(balance) - seen;
  if (!Number.isFinite(delta) || delta <= 0) return;
  _playGemAnimation(delta);
}

// 转盘中奖后要把余额基线同步过来 —— 否则下次打开灵宠页时
// _maybePlayGemAnimation 会把这份奖励再庆祝一遍。
function _petMarkGemSeen(balance) {
  const n = Number(balance);
  if (!Number.isFinite(n)) return;
  try { localStorage.setItem(PET_GEM_SEEN_KEY, String(n)); } catch (e) { /* 隐私模式 */ }
}

function _playGemAnimation(delta, opts) {
  // 先停在动画首帧 (宝箱里的宝石), 等孩子点下「收下」再从头播放,
  // 否则动画在他看过来之前就演完了。
  // autoPlay: 转盘确认领取那条路上, 孩子已经点过一次「确认领取」了,
  // 不想再点一次「收下」—— 直接播, 播完自己关。
  return _playClipModal({
    src: `${PET_ASSET}/gems/gem_earned.mp4`,
    introHtml: `
      <img class="clip-intro__img" src="${PET_ASSET}/gems/gem.webp" alt="宝石" hidden>
      <div class="gem-plus">+${delta} 宝石</div>`,
    fallbackHtml: '💎',
    ctaText: '收下',
    autoPlay: !!(opts && opts.autoPlay),
  });
}

// 个别进化阶段有专属动画, 键为「进化前尾数-进化后尾数」; 其余仍播通用进食动画。
const EVOLVE_CLIPS = {
  '2-3': '国风仙侠灵狐_2尾_3尾.mp4',
};

// 喂养成功的进食动画: 每次喂养都播; 长出新尾巴时, 文案直接换成进阶庆祝,
// 不再额外叠一个空占位弹层。
function _playFeedClip(p, prevTails) {
  const grew = p.tails > prevTails;
  const evolveClip = grew ? EVOLVE_CLIPS[`${prevTails}-${p.tails}`] : '';
  const caption = grew
    ? `<p class="clip-eyebrow">${p.maxed ? '终极化形' : '灵狐进阶'}</p>
       <h3>${p.maxed ? '九尾圆满' : `新生第 ${p.tails} 尾`}</h3>
       <p class="muted">${p.maxed ? '灵狐已臻九尾，圆满化形' : '灵狐又添一分灵韵'}</p>`
    : `<p class="clip-eyebrow">灵狐进食</p>
       <h3>能量石已化作灵韵</h3>
       <p class="muted">再以能量石滋养，灵狐会慢慢长出新的尾巴</p>`;
  return _playClipModal({
    src: `${PET_ASSET}/pets/fox/${evolveClip || 'feed_gem.mp4'}`,
    captionHtml: caption,
    fallbackHtml: evolveClip
      ? `<img src="${PET_ASSET}/pets/fox/fox_tail_${String(p.tails).padStart(2, '0')}.webp" alt="${p.tails} 尾灵狐">`
      : `<img src="${PET_ASSET}/items/energy_stone.webp" alt="能量石">`,
    autoPlay: true,
  });
}

async function awardGem(item, btn) {
  // 用项目自己的确认弹窗, 而不是原生 confirm: 原生弹窗样式和页面完全脱节,
  // 按钮顺序还随平台变。这里也把焦点默认放在「取消」上, 防误触。
  const ok = await confirmDialog({
    title: '奖励宝石',
    iconHtml: '<img class="confirm-gem" src="/static/assets/gems/gem.webp" alt="">',
    lead: '确认给这条作业奖励 1 颗宝石？',
    target: item.task_name,
    subject: item.subject || '',
    note: '每条作业只能奖励一次，可在「宝石」页「最近记录」中撤销。',
    okText: '确认奖励',
  });
  if (!ok) return;
  btn.disabled = true;
  try {
    const r = await api('POST', '/kid/gems/a-plus', { assignment_id: item.id });
    item.a_plus = true;
    btn.classList.add('is-granted');
    btn.setAttribute('aria-label', '已奖励宝石, 每条作业只能奖励一次');
    btn.title = '每条作业只能奖励一次';
    btn.innerHTML =
      '<img class="gem-ico" src="/static/assets/gems/gem.webp" alt="" aria-hidden="true">' +
      '<span>已奖励</span>';
    toast(r.granted === false ? '这颗宝石已经发过了' : '已奖励 1 颗宝石');
  } catch (e) {
    toast(e.message);
    btn.disabled = false;
  }
}

/* ====== 家长端「宝石」页 ====== */
// 宝石子页签与地址对应: #/gems/grant | #/gems/activity | #/gems/audit
const GEM_TAB_SUB = { manage: 'grant', activity: 'activity', audit: 'audit' };
const GEM_SUB_TAB = { grant: 'manage', activity: 'activity', audit: 'audit' };

function _gemTabFromHash() {
  const raw = String(location.hash || '').replace(/^#\/?/, '').trim();
  const parts = raw.split('/');
  if (parts[0] !== 'gems') return '';
  return GEM_SUB_TAB[parts[1] || ''] || '';
}

// 切页签时同步地址栏, 复制链接给别人可直接打开对应页签
function _syncGemHash(tab) {
  const sub = GEM_TAB_SUB[tab] || 'grant';
  if (location.hash === `#/gems/${sub}`) return;
  if (typeof setGemsHash === 'function') {
    setGemsHash(sub);
    return;
  }
  try { history.pushState({ tab: 'gems', sub }, '', `#/gems/${sub}`); } catch (e) { /* 忽略 */ }
}
let _gemToken = null;
let _gemData = null;
let _gemTab = 'manage';   // manage = 宝石发放, activity = 活动管理, audit = 操作审计
let _gemRecentExpanded = false;   // 最近发放是否展开全部
let _gemAuditPresenting = false;  // 家长端内「出示给孩子看」只读全屏
const GEM_AUDIT_SUBJECTS = [['语文', '语文'], ['数学', '数学'], ['英语', '英语']];
const GEM_AUDIT_A_PLUS = 'earn_a_plus';
const GEM_RECENT_LIMIT = 6;
// 发放记录审计的筛选条件与结果 (切页签回来保留上次筛选)
let _gemAudit = {
  from: '', to: '', category: '', subject: '',
  initialized: false,   // 首次打开默认带出最近 30 天
  items: [], totalCount: 0, totalGems: 0, loaded: false, error: '',
  // 后端按发放日期 (gem_date) 归集的汇总
  byDate: [], bySubject: [], byReason: [],
};

function _newGemToken() {
  if (window.crypto && typeof window.crypto.randomUUID === 'function') {
    return window.crypto.randomUUID();
  }
  return 'g-' + Date.now() + '-' + Math.random().toString(16).slice(2);
}

async function loadGemsPage() {
  const root = document.getElementById('view-gems');
  if (!root) return;
  root.innerHTML = '<p class="muted">正在数宝石…</p>';
  try {
    // 直接打开 / 从分享链接进入 #/gems/<sub> 时按地址落到对应页签
    const rawHash = String(location.hash || '').replace(/^#\/?/, '').trim();
    if (rawHash === 'gems' || rawHash.startsWith('gems/')) {
      _gemTab = _gemTabFromHash() || 'manage';
    }
    _gemData = await api('GET', '/kid/gems');
    // 活动列表要一直拉: 宝石页顶部的「当前活动卡 / 节日提醒卡」和页签红点都靠它。
    if (typeof loadActivityAdmin === 'function') {
      try { await loadActivityAdmin(); } catch (e) { /* 活动列表拿不到也要能看宝石页 */ }
    }
    if (_gemTab === 'audit') await _loadGemAudit();
    renderGemsPage(root);
  } catch (e) {
    root.innerHTML = `<p class="muted">宝石账本打不开：${escapeAttr(e.message)}</p>`;
  }
}

function _gemUpcomingFestival() {
  if (typeof _actUpcomingFestival !== 'function') return null;
  // 已有已发布活动时不催家长再发一个 (避免覆盖线上活动)
  if (typeof _actLive === 'function') {
    try { if (_actLive()) return null; } catch (e) { /* 活动列表异常不影响宝石页 */ }
  }
  try { return _actUpcomingFestival(); } catch (e) { return null; }
}

function _gemSceneHtml(reminder, live) {
  if (!reminder && !live) return '';
  const parts = [];
  if (reminder) {
    const when = reminder.daysUntil === 0
      ? `今天是${reminder.name}`
      : (reminder.daysUntil === 1 ? `明天就是${reminder.name}` : `${reminder.name}还有 ${reminder.daysUntil} 天`);
    parts.push(`
      <div class="gem-scene__card gem-scene__card--festival">
        <div class="gem-scene__body">
          <strong>${escapeAttr(when)}，提前发个转盘活动？</strong>
          <span class="muted">一键套用模板，标题、日期、奖品都帮你填好。</span>
        </div>
        <button type="button" class="gem-scene__btn" data-festival-template="${escapeAttr(reminder.key)}">套用模板</button>
      </div>`);
  }
  if (live) {
    const when = (typeof _actWhenText === 'function') ? _actWhenText(live) : '';
    const range = `${String(live.start_date).slice(0, 10)} ~ ${String(live.end_date).slice(0, 10)}`;
    parts.push(`
      <div class="gem-scene__card gem-scene__card--live">
        <div class="gem-scene__body">
          <strong>当前活动：${escapeAttr(live.title)}</strong>
          <span class="muted">${escapeAttr(when || range)} · 已抽 ${Number(live.spin_count) || 0} 次 · 中奖 ${Number(live.won_gems) || 0} 宝石</span>
        </div>
        <button type="button" class="gem-scene__btn" data-gem-go-activity="1">查看活动</button>
      </div>`);
  }
  return `<div class="gem-scene">${parts.join('')}</div>`;
}

function renderGemsPage(root) {
  const data = _gemData;
  const categories = (Array.isArray(data.categories) && data.categories.length)
    ? data.categories
    : [{ value: 'other', label: '其他' }];
  // 事由下拉复用全站自绘下拉 (.dd.sel): 与弹窗里的科目/来源等下拉同一套
  // 浮层、键盘导航与移动端尺寸, 不再用原生 <select> (展开面板改不动样式)。
  const categoryOptions = categories.map(c => [c.value, c.label]);
  const defaultCategory = categories[0].value;
  const reminder = _gemUpcomingFestival();
  const live = (typeof _actLive === 'function') ? _actLive() : null;
  root.innerHTML = `
    <div class="gem-page">
      <header class="gem-head">
        <div>
          <h2>学习宝石</h2>
          <p class="muted">A+ 发 1 颗；奖励事由可在设置页配置，一次可发多颗。</p>
        </div>
        <div class="gem-balance" aria-label="孩子当前拥有 ${data.balance} 颗宝石">
          ${_petImg(PET_ASSET + '/gems/gem.webp', '宝石', 'gem-ico')}
          <span class="gem-balance__owned">当前拥有</span>
          <strong>${data.balance}</strong>
          <span class="gem-balance__unit">颗</span>
          <span class="gem-balance__sep" aria-hidden="true"></span>
          <span>今日 +${data.today_earned}</span>
          <span>本周 +${Number(data.week_earned) || 0}</span>
        </div>
      </header>
      ${_gemSceneHtml(reminder, live)}
      <div class="gem-tabs" role="tablist">
        <button type="button" role="tab" class="gem-tab${_gemTab === 'manage' ? ' is-active' : ''}"
                data-gem-tab="manage" aria-selected="${_gemTab === 'manage'}">宝石发放</button>
        <button type="button" role="tab" class="gem-tab${_gemTab === 'activity' ? ' is-active' : ''}"
                data-gem-tab="activity" aria-selected="${_gemTab === 'activity'}">活动管理${reminder ? '<span class="gem-tab__dot" aria-label="有节日活动提醒"></span>' : ''}</button>
        <button type="button" role="tab" class="gem-tab${_gemTab === 'audit' ? ' is-active' : ''}"
                data-gem-tab="audit" aria-selected="${_gemTab === 'audit'}">操作审计</button>
      </div>
      <div class="gem-tab-body"></div>
      ${_gemAuditPresenting ? _gemAuditPresentHtml() : ''}
    </div>`;

  const body = root.querySelector('.gem-tab-body');
  if (_gemTab === 'activity') {
    if (typeof renderActivityAdmin === 'function') {
      const actOpen = (typeof _actIsFormOpen === 'function') ? _actIsFormOpen() : true;
      renderActivityAdmin(body, { collapsed: !actOpen });
    }
    else body.innerHTML = '<p class="muted">活动模块未加载。</p>';
  } else if (_gemTab === 'audit') {
    body.innerHTML = _gemAuditHtml(data);
    _bindGemAudit(body, root);
  } else {
    body.innerHTML = _gemsManageHtml(data, categoryOptions, defaultCategory);
    _bindGemsManage(body, root);
  }

  root.querySelectorAll('[data-festival-template]').forEach(btn => {
    btn.addEventListener('click', () => {
      _gemTab = 'activity';
      _syncGemHash('activity');
      if (typeof _actOpenTemplate === 'function') _actOpenTemplate(btn.dataset.festivalTemplate);
      renderGemsPage(root);
    });
  });
  root.querySelectorAll('[data-gem-go-activity]').forEach(btn => {
    btn.addEventListener('click', () => {
      _gemTab = 'activity';
      _syncGemHash('activity');
      renderGemsPage(root);
    });
  });
  if (_gemAuditPresenting) _bindGemAuditPresent(root);

  root.querySelectorAll('[data-gem-tab]').forEach(btn => {
    btn.addEventListener('click', async () => {
      if (_gemTab === btn.dataset.gemTab) return;
      _gemTab = btn.dataset.gemTab;
      _syncGemHash(_gemTab);
      _gemAuditPresenting = false;
      // 切到活动页签时刷新一次活动列表, 拿到最新的抽奖次数与状态
      if (_gemTab === 'activity' && typeof loadActivityAdmin === 'function') {
        try { await loadActivityAdmin(); } catch (e) { /* 拿不到活动列表也要能看页签 */ }
      }
      if (_gemTab === 'audit') await _loadGemAudit();
      renderGemsPage(root);
    });
  });
}

function _gemGrantLedger(data) {
  return ((data && data.ledger) || []).filter(r =>
    r && (r.reason === 'bonus_manual' || r.reason === 'earn_a_plus') && Number(r.gems) > 0);
}

function _gemsManageHtml(data, categoryOptions, defaultCategory) {
  const grants = _gemGrantLedger(data);
  const shown = _gemRecentExpanded ? grants : grants.slice(0, GEM_RECENT_LIMIT);
  const more = grants.length > GEM_RECENT_LIMIT
    ? `<button type="button" class="gem-recent-more" data-gem-recent-more="1">${_gemRecentExpanded ? '收起' : `展开全部（${grants.length}）`}</button>`
    : '';
  return `
    <form class="gem-form" id="gem-form" novalidate>
      <div class="gem-form__row">
        <label>数量
          <input name="gems" type="number" min="1" max="20" value="1" required>
        </label>
        <div class="gem-presets">
          <button type="button" data-preset="1">1</button>
          <button type="button" data-preset="2">2</button>
          <button type="button" data-preset="3">3</button>
          <button type="button" data-preset="5">5</button>
        </div>
      </div>
      <div class="gem-field">
        <span>事由</span>
        ${selectHtml('gem-category', categoryOptions, defaultCategory, '选择事由', '事由')}
      </div>
      <label>发放日期（可补发）
        <input name="gem_date" type="date" class="js-datepicker" value="${_gemAuditDefaultRange().to}" max="${_gemAuditDefaultRange().to}">
      </label>
      <label>备注（可不填）
        <input name="note" maxlength="30" placeholder="例如：主动复习了错题">
      </label>
      <button type="submit" class="primary gem-grant-btn">${_petImg(PET_ASSET + '/gems/gem.webp', '', 'gem-ico')}<span>发宝石</span></button>
    </form>
    <div class="gem-ledger">
      <h3>最近发放</h3>
      ${shown.length ? shown.map(_gemRowHtml).join('') : '<p class="muted">还没有发放记录。</p>'}
      ${more}
    </div>`;
}

function _bindGemsManage(root, pageRoot) {
  if (typeof initSels === 'function') initSels(root);
  if (typeof initDatePickersIn === 'function') initDatePickersIn(root);
  const dateInput = root.querySelector('input[name="gem_date"]');
  if (dateInput && dateInput._fpInstance && dateInput._fpInstance.set) {
    // 补发只能选今天及以前
    dateInput._fpInstance.set('maxDate', _gemAuditDefaultRange().to);
  }
  root.querySelectorAll('[data-preset]').forEach(btn => {
    btn.addEventListener('click', () => {
      root.querySelector('input[name="gems"]').value = btn.dataset.preset;
      // 数量变了就是另一笔意图, 换新的幂等键。
      _gemToken = null;
    });
  });
  const form = root.querySelector('#gem-form');
  // 表单内容一改就换新的幂等键: 否则超时后拿旧 token 改数量重试,
  // 服务端会当成同一笔而丢掉新的数量。
  form.addEventListener('input', () => { _gemToken = null; });
  form.addEventListener('change', () => { _gemToken = null; });
  form.addEventListener('submit', (ev) => _submitGems(ev, root));
  root.querySelectorAll('[data-revoke]').forEach(btn => {
    btn.addEventListener('click', () => _revokeGem(btn.dataset.revoke, btn));
  });
  root.querySelectorAll('[data-revoke-plus]').forEach(btn => {
    btn.addEventListener('click', () => _revokePlusGem(btn.dataset.revokePlus, btn));
  });
  const moreBtn = root.querySelector('[data-gem-recent-more]');
  if (moreBtn) moreBtn.addEventListener('click', () => {
    _gemRecentExpanded = !_gemRecentExpanded;
    if (pageRoot) renderGemsPage(pageRoot);
  });
}

/* ====== 发放记录审计 ====== */
// 最近 30 天: 今天往前推 29 天到今天 (含首尾共 30 天)
function _gemAuditDefaultRange() {
  const p = (n) => String(n).padStart(2, '0');
  const fmt = (d) => `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())}`;
  const now = new Date();
  const today = new Date(now.getFullYear(), now.getMonth(), now.getDate());
  const start = new Date(today.getFullYear(), today.getMonth(), today.getDate() - 29);
  return { from: fmt(start), to: fmt(today) };
}

async function _loadGemAudit() {
  const st = _gemAudit;
  if (!st.initialized) {
    const range = _gemAuditDefaultRange();
    st.from = range.from;
    st.to = range.to;
    st.initialized = true;
  }
  const qs = new URLSearchParams();
  if (st.from) qs.set('date_from', st.from);
  if (st.to) qs.set('date_to', st.to);
  if (st.category) qs.set('category', st.category);
  if (st.subject) qs.set('subject', st.subject);
  const query = qs.toString();
  try {
    const r = await api('GET', '/kid/gems/grants' + (query ? `?${query}` : ''));
    st.items = Array.isArray(r.items) ? r.items : [];
    st.totalCount = Number(r.total_count) || 0;
    st.totalGems = Number(r.total_gems) || 0;
    st.byDate = Array.isArray(r.by_date) ? r.by_date : [];
    st.bySubject = Array.isArray(r.by_subject) ? r.by_subject : [];
    st.byReason = Array.isArray(r.by_reason) ? r.by_reason : [];
    st.error = '';
  } catch (e) {
    st.items = [];
    st.totalCount = 0;
    st.totalGems = 0;
    st.byDate = [];
    st.bySubject = [];
    st.byReason = [];
    st.error = e.message || '未知错误';
  }
  st.loaded = true;
}

function _gemAuditSubject(row) {
  const linked = row.assignment || null;
  return (linked && linked.subject) || row.subject || '';
}

function _gemAuditCategoryLabel(row) {
  if (row.reason === 'earn_a_plus') return 'A+ 奖励';
  const note = String(row.note || '');
  const idx = note.indexOf(' · ');
  return idx >= 0 ? note.slice(0, idx) : (note || '其他');
}

function _gemAuditBreakdown(items) {
  const dateMap = new Map();
  const subjectMap = new Map();
  const reasonMap = new Map();
  (items || []).forEach(row => {
    const gems = Number(row.gems) || 0;
    const d = String(row.date || '');
    const ds = dateMap.get(d) || { date: d, count: 0, gems: 0 };
    ds.count += 1; ds.gems += gems; dateMap.set(d, ds);
    const subj = _gemAuditSubject(row) || '未分科';
    const s = subjectMap.get(subj) || { label: subj, count: 0, gems: 0 };
    s.count += 1; s.gems += gems; subjectMap.set(subj, s);
    const cat = _gemAuditCategoryLabel(row);
    const r = reasonMap.get(cat) || { label: cat, count: 0, gems: 0 };
    r.count += 1; r.gems += gems; reasonMap.set(cat, r);
  });
  return {
    dates: [...dateMap.values()].sort((a, b) => b.date.localeCompare(a.date)),
    subjects: [...subjectMap.values()],
    reasons: [...reasonMap.values()],
  };
}

function _gemAuditBreakdownHtml(items) {
  if (!items || !items.length) return '';
  const st = _gemAudit;
  // 优先用后端按发放日期算好的汇总; 老接口/测试桩没带时回退到前端按明细算
  const b = (st && Array.isArray(st.bySubject) && st.bySubject.length)
    ? { dates: st.byDate || [], subjects: st.bySubject, reasons: st.byReason || [] }
    : _gemAuditBreakdown(items);
  const line = list => list.map(x => `${escapeAttr(x.label)} ${x.count} 笔 / ${x.gems} 颗`).join(' · ');
  const dateLine = list => (list || []).map(x => `${escapeAttr(String(x.date).slice(5))} ${x.count} 笔 / ${x.gems} 颗`).join(' · ');
  return `
    <div class="gem-audit-breakdown">
      <div><span class="muted">按日期</span><span>${dateLine(b.dates) || '—'}</span></div>
      <div><span class="muted">按科目</span><span>${line(b.subjects)}</span></div>
      <div><span class="muted">按事由</span><span>${line(b.reasons)}</span></div>
    </div>`;
}

function _gemAuditCsv(items) {
  const esc = (v) => {
    const s = String(v == null ? '' : v);
    return /[",\n]/.test(s) ? '"' + s.replace(/"/g, '""') + '"' : s;
  };
  const lines = [['日期', '科目', '事由/说明', '宝石数'].join(',')];
  (items || []).forEach(row => {
    const linked = row.assignment || null;
    const taskName = (linked && linked.task_name) || row.task_name;
    const label = row.reason === 'earn_a_plus'
      ? `A+ · ${taskName || '作业'}`
      : (row.note || row.reason);
    lines.push([row.date, _gemAuditSubject(row), label, row.gems].map(esc).join(','));
  });
  return '\ufeff' + lines.join('\r\n') + '\r\n';
}

function _gemAuditExport() {
  const csv = _gemAuditCsv(_gemAudit.items);
  try {
    const blob = new Blob([csv], { type: 'text/csv;charset=utf-8' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    const d = new Date();
    const p = (n) => String(n).padStart(2, '0');
    a.download = `宝石发放审计_${d.getFullYear()}${p(d.getMonth() + 1)}${p(d.getDate())}.csv`;
    document.body.appendChild(a);
    a.click();
    a.remove();
    setTimeout(() => { try { URL.revokeObjectURL(url); } catch (e) { /* 忽略 */ } }, 0);
    toast(`已导出 ${_gemAudit.items.length} 条记录`);
  } catch (e) {
    toast('导出失败：' + e.message);
  }
}

function _gemAuditPrintHtml() {
  const st = _gemAudit;
  const rows = st.items.map(row => {
    const linked = row.assignment || null;
    const taskName = (linked && linked.task_name) || row.task_name;
    const label = row.reason === 'earn_a_plus'
      ? `A+ · ${taskName || '作业'}`
      : (row.note || row.reason);
    return `<tr><td>${escapeAttr(String(row.date))}</td><td>${escapeAttr(_gemAuditSubject(row) || '—')}</td>`
      + `<td>${escapeAttr(label)}</td><td class="num">+${row.gems}</td></tr>`;
  }).join('');
  const range = (st.from || st.to)
    ? ` · ${escapeAttr(st.from || '最早')} ~ ${escapeAttr(st.to || '今天')}`
    : '';
  return `<!doctype html><html lang="zh-CN"><head><meta charset="utf-8"><title>宝石发放审计</title>`
    + `<style>body{font-family:-apple-system,"PingFang SC","Microsoft YaHei",sans-serif;padding:24px;color:#3a2c1d}`
    + `h1{font-size:20px;margin:0 0 8px}p{color:#8a7964;margin:0 0 16px}`
    + `table{width:100%;border-collapse:collapse;font-size:14px}`
    + `th,td{border-bottom:1px solid #e8ddc9;padding:8px 6px;text-align:left}`
    + `th{color:#6b4a1c}.num{text-align:right;color:#2f7a3a;font-weight:700}</style></head><body>`
    + `<h1>宝石发放审计</h1><p>仅家长端 · 共 ${st.totalCount} 笔 · 合计 ${st.totalGems} 颗${range}</p>`
    + `<table><thead><tr><th>日期</th><th>科目</th><th>事由/说明</th><th class="num">宝石</th></tr></thead>`
    + `<tbody>${rows}</tbody></table></body></html>`;
}

function _gemAuditPrint() {
  try {
    const win = window.open('', '_blank');
    if (!win) { toast('浏览器拦截了打印窗口，请允许弹窗后重试'); return; }
    win.document.write(_gemAuditPrintHtml());
    win.document.close();
    win.focus();
    win.print();
  } catch (e) {
    toast('打印失败：' + e.message);
  }
}

function _gemAuditPresentHtml() {
  const st = _gemAudit;
  const rows = st.items.length
    ? st.items.map(_gemAuditRowHtml).join('')
    : '<p class="muted">没有符合条件的发放记录。</p>';
  return `
    <div class="gem-present" role="dialog" aria-modal="true" aria-label="宝石发放记录（出示给孩子看）">
      <header class="gem-present__head">
        <div>
          <h3>宝石发放记录</h3>
          <p class="muted">共 ${st.totalCount} 笔 · 合计 ${st.totalGems} 颗</p>
        </div>
        <button type="button" class="gem-present__close" data-gem-present-close="1">关闭并返回</button>
      </header>
      ${_gemAuditBreakdownHtml(st.items)}
      <div class="gem-present__list">${rows}</div>
      <p class="gem-present__note muted">仅家长端展示，孩子端没有这个入口。</p>
    </div>`;
}

function _bindGemAuditPresent(root) {
  root.querySelectorAll('[data-gem-present-close]').forEach(btn => {
    btn.addEventListener('click', () => {
      _gemAuditPresenting = false;
      renderGemsPage(root);
    });
  });
}

function _gemAuditHtml(data) {
  const categories = (Array.isArray(data.categories) && data.categories.length)
    ? data.categories
    : [{ value: 'other', label: '其他' }];
  const categoryOptions = [['', '全部事由']]
    .concat(categories.map(c => [c.value, c.label]))
    .concat([[GEM_AUDIT_A_PLUS, 'A+ 奖励']]);
  const subjectOptions = [['', '全部科目']].concat(GEM_AUDIT_SUBJECTS);
  const st = _gemAudit;
  let list;
  if (st.error) {
    list = `<p class="muted">发放记录加载失败：${escapeAttr(st.error)}</p>`;
  } else if (!st.items.length) {
    list = '<p class="muted">没有符合条件的发放记录。</p>';
  } else {
    list = st.items.map(_gemAuditRowHtml).join('');
  }
  const audit = Array.isArray(data.audit) ? data.audit : [];
  const flow = audit.length
    ? audit.map(_auditRowHtml).join('')
    : '<p class="muted">还没有余额变动。</p>';
  return `
    <div class="gem-grant-audit">
      <header class="gem-grant-audit__head">
        <div class="gem-grant-audit__title">
          <h3>操作审计 <span class="gem-private-tag">仅家长可见</span></h3>
          <p class="muted">只统计发放给孩子的宝石（家长发放与 A+ 奖励），可按日期、事由、科目筛选。</p>
        </div>
        <div class="gem-audit-actions">
          <button type="button" class="gem-audit-action" data-gem-audit-export="1">导出 CSV</button>
          <button type="button" class="gem-audit-action" data-gem-audit-print="1">打印</button>
          <button type="button" class="gem-audit-action gem-audit-action--primary" data-gem-audit-present="1">出示给孩子看</button>
        </div>
      </header>
      <form class="gem-audit-filter" id="gem-audit-form" novalidate>
        <label>开始日期
          <input name="date_from" type="date" class="js-datepicker" value="${escapeAttr(st.from)}">
        </label>
        <label>结束日期
          <input name="date_to" type="date" class="js-datepicker" value="${escapeAttr(st.to)}">
        </label>
        <div class="gem-field">
          <span>事由</span>
          ${selectHtml('gem-audit-category', categoryOptions, st.category, '全部事由', '事由')}
        </div>
        <div class="gem-field">
          <span>科目</span>
          ${selectHtml('gem-audit-subject', subjectOptions, st.subject, '全部科目', '科目')}
        </div>
        <div class="gem-audit-filter__actions">
          <button type="submit" class="primary gem-audit-search">搜索</button>
          <button type="button" class="gem-audit-reset">重置</button>
        </div>
      </form>
      <p class="gem-audit-summary muted">共 ${st.totalCount} 笔 · 合计 ${st.totalGems} 颗</p>
      ${_gemAuditBreakdownHtml(st.items)}
      <div class="gem-grant-audit__list">${list}</div>
      <details class="gem-audit-flow">
        <summary>余额变动流水（${audit.length}）</summary>
        <p class="muted">每次余额变动都留痕，撤销发放也不会删除记录。</p>
        ${flow}
      </details>
    </div>`;
}

function _gemAuditRowHtml(row) {
  const linked = row.assignment || null;
  const taskName = (linked && linked.task_name) || row.task_name;
  let label = row.note || row.reason;
  if (row.reason === 'earn_a_plus') label = `A+ · ${taskName || '作业'}`;
  return `
    <div class="gem-audit-row">
      <span class="gem-audit-row__date">${escapeAttr(String(row.date))}</span>
      <span class="gem-row__qty ${_gemQtyTier(row.gems)}">+${row.gems}</span>
      <span class="gem-row__label">${_gemRowTagHtml(row)}${escapeAttr(label)}</span>
    </div>`;
}

function _bindGemAudit(root, pageRoot) {
  if (typeof initSels === 'function') initSels(root);
  if (typeof initDatePickersIn === 'function') initDatePickersIn(root);
  const form = root.querySelector('#gem-audit-form');
  if (!form) return;
  const apply = async () => {
    const st = _gemAudit;
    st.from = (form.querySelector('[name="date_from"]').value || '').trim();
    st.to = (form.querySelector('[name="date_to"]').value || '').trim();
    st.category = form.querySelector('#gem-audit-category').value || '';
    st.subject = form.querySelector('#gem-audit-subject').value || '';
    await _loadGemAudit();
    if (_gemTab === 'audit' && pageRoot) renderGemsPage(pageRoot);
  };
  form.addEventListener('submit', (ev) => { ev.preventDefault(); apply(); });
  // 事由/科目选完就筛, 不用再点一次搜索
  ['#gem-audit-category', '#gem-audit-subject'].forEach(sel => {
    const el = form.querySelector(sel);
    if (el) el.addEventListener('change', () => { apply(); });
  });
  const reset = form.querySelector('.gem-audit-reset');
  if (reset) {
    reset.addEventListener('click', async () => {
      const range = _gemAuditDefaultRange();
      _gemAudit.from = range.from; _gemAudit.to = range.to;
      _gemAudit.category = ''; _gemAudit.subject = '';
      _gemAudit.initialized = true;
      await _loadGemAudit();
      if (_gemTab === 'audit' && pageRoot) renderGemsPage(pageRoot);
    });
  }
  const exportBtn = root.querySelector('[data-gem-audit-export]');
  if (exportBtn) exportBtn.addEventListener('click', _gemAuditExport);
  const printBtn = root.querySelector('[data-gem-audit-print]');
  if (printBtn) printBtn.addEventListener('click', _gemAuditPrint);
  const presentBtn = root.querySelector('[data-gem-audit-present]');
  if (presentBtn) presentBtn.addEventListener('click', () => {
    _gemAuditPresenting = true;
    if (pageRoot) renderGemsPage(pageRoot);
  });
}

const GEM_ACTION_LABELS = {
  grant_bonus: '家长发放',
  revoke_bonus: '撤销发放',
  award_a_plus: 'A+ 奖励',
  revoke_a_plus: '撤销 A+',
  spend_shop: '商店消费',
  activity_lottery: '活动抽奖',
};

function _gemTime(iso) {
  try {
    return new Date(iso).toLocaleString('zh-CN', {
      month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit',
    });
  } catch (e) { return ''; }
}

function _auditRowHtml(row) {
  const label = GEM_ACTION_LABELS[row.action] || row.action;
  const cls = row.delta > 0 ? 'is-plus' : 'is-spend';
  return `
    <div class="audit-row ${cls}">
      <span class="audit-row__time">${escapeAttr(_gemTime(row.created_at))}</span>
      <span class="audit-row__label">${escapeAttr(label)}${row.note ? ' · ' + escapeAttr(row.note) : ''}</span>
      <span class="audit-row__flow">${row.balance_before} → ${row.balance_after}</span>
      <strong>${row.delta > 0 ? '+' : ''}${row.delta}</strong>
    </div>`;
}

const GEM_TASK_KIND_LABELS = { training: '培训', habit: '习惯' };

function _gemRowTagHtml(row) {
  const linked = row.assignment || null;
  const subject = (linked && linked.subject) || row.subject;
  if (subject) {
    return `<span class="subject-tag ${escapeAttr(subject)}">${escapeAttr(subject)}</span>`;
  }
  const kind = linked && linked.task_kind;
  if (kind && kind !== 'subject') {
    const label = linked.project_name || GEM_TASK_KIND_LABELS[kind] || '';
    if (label) {
      return `<span class="subject-tag ${escapeAttr(kind)}" title="${escapeAttr(label)}">${escapeAttr(label)}</span>`;
    }
  }
  return '';
}

// 数量分档颜色: 1 颗绿 / 2 颗橙 / 3 颗及以上红
function _gemQtyTier(gems) {
  const n = Number(gems) || 0;
  if (n <= 0) return 'is-spend';
  if (n === 1) return 'is-one';
  if (n === 2) return 'is-two';
  return 'is-many';
}

function _gemRowHtml(row) {
  const linked = row.assignment || null;
  const taskName = (linked && linked.task_name) || row.task_name;
  let label = row.note || row.reason;
  if (row.reason === 'earn_a_plus') label = `A+ · ${taskName || '作业'}`;
  let revoke = '';
  if (row.reason === 'bonus_manual') {
    revoke = `<button type="button" class="gem-revoke" data-revoke="${row.id}">撤销</button>`;
  } else if (row.reason === 'earn_a_plus' && row.assignment_id) {
    revoke = `<button type="button" class="gem-revoke" data-revoke-plus="${row.assignment_id}">撤销</button>`;
  }
  const cls = row.gems > 0 ? 'is-plus' : 'is-spend';
  return `
    <div class="gem-row ${cls}">
      <span class="gem-row__date">${String(row.date).slice(5)}</span>
      <span class="gem-row__qty ${_gemQtyTier(row.gems)}">${row.gems > 0 ? '+' : ''}${row.gems}</span>
      <span class="gem-row__label">${_gemRowTagHtml(row)}${escapeAttr(label)}</span>
      ${revoke}
    </div>`;
}

async function _submitGems(ev, root) {
  ev.preventDefault();
  const form = ev.currentTarget;
  const btn = form.querySelector('button[type="submit"]');
  const gems = Number(form.querySelector('input[name="gems"]').value);
  if (!Number.isInteger(gems) || gems < 1 || gems > 20) {
    toast('一次发 1~20 颗');
    return;
  }
  const category = form.querySelector('#gem-category').value;
  const note = form.querySelector('input[name="note"]').value.trim();
  const today = _gemAuditDefaultRange().to;
  const gemDate = (form.querySelector('input[name="gem_date"]').value || '').trim() || today;
  if (!/^\d{4}-\d{2}-\d{2}$/.test(gemDate)) {
    toast('发放日期格式不对，请重新选择');
    return;
  }
  if (gemDate > today) {
    toast('发放日期不能晚于今天');
    return;
  }
  const cat = ((_gemData && _gemData.categories) || []).find(c => c.value === category);
  const dateTip = gemDate === today ? `发放日期：${gemDate}` : `发放日期：${gemDate}（补发）`;
  const ok = await confirmDialog({
    title: '确认发放宝石',
    iconHtml: `<img class="confirm-gem" src="${PET_ASSET}/gems/gem.webp" alt="">`,
    leadHtml: `确认发放 <b class="confirm-strong">${gems}</b> 颗宝石给孩子？`,
    subject: cat ? cat.label : category,
    target: note || '（无备注）',
    note: `${dateTip}；发放后立即计入余额，并记入审计日志。`,
    okText: '确认发放',
  });
  if (!ok) return;
  if (!_gemToken) _gemToken = _newGemToken();
  btn.disabled = true;
  try {
    const r = await api('POST', '/kid/gems/bonus', {
      gems,
      category,
      note,
      gem_date: gemDate,
      client_token: _gemToken,
    });
    _gemToken = null;
    toast(r.granted ? `已发 ${gems} 颗宝石` : '这次已经记过了');
    await loadGemsPage();
  } catch (e) {
    toast(e.message);
    btn.disabled = false;
  }
}

async function _revokeGem(ledgerId, btn) {
  const ok = await confirmDialog({
    title: '撤销这笔宝石',
    lead: '这笔记录会从宝石账本里删掉，余额可能变成负数。',
    okText: '撤销',
    danger: true,
  });
  if (!ok) return;
  if (btn) btn.disabled = true;
  try {
    await api('DELETE', `/kid/gems/bonus/${ledgerId}`);
    toast('已撤销');
    await loadGemsPage();
  } catch (e) {
    if (btn) btn.disabled = false;
    toast(e.message);
  }
}

async function _revokePlusGem(assignmentId, btn) {
  const row = ((_gemData && _gemData.ledger) || [])
    .find(r => String(r.assignment_id) === String(assignmentId));
  const name = (row && ((row.assignment && row.assignment.task_name) || row.task_name)) || '这条作业';
  const ok = await confirmDialog({
    title: '撤销作业宝石',
    lead: `确认收回「${name}」的 1 颗宝石？`,
    note: '作业仍保持已完成，之后可以在看板重新奖励。',
    okText: '撤销',
    danger: true,
  });
  if (!ok) return;
  if (btn) btn.disabled = true;
  try {
    await api('DELETE', `/kid/gems/a-plus/${assignmentId}`);
    toast('已撤销');
    await loadGemsPage();
  } catch (e) {
    if (btn) btn.disabled = false;
    toast(e.message);
  }
}

// ====== 宠物图鉴 (家长端, 2026-11-22) ======
//
// 家长端「图鉴」Tab: 把九尾狐 1~9 尾的形态一次摊开, 方便对照孩子现在
// 长到哪儿、后面还有几种样子。只读页面, 不依赖孩子当前进度 —— 没养
// 也能看全; 当前形态用金色边框和「当前」角标标出来。
const ATLAS_FOX_CN = ['一', '二', '三', '四', '五', '六', '七', '八', '九'];

const ATLAS_TIPS = {
  unclaimed: '孩子尚未结缘灵宠，图鉴先收着九种化形。',
  egg: '神秘蛋尚未破壳，待灵狐降世，便能见它如今几尾。',
};

async function loadAtlasPage() {
  const root = document.getElementById('view-atlas');
  if (!root) return;
  root.innerHTML = '<p class="muted">正在翻开图鉴…</p>';
  let pet = null;
  try {
    pet = await api('GET', '/kid/pet');
  } catch (e) {
    // 图鉴是本地静态美术, 接口异常也要能看 —— 只是没有「当前」标记。
    pet = null;
  }
  renderAtlasPage(root, pet);
}

function renderAtlasPage(root, pet) {
  const tails = pet && pet.status === 'fox' ? Number(pet.tails) || 0 : 0;
  const completed = pet ? Number(pet.completed_count) || 0 : 0;
  const tip = pet ? (ATLAS_TIPS[pet.status] || '') : '';
  root.innerHTML = `
    <div class="atlas-page">
      <header class="atlas-head">
        <h2>宠物图鉴</h2>
        <p class="atlas-sub">九尾狐 · 从一尾到九尾${completed ? ` · 已育成 ${completed} 只` : ''}</p>
      </header>
      ${tip ? `<p class="atlas-tip">${escapeAttr(tip)}</p>` : ''}
      <div class="atlas-grid">
        ${ATLAS_FOX_CN.map((cn, i) => {
          const n = i + 1;
          const current = tails === n;
          return `
            <figure class="atlas-card${current ? ' is-current' : ''}">
              ${current ? '<span class="atlas-badge">当前</span>' : ''}
              <img class="atlas-art" src="${PET_ASSET}/pets/fox/fox_tail_${String(n).padStart(2, '0')}.webp"
                   alt="九尾狐的${cn}尾形态" loading="lazy">
              <figcaption>
                <strong>${cn}尾</strong>
                <span>${n} / 9</span>
              </figcaption>
            </figure>`;
        }).join('')}
      </div>
    </div>`;
}
