/* VitaFlow Tools (Web PC & Mobile) — đồng hồ nghỉ giữa hiệp, checklist buổi tập theo dữ liệu thật,
   cập nhật nước qua /app/water (có CSRF) và trợ lý nhanh tôn trọng ai_consent.
   Không hardcode dữ liệu mẫu và không ghi đè dữ liệu server bằng bộ nhớ cục bộ. */
(function () {
  if (window.VitaFlowTools) return;
  const dataEl = document.getElementById('vf-tools-data');
  if (!dataEl) return;

  let D = {};
  try { D = JSON.parse(dataEl.textContent || '{}'); } catch (e) { return; }
  const DAYS = Array.isArray(D.weekDays) ? D.weekDays : [];
  const HINTS = Array.isArray(D.hints) ? D.hints : [];
  const AI_CONSENT = !!D.aiConsent;
  const waterState = { ml: Number(D.water && D.water.ml) || 0, goal: Number(D.water && D.water.goal) || 2000 };

  // Trạng thái checklist chỉ lưu trong phiên trình duyệt (session-only, không ghi đè dữ liệu server)
  const doneMap = {};
  let sel = Math.max(0, DAYS.findIndex(d => d.isToday));
  let tab = 'plan';
  let open = false;
  let rest = { left: 0, total: 60, run: false, id: null };
  const chat = [{
    r: 'ai',
    m: AI_CONSENT
      ? 'Chào bạn! Mình hỗ trợ nhanh dựa trên lịch tập & lượng nước hôm nay của bạn (gợi ý tham khảo, không tự đổi mục tiêu calo).'
      : 'Chế độ offline (AI Consent đang tắt). Mình chỉ dùng dữ liệu buổi tập & nước hiện có trên thiết bị, không gửi dữ liệu ra ngoài.'
  }];

  const esc = (s) => (window.VitaFlow ? window.VitaFlow.esc(s) : String(s || ''));
  const toast = (m, t) => (window.VitaFlow ? window.VitaFlow.toast(m, t) : null);
  const pad = (n) => String(n).padStart(2, '0');
  const fmt = (s) => `${pad(Math.floor(s / 60))}:${pad(s % 60)}`;
  const doneOf = (i) => doneMap[i] || [];
  const exOf = (i) => (DAYS[i] && Array.isArray(DAYS[i].exercises) ? DAYS[i].exercises : []);
  const pct = (i) => { const ex = exOf(i); return ex.length ? Math.round(doneOf(i).length / ex.length * 100) : 0; };

  // ---------- Đồng hồ nghỉ giữa hiệp ----------
  const beep = () => {
    try {
      const Ctx = window.AudioContext || window.webkitAudioContext;
      if (!Ctx) return;
      const c = new Ctx(), o = c.createOscillator();
      o.frequency.value = 880; o.connect(c.destination); o.start();
      setTimeout(() => { o.stop(); c.close(); }, 300);
      if (navigator.vibrate) navigator.vibrate([180, 90, 180]);
    } catch (e) {}
  };
  const paintTimer = () => {
    const t = document.getElementById('vf-time');
    if (t) t.textContent = fmt(rest.left || rest.total);
    const b = document.getElementById('vf-tbtn');
    if (b) b.textContent = rest.run ? 'Tạm dừng' : 'Bắt đầu nghỉ';
  };
  const tick = () => {
    if (--rest.left <= 0) {
      clearInterval(rest.id); rest.run = false; rest.left = 0;
      beep(); toast('Hết giờ nghỉ — vào hiệp tiếp theo!');
    }
    paintTimer();
  };
  const toggleTimer = () => {
    if (rest.run) { clearInterval(rest.id); rest.run = false; }
    else { if (!rest.left) rest.left = rest.total; rest.run = true; rest.id = setInterval(tick, 1000); }
    paintTimer();
  };
  const setRest = (s) => { clearInterval(rest.id); rest = { left: 0, total: s, run: false, id: null }; paintTimer(); };

  // ---------- Trợ lý nhanh an toàn (offline fallback, không gửi PII) ----------
  const quickReply = (q) => {
    const low = q.toLowerCase();
    const d = DAYS[sel] || { label: 'Hôm nay', title: 'Chưa có buổi tập' };
    if (/đau|nhói|chấn thương|gối|lưng|vai/.test(low)) {
      return 'Nếu đau nhói khớp hoặc chóng mặt, hãy dừng bài tập ngay và trao đổi với bác sĩ hoặc Coach. Với mỏi cơ nhẹ, giảm mức tạ 20–30% và ưu tiên giãn cơ.';
    }
    if (/nước|uống/.test(low)) {
      const rem = Math.max(0, waterState.goal - waterState.ml);
      return `Hôm nay bạn đã uống ${waterState.ml}/${waterState.goal} ml.` + (rem ? ` Còn thiếu ${rem} ml, có thể bổ sung từng 250 ml.` : ' Đã đạt mục tiêu nước hôm nay!');
    }
    if (/calo|ăn|giảm cân/.test(low)) {
      return 'Gợi ý nhanh không tự đổi mục tiêu calo. Bạn hãy mở luồng Dinh dưỡng để xem thực đơn và tự xác nhận nếu muốn thay đổi công thức.';
    }
    return `${d.label}: ${d.title || 'Chưa có buổi tập'} (${exOf(sel).length} bài, hoàn thành ${pct(sel)}%).`;
  };

  // ---------- Render các tab ----------
  const view = {
    plan() {
      const d = DAYS[sel] || { label: 'Hôm nay', dateStr: '', title: 'Chưa có buổi tập', duration: 0, location: '' };
      const ex = exOf(sel), dn = doneOf(sel), p = pct(sel);
      return `
        <div class="flex gap-1.5 overflow-x-auto pb-2">${DAYS.map((x, i) => `
          <button type="button" data-act="day" data-i="${i}" class="shrink-0 px-2.5 py-1 rounded-full text-xs font-semibold ${i === sel ? 'bg-primary text-white' : 'bg-soft text-muted'}">${esc(x.short || x.label)}</button>`).join('')}
        </div>
        <div class="rounded-xl bg-soft/60 p-3 mt-1">
          <div class="flex justify-between items-center gap-2">
            <div><div class="text-xs text-muted">${esc(d.label)} ${esc(d.dateStr || '')}</div><div class="font-bold text-primary-dark">${esc(d.title || 'Chưa có buổi tập')}</div></div>
            <span class="text-xs font-bold text-primary-dark">${p}%</span>
          </div>
          <div class="h-2 rounded-full bg-white mt-2 overflow-hidden"><div class="h-full bg-primary transition-all" style="width:${p}%"></div></div>
        </div>
        ${ex.length ? `<ul class="mt-3 space-y-1.5">${ex.map((e, j) => `
          <li><label class="flex items-start gap-2.5 rounded-xl bg-soft/40 border border-line/60 p-2.5 cursor-pointer">
            <input type="checkbox" data-act="ex" data-j="${j}" ${dn.includes(j) ? 'checked' : ''} class="mt-0.5 w-4 h-4">
            <span class="flex-1 text-sm ${dn.includes(j) ? 'line-through text-muted' : 'font-medium'}">${esc(e.name)}${e.caution ? `<span class="block text-[11px] text-muted font-normal">${esc(e.caution)}</span>` : ''}</span>
            <span class="text-xs text-muted shrink-0">${esc(e.sets || '')}</span>
          </label></li>`).join('')}</ul>`
          : '<p class="text-xs text-muted mt-3">Chưa có bài tập cho ngày này. Hãy tạo kế hoạch tập mới ở trang chính.</p>'}
        <div class="rounded-xl bg-soft/60 p-3 mt-3">
          <div class="flex items-center justify-between">
            <span class="text-xs font-semibold text-muted flex items-center gap-1"><span class="material-symbols-outlined text-[16px]">timer</span>Đồng hồ nghỉ</span>
            <div class="flex gap-1">${[30, 60, 90].map(s => `<button type="button" data-act="rest" data-s="${s}" class="px-2 py-0.5 rounded-md text-xs ${rest.total === s ? 'bg-primary text-white' : 'bg-white border border-line'}">${s}s</button>`).join('')}</div>
          </div>
          <div class="flex items-center justify-between mt-2">
            <span id="vf-time" class="text-2xl font-head font-extrabold tabular-nums text-primary-dark">${fmt(rest.left || rest.total)}</span>
            <div class="flex gap-2">
              <button type="button" id="vf-tbtn" data-act="timer" class="btn btn-primary btn-sm">${rest.run ? 'Tạm dừng' : 'Bắt đầu nghỉ'}</button>
              <button type="button" data-act="rest" data-s="${rest.total}" class="btn btn-outline btn-sm">Đặt lại</button>
            </div>
          </div>
        </div>`;
    },
    health() {
      const wPct = Math.min(100, Math.round(waterState.ml / waterState.goal * 100));
      return `
        <div class="rounded-xl bg-soft/60 p-3">
          <div class="flex justify-between text-sm font-semibold">
            <span class="flex items-center gap-1"><span class="material-symbols-outlined text-sky-500 text-[18px]">water_drop</span>Nước hôm nay</span>
            <span>${waterState.ml} / ${waterState.goal} ml</span>
          </div>
          <div class="h-2 rounded-full bg-sky-100 mt-2 overflow-hidden"><div class="h-full bg-sky-400" style="width:${wPct}%"></div></div>
          <div class="flex gap-2 mt-2.5">
            <button type="button" data-act="water" data-v="250" class="btn btn-outline btn-sm flex-1">+250ml</button>
            <button type="button" data-act="water" data-v="500" class="btn btn-outline btn-sm flex-1">+500ml</button>
            <button type="button" data-act="water" data-v="-250" class="btn btn-ghost btn-sm">−250</button>
          </div>
        </div>
        <div class="mt-3 space-y-2 text-xs">
          <div class="font-semibold text-sm">Lưu ý an toàn (tham khảo)</div>
          ${HINTS.length ? HINTS.map(h => `<div class="rounded-xl bg-soft/50 p-2.5"><strong>${esc(h.applies_when)}:</strong> ${esc(h.text)}</div>`).join('')
            : '<div class="rounded-xl bg-soft/50 p-2.5 text-muted">Chưa có cảnh báo khớp/chấn thương. Lắng nghe cơ thể khi tập.</div>'}
        </div>`;
    },
    coach() {
      return `
        <div id="vf-chat" class="space-y-2 max-h-[42vh] overflow-y-auto">${chat.map(x => `
          <div class="flex ${x.r === 'me' ? 'justify-end' : ''}">
            <div class="max-w-[85%] px-3 py-2 rounded-2xl text-sm ${x.r === 'me' ? 'bg-primary text-white' : 'bg-soft/70'}">${esc(x.m)}</div>
          </div>`).join('')}
        </div>
        <div class="flex flex-wrap gap-1.5 mt-3">${['Hôm nay tập gì?', 'Uống bao nhiêu nước?', 'Tôi bị mỏi khớp gối'].map(c => `
          <button type="button" data-act="chip" class="px-2.5 py-1 rounded-full bg-soft text-primary-dark text-xs font-semibold">${esc(c)}</button>`).join('')}
        </div>
        <div class="flex gap-2 mt-3">
          <input id="vf-q" class="input flex-1 text-sm" placeholder="Nhập câu hỏi nhanh…">
          <button type="button" data-act="ask" class="btn btn-primary btn-sm"><span class="material-symbols-outlined text-[18px]">send</span></button>
        </div>`;
    },
  };

  // ---------- Khung Drawer (dùng token màu Member) ----------
  const root = document.createElement('div');
  root.id = 'vf-tools-root';
  root.innerHTML = `
    <button type="button" id="vf-fab" aria-label="Công cụ tập luyện" class="fixed z-40 bottom-20 right-4 lg:bottom-6 lg:right-6 btn btn-primary rounded-full shadow-lg px-4 py-2.5 flex items-center gap-1.5">
      <span class="material-symbols-outlined text-[20px]">timer</span><span class="text-xs font-semibold">Công cụ tập</span>
    </button>
    <div id="vf-ov" class="fixed inset-0 z-50 bg-black/40 hidden"></div>
    <aside id="vf-dr" class="fixed z-50 inset-x-0 bottom-0 max-h-[85vh] lg:inset-y-0 lg:right-0 lg:left-auto lg:w-[400px] lg:max-h-none rounded-t-3xl lg:rounded-none lg:rounded-l-3xl bg-white shadow-2xl flex flex-col hidden">
      <div class="px-5 pt-4 pb-2 flex items-center justify-between border-b border-line">
        <div><div class="font-head font-bold text-primary-dark text-base">Công cụ Tập luyện</div><div class="text-[11px] text-muted">${AI_CONSENT ? 'AI Consent đang bật' : 'Chế độ Offline (AI Consent tắt)'}</div></div>
        <button type="button" data-act="close" aria-label="Đóng" class="btn btn-ghost btn-sm"><span class="material-symbols-outlined">close</span></button>
      </div>
      <div class="px-5 flex gap-2 border-b border-line">
        <button type="button" data-act="tab" data-k="plan" class="px-3 py-2 text-xs font-semibold border-b-2">Buổi tập</button>
        <button type="button" data-act="tab" data-k="health" class="px-3 py-2 text-xs font-semibold border-b-2">Nước &amp; An toàn</button>
        <button type="button" data-act="tab" data-k="coach" class="px-3 py-2 text-xs font-semibold border-b-2">Hỏi nhanh</button>
      </div>
      <div id="vf-body" class="p-4 overflow-y-auto flex-1"></div>
    </aside>`;
  document.body.appendChild(root);

  const dr = document.getElementById('vf-dr');
  const ov = document.getElementById('vf-ov');
  const paint = () => {
    document.getElementById('vf-body').innerHTML = view[tab]();
    root.querySelectorAll('[data-act=tab]').forEach(b => {
      const on = b.dataset.k === tab;
      b.className = `px-3 py-2 text-xs font-semibold border-b-2 ${on ? 'border-primary text-primary-dark' : 'border-transparent text-muted'}`;
    });
    if (tab === 'coach') {
      const c = document.getElementById('vf-chat');
      if (c) c.scrollTop = c.scrollHeight;
    }
  };
  const show = (on, idx) => {
    open = on;
    if (idx != null && idx >= 0 && idx < DAYS.length) sel = idx;
    ov.classList.toggle('hidden', !on);
    dr.classList.toggle('hidden', !on);
    if (on) paint();
  };

  const ask = (q) => {
    q = (q || '').trim();
    if (!q) return;
    chat.push({ r: 'me', m: q });
    chat.push({ r: 'ai', m: quickReply(q) });
    if (chat.length > 24) chat.splice(0, chat.length - 24);
    paint();
  };

  root.addEventListener('click', async (e) => {
    const b = e.target.closest('[data-act]');
    if (!b && e.target === ov) return show(false);
    if (!b) return;
    const a = b.dataset.act;
    if (a === 'close') show(false);
    else if (a === 'tab') { tab = b.dataset.k; paint(); }
    else if (a === 'day') { sel = +b.dataset.i; paint(); }
    else if (a === 'timer') toggleTimer();
    else if (a === 'rest') { setRest(+b.dataset.s); paint(); }
    else if (a === 'water') {
      if (!window.VitaFlow) return;
      b.disabled = true;
      const res = await window.VitaFlow.post('/app/water', { ml: +b.dataset.v });
      b.disabled = false;
      if (res.ok) { waterState.ml = res.ml; waterState.goal = res.goal; paint(); toast('Đã cập nhật nước hôm nay!'); }
      else toast(res.error || 'Không cập nhật được lượng nước.', 'error');
    } else if (a === 'chip') ask(b.textContent);
    else if (a === 'ask') { const q = document.getElementById('vf-q'); if (q) ask(q.value); }
  });

  root.addEventListener('change', (e) => {
    if (e.target.dataset.act === 'ex') {
      const j = +e.target.dataset.j;
      const s = new Set(doneOf(sel));
      e.target.checked ? s.add(j) : s.delete(j);
      doneMap[sel] = [...s];
      paint();
    }
  });
  root.addEventListener('keydown', (e) => { if (e.key === 'Enter' && e.target.id === 'vf-q') ask(e.target.value); });
  document.addEventListener('keydown', (e) => { if (e.key === 'Escape' && open) show(false); });
  document.getElementById('vf-fab').addEventListener('click', () => show(true));
  document.querySelectorAll('.day-card').forEach((c, i) => c.addEventListener('click', () => show(true, i)));

  // Gắn submit AJAX (kèm CSRF) cho form tạo kế hoạch tập luyện trên trang Training
  const trainForm = document.getElementById('train-form');
  if (trainForm && window.VitaFlow) {
    trainForm.addEventListener('submit', async (e) => {
      e.preventDefault();
      const btn = document.getElementById('btn-gen-train');
      if (btn) btn.disabled = true;
      const res = await window.VitaFlow.post(trainForm.action || '/app/training/generate', new FormData(trainForm));
      if (btn) btn.disabled = false;
      if (res.ok) { toast('Đã tạo phiên bản kế hoạch tập mới!'); window.location.reload(); }
      else toast(res.error || 'Không tạo được kế hoạch tập.', 'error');
    });
  }

  window.VitaFlowTools = { open: show, water: () => ({ ...waterState }) };
})();
