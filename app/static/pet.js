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
    const [pet, shop] = await Promise.all([
      api('GET', '/kid/pet'),
      api('GET', '/kid/shop'),
    ]);
    _petData = pet;
    _shopData = shop;
    renderPetPage(root);
    _maybePlayGemAnimation(pet.gem_balance);
  } catch (e) {
    root.innerHTML = `<p class="muted">灵宠走丢了：${escapeAttr(e.message)}</p>`;
  }
}

function renderPetPage(root) {
  const p = _petData;
  if (!p) return;
  root.innerHTML = `
    <div class="pet-page">
      <header class="pet-head">
        <div>
          <h2>我的灵宠</h2>
          ${p.completed_count ? `<p class="pet-sub">已养成 ${p.completed_count} 只九尾狐</p>` : ''}
        </div>
        <div class="pet-wallet">
          <span class="gem-pill">${_petImg(PET_ASSET + '/gems/gem.webp', '宝石', 'gem-ico')} ${p.gem_balance}</span>
          <span class="pet-item">能量石 ${p.energy_stones}</span>
          <span class="pet-item">创世雷 ${p.has_thunder ? 1 : 0}</span>
        </div>
      </header>
      <div class="pet-switch">
        <button type="button" data-pet-pane="pet" class="${_petPane === 'pet' ? 'is-active' : ''}">我的灵宠</button>
        <button type="button" data-pet-pane="shop" class="${_petPane === 'shop' ? 'is-active' : ''}">神秘商人</button>
      </div>
      <div class="pet-body"></div>
    </div>`;
  root.querySelectorAll('[data-pet-pane]').forEach(btn => {
    btn.addEventListener('click', () => {
      _petPane = btn.dataset.petPane;
      renderPetPage(root);
    });
  });
  _renderPetBody(root.querySelector('.pet-body'));
}

function _renderPetBody(box) {
  if (!box) return;
  box.innerHTML = _petPane === 'shop' ? _shopHtml() : _petHtml();
  if (_petPane === 'shop') _bindShop(box);
  else _bindPet(box);
}

function _petHtml() {
  const p = _petData;
  if (p.status === 'unclaimed') {
    return `
      <div class="pet-stage">
        <div class="pet-art pet-art--empty">?</div>
        <h3>还没有神宠</h3>
        <p class="muted">先买一颗神蛋，小家伙才会来</p>
        <button class="primary" data-go="shop">去神秘商人</button>
      </div>
      ${_certWallHtml()}`;
  }
  if (p.status === 'egg') {
    const btn = p.has_thunder
      ? '<button class="primary" data-hatch="open">进入孵化界面</button>'
      : '<button class="primary" data-go="shop">去兑换创世雷</button>';
    return `
      <div class="pet-stage">
        ${_petImg(PET_ASSET + '/pets/fox/egg_stage_0.webp', '神蛋', 'pet-art')}
        <h3>神蛋</h3>
        <p class="muted">${p.has_thunder ? '雷已经握在手里，随时可以劈开' : '只差一道创世雷'}</p>
        ${btn}
      </div>
      ${_certWallHtml()}`;
  }

  const step = p.fed_total % 10;
  const pct = p.maxed ? 100 : Math.round(step / 10 * 100);
  const remain = p.maxed ? 0 : 10 - step;
  const next = p.maxed ? 9 : p.tails + 1;
  const feed = p.maxed
    ? '<button class="primary" data-restart="1">重新养一只</button>'
    : `<button class="primary" data-feed="1" ${p.energy_stones < 1 ? 'disabled' : ''}>喂养 · 消耗 1 颗能量石</button>`;
  const goStones = (!p.maxed && p.energy_stones < 1)
    ? '<button data-go="shop">去神秘商人</button>' : '';
  return `
    <div class="pet-stage">
      ${_petImg(PET_ASSET + `/pets/fox/fox_tail_${String(p.tails).padStart(2, '0')}.webp`,
                `${p.tails} 尾狐狸`, 'pet-art pet-art--fox')}
      <h3>${p.maxed ? '九尾圆满' : `${p.tails} 尾幼狐`}</h3>
      <div class="pet-progress"><div style="width:${pct}%"></div></div>
      <p class="muted">${p.maxed ? '它已经长成九尾狐啦' : `再喂 ${remain} 颗，长出第 ${next} 条尾巴`}</p>
      <div class="pet-actions">${feed}${goStones}</div>
    </div>
    ${_certWallHtml()}`;
}

