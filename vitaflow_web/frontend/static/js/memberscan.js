/* Hội viên quét QR của ca ngay trong trình duyệt điện thoại / app, hiện thông báo thành công mượt mà rồi tự quay về trang trước. */
(function () {
  const btn = document.getElementById('btn-scan-shift');
  const box = document.getElementById('shift-reader');
  const msg = document.getElementById('shift-scan-msg');
  if (!btn) return;

  const defaultBtnHtml = btn.innerHTML;
  let scanner = null;
  let done = false;

  function resolveBackUrl() {
    if (btn.dataset.backUrl) return btn.dataset.backUrl;
    try {
      if (document.referrer) {
        const r = new URL(document.referrer);
        if (r.origin === location.origin && r.pathname.startsWith('/app') && !r.pathname.startsWith('/app/qr')) {
          return r.pathname + r.search;
        }
      }
    } catch (e) {}
    return '/app/';
  }

  function showSuccessOverlay(data, destUrl) {
    const old = document.getElementById('checkin-success-overlay');
    if (old) old.remove();
    const wrap = document.createElement('div');
    wrap.id = 'checkin-success-overlay';
    wrap.className = 'fixed inset-0 z-[190] bg-black/50 backdrop-blur-sm grid place-items-center p-5 transition-opacity duration-200';
    wrap.innerHTML =
      '<div class="bg-white rounded-3xl p-6 sm:p-7 max-w-sm w-full text-center shadow-2xl space-y-4 animate-[slide-in_.22s_ease]">' +
        '<div class="w-16 h-16 mx-auto rounded-full bg-emerald-100 text-emerald-600 grid place-items-center shadow-inner">' +
          '<span class="material-symbols-outlined text-[38px]" style="font-variation-settings:\'FILL\' 1">check_circle</span>' +
        '</div>' +
        '<div class="space-y-1">' +
          '<h3 class="font-head text-xl font-extrabold text-ink">Điểm danh thành công!</h3>' +
          '<p class="text-sm text-muted">' + VitaFlow.esc(data.message || 'Chúc bạn có buổi tập tràn đầy năng lượng!') + '</p>' +
        '</div>' +
        '<div class="rounded-2xl bg-emerald-50/80 border border-emerald-200/80 p-3.5 text-xs text-emerald-900 space-y-1">' +
          (data.shift_name ? '<div class="font-bold text-sm">' + VitaFlow.esc(data.shift_name) + '</div>' : '') +
          '<div class="flex items-center justify-center gap-3 text-emerald-700 font-semibold">' +
            (data.time ? '<span>🕒 ' + VitaFlow.esc(data.time) + '</span>' : '') +
            (data.streak ? '<span>🔥 Chuỗi ' + VitaFlow.esc(String(data.streak)) + ' ngày</span>' : '') +
          '</div>' +
        '</div>' +
        '<div class="w-full h-1.5 rounded-full bg-slate-100 overflow-hidden">' +
          '<div id="ck-prog" class="h-full bg-emerald-500 transition-all ease-linear" style="width:0%;transition-duration:1700ms"></div>' +
        '</div>' +
        '<div class="text-[11px] text-muted">Đang tự động quay lại màn hình trước…</div>' +
        '<a href="' + VitaFlow.esc(destUrl) + '" class="btn btn-primary w-full py-3">Quay lại ngay</a>' +
      '</div>';
    document.body.appendChild(wrap);
    requestAnimationFrame(() => {
      const bar = document.getElementById('ck-prog');
      if (bar) bar.style.width = '100%';
    });
    setTimeout(() => { location.replace(destUrl); }, 1750);
  }

  async function stopScanner() {
    if (scanner) {
      try { await scanner.stop(); } catch (e) {}
      scanner = null;
    }
    if (box) box.classList.add('hidden');
    btn.innerHTML = defaultBtnHtml;
  }

  async function handle(txt) {
    if (done) return;
    let u;
    try { u = new URL(txt, location.origin); } catch (e) {
      if (msg) msg.textContent = 'Mã QR không hợp lệ.';
      return;
    }
    if (!u.pathname.startsWith('/app/checkin/shift/')) {
      if (msg) msg.textContent = 'Đây không phải mã QR điểm danh của ca tập.';
      return;
    }
    done = true;
    if (msg) msg.textContent = '';
    await stopScanner();

    const backUrl = resolveBackUrl();
    const targetApi = u.pathname + '?back=' + encodeURIComponent(backUrl);
    try {
      const r = await fetch(targetApi, {
        headers: { Accept: 'application/json', 'X-Requested-With': 'XMLHttpRequest' }
      });
      const j = await r.json();
      if (j && j.ok) {
        showSuccessOverlay(j, j.redirect_url || backUrl);
        return;
      }
      const errText = (j && (j.message || j.error)) || 'Không thể điểm danh lúc này.';
      if (msg) msg.textContent = errText;
      if (window.VitaFlow) VitaFlow.toast(errText, 'error');
      if (j && j.redirect_url && !j.expired_qr) {
        setTimeout(() => { location.href = j.redirect_url; }, 1600);
      } else {
        done = false;
      }
    } catch (e) {
      location.href = targetApi;
    }
  }

  document.addEventListener('vitaflow:qr', (e) => handle(e.detail));   // camera native (app)

  btn.onclick = async () => {
    if (scanner) {
      await stopScanner();
      return;
    }
    if (msg) msg.textContent = '';
    if (!window.Html5Qrcode) {
      await new Promise((ok, no) => {
        const s = document.createElement('script');
        s.src = 'https://cdn.jsdelivr.net/npm/html5-qrcode@2.3.8/html5-qrcode.min.js';
        s.onload = ok;
        s.onerror = no;
        document.head.appendChild(s);
      }).catch(() => {
        if (msg) msg.textContent = 'Không tải được thư viện quét QR (cần internet).';
      });
    }
    if (!window.Html5Qrcode) return;
    done = false;
    box.classList.remove('hidden');
    scanner = new Html5Qrcode('shift-reader', { experimentalFeatures: { useBarCodeDetectorIfSupported: true } });
    scanner.start(
      { facingMode: 'environment' },
      { fps: 15, qrbox: (w, h) => { const s = Math.round(Math.min(w, h) * 0.78); return { width: s, height: s }; } },
      handle
    ).then(() => {
      btn.innerHTML = '<span class="material-symbols-outlined text-[18px]">close</span>Đóng Camera';
    }).catch(() => {
      if (msg) msg.textContent = 'Không mở được camera. Hãy cấp quyền camera cho trình duyệt.';
      box.classList.add('hidden');
      scanner = null;
    });
  };
})();