function _certWallHtml() {
  const owned = new Map((_petData.certificates || []).map(c => [c.key, c]));
  return `
    <div class="cert-wall">
      <h3>证书墙</h3>
      <div class="cert-grid">
        ${CERT_META.map(meta => {
          const got = owned.get(meta.key);
          return `<button type="button" class="cert-card ${got ? 'is-earned' : 'is-locked'}"
                    data-cert="${meta.key}">
            <span class="cert-ribbon"></span>
            <strong>${got ? (got.name || meta.name) : '？？？'}</strong>
            <span>${got ? _gemDate(got.earned_at) : `${meta.tail} 尾解锁`}</span>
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
        <p class="muted">“用宝石换点让小家伙长大的东西吧。”</p>
      </div>
      <span class="gem-pill">${_petImg(PET_ASSET + '/gems/gem.webp', '宝石', 'gem-ico')} ${balance}</span>
    </div>
    ${balance < 0 ? '<p class="gem-debt">宝石透支了，先去赚宝石再来兑换。</p>' : ''}
    <div class="shop-grid">
      ${(s ? s.items : []).map(item => _shopCard(item, balance)).join('')}
    </div>`;
}

function _shopCard(item, balance) {
  const limit = item.max_owned != null && item.owned >= item.max_owned;
  const afford = balance >= item.price_gems;
  let text = `兑换 · ${item.price_gems} 宝石`;
  if (limit) text = '已拥有';
  else if (!afford) text = `再攒 ${item.price_gems - balance} 颗`;
  return `
    <div class="shop-card">
      ${_petImg(`${PET_ASSET}/items/${item.key}.webp`, item.name, 'shop-ico')}
      <div class="shop-card__main">
        <strong>${escapeAttr(item.name)}</strong>
        <p>${escapeAttr(item.desc)}</p>
        <span class="muted">持有 ${item.owned}${item.max_owned ? ` / ${item.max_owned}` : ''}</span>
      </div>
      <button class="${limit || !afford ? '' : 'primary'}" data-buy="${item.key}"
        ${limit || !afford ? 'disabled' : ''}>${text}</button>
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
  let p;
  try {
    p = await api('POST', '/kid/pet/feed');
  } catch (e) {
    toast(e.message);
    btn.disabled = false;
    return;
  }
  _petData = p;
  if (p.earned_certificate) _showCertificate(p.earned_certificate);
  try {
    await _reloadPetData();
  } catch (e) {
    // 喂养已经成功, 只是刷新失败: 用已有数据重画, 别把成功说成失败。
    renderPetPage(document.getElementById('view-pet'));
  }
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
  if (key !== 'energy_stone' && !confirm(`兑换${item.name}要 ${item.price_gems} 颗宝石，确定吗？`)) return;
  btn.disabled = true;
  try {
    const r = await api('POST', '/kid/shop/buy', { item_key: key });
    _petData = r.pet;
    _shopData = { gem_balance: r.gem_balance, items: r.items };
    if (key === 'divine_egg') _petPane = 'pet';
    renderPetPage(document.getElementById('view-pet'));
    toast(`换到了 ${item.name}`);
  } catch (e) {
    toast(e.message);
    btn.disabled = false;
  }
}

async function _restartPet(btn) {
  if (!confirm('上一只会回到星海，能量石和证书都留着；下一只要重新买神蛋和创世雷。确定吗？')) return;
  if (btn) btn.disabled = true;
  try {
    await api('POST', '/kid/pet/restart');
    _petPane = 'pet';
    await _reloadPetData();
    toast('新的神蛋在等你');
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
          ${_petImg(PET_ASSET + '/pets/fox/egg_ready.webp', '发光的神蛋', 'hatch-egg')}
          <h3>神蛋在发光</h3>
          <p class="muted">把创世雷倒向它</p>
          <button class="primary" data-hatch-go="1">劈开神蛋</button>
        </div>
      </div>
    </div>`);
  document.body.appendChild(overlay);
  overlay.querySelector('.pet-overlay__close').addEventListener('click', () => overlay.remove());
  overlay.querySelector('[data-hatch-go]').addEventListener('click', async (ev) => {
    const btn = ev.currentTarget;
    btn.disabled = true;
    btn.textContent = '雷落下了…';
    try {
      await api('POST', '/kid/pet/hatch');
      // 先把背后的页面刷新成狐狸, 这样用户点右上角 × 关闭也不会停在蛋。
      await _reloadPetData();
      overlay.querySelector('.hatch-stage').innerHTML = `
        ${_petImg(PET_ASSET + '/pets/fox/fox_tail_01.webp', '一尾狐狸', 'hatch-fox')}
        <h3>它出来了！</h3>
        <p class="muted">一只只有一条尾巴的小狐狸</p>
        <button class="primary" data-hatch-done="1">抱抱它</button>`;
      overlay.querySelector('[data-hatch-done]').addEventListener('click', async () => {
        overlay.remove();
        await _reloadPetData();
      });
    } catch (e) {
      toast(e.message);
      btn.disabled = false;
      btn.textContent = '劈开神蛋';
    }
  });
}

function _showCertificate(cert) {
  const overlay = el(`
    <div class="pet-overlay">
      <div class="cert-modal">
        <div class="cert-paper">
          <span class="cert-paper__school">九尾狐学院</span>
          <h3>${escapeAttr(cert.name)}</h3>
          <p>恭喜你陪它走到这里</p>
          <p class="cert-paper__date">${_gemDate(cert.earned_at)}</p>
        </div>
        <button class="primary" data-cert-done="1">收下证书</button>
      </div>
    </div>`);
  document.body.appendChild(overlay);
  overlay.querySelector('[data-cert-done]').addEventListener('click', () => overlay.remove());
}

function _maybePlayGemAnimation(balance) {
  const key = 'st.gem_seen';
  let seen = 0;
  try { seen = Number(localStorage.getItem(key) || 0); } catch (e) { /* 隐私模式 */ }
  try { localStorage.setItem(key, String(balance)); } catch (e) { /* 忽略 */ }
  const delta = Number(balance) - seen;
  if (!Number.isFinite(delta) || delta <= 0) return;
  _playGemAnimation(delta);
}

function _playGemAnimation(delta) {
  const overlay = el(`
    <div class="gem-overlay">
      <div class="gem-overlay__card">
        <video class="gem-video" src="${PET_ASSET}/gems/gem_earned.mp4"
               muted autoplay playsinline preload="auto"></video>
        <div class="gem-fallback" aria-hidden="true">💎</div>
        <div class="gem-plus">+${delta} 宝石</div>
        <div class="gem-actions"><button class="primary" data-gem-done="1">收下</button></div>
      </div>
    </div>`);
  document.body.appendChild(overlay);
  const video = overlay.querySelector('video');
  const fallback = overlay.querySelector('.gem-fallback');
  let ended = false;
  let timer = null;
  const showFallback = () => {
    if (ended) return;
    ended = true;
    if (timer) clearTimeout(timer);
    video.style.display = 'none';
    fallback.classList.add('is-on');
    overlay.querySelector('.gem-actions').classList.add('is-on');
  };
  // 首帧迟迟不来 (弱网) 也要有兜底。
  timer = setTimeout(showFallback, 6000);
  video.addEventListener('error', showFallback);
  video.addEventListener('playing', () => {
    if (timer) clearTimeout(timer);
    const dur = Number(video.duration);
    const wait = Number.isFinite(dur) && dur > 0 ? dur * 1000 + 1000 : 6000;
    timer = setTimeout(showFallback, Math.max(1500, wait));
  });
  video.addEventListener('ended', () => {
    ended = true;
    if (timer) clearTimeout(timer);
    overlay.querySelector('.gem-actions').classList.add('is-on');
  });
  // 自动播放被拦截时不要停在第一帧, 直接退回宝石弹跳。
  const playPromise = video.play();
  if (playPromise && typeof playPromise.catch === 'function') {
    playPromise.catch(showFallback);
  }
  overlay.querySelector('[data-gem-done]').addEventListener('click', () => overlay.remove());
}

async function toggleAplus(item, btn) {
  btn.disabled = true;
  try {
    if (item.a_plus) {
      await api('DELETE', `/kid/gems/a-plus/${item.id}`);
    } else {
      await api('POST', '/kid/gems/a-plus', { assignment_id: item.id });
    }
    item.a_plus = !item.a_plus;
    btn.classList.toggle('is-on', item.a_plus);
    btn.textContent = item.a_plus ? 'A+ 已评' : 'A+';
    toast(item.a_plus ? '已发 1 颗宝石' : '已撤销 A+');
  } catch (e) {
    toast(e.message);
  } finally {
    btn.disabled = false;
  }
}
