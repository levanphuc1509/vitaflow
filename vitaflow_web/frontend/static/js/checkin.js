/* Trạm quét QR của Coach (dùng chung PC & mobile) */
(function () {
  const root = document.getElementById('checkin-root');
  if (!root) return;
  const SID = +root.dataset.shift;
  let left = 0;
  const holder = document.getElementById('qr-holder'), pq = document.getElementById('privacy-qr'), cnt = document.getElementById('qr-count');

  async function loadQR() {
    try {
      const j = await (await fetch('/coach/checkin/qr/' + SID, { headers: { Accept: 'application/json' } })).json();
      if (j && j.svg) {
        if (holder) holder.innerHTML = j.svg;
        if (pq) pq.innerHTML = j.svg;
        left = 60;
      }
    } catch (e) {
      if (holder) holder.textContent = 'Không tạo được mã QR';
    }
  }
  loadQR();
  setInterval(() => {
    left--;
    if (cnt) cnt.textContent = Math.max(left, 0);
    if (left <= 0) loadQR();
  }, 1000);

  // Tự động đồng bộ danh sách học viên vừa quét QR ca tập
  const statIn = document.getElementById('stat-in');
  const statMine = document.getElementById('stat-mine');
  const doneCount = document.getElementById('done-count');
  const doneList = document.getElementById('done-list');
  const mDoneList = document.getElementById('p-done');
  let knownCount = doneCount ? (+doneCount.textContent || 0) : null;

  function renderAvatar(it, size) {
    if (it.avatar_url) {
      return '<img src="' + VitaFlow.esc(it.avatar_url) + '" alt="" class="avatar object-cover" style="width:' + size + 'px;height:' + size + 'px">';
    }
    const hue = ((it.user_id || 1) * 47) % 360;
    const fs = Math.floor(size * 0.36);
    return '<span class="avatar" style="width:' + size + 'px;height:' + size + 'px;font-size:' + fs + 'px;background:hsl(' + hue + ' 70% 90%);color:hsl(' + hue + ' 45% 28%)">' + VitaFlow.esc(it.initials || '?') + '</span>';
  }

  async function refreshStatus(silent) {
    try {
      const r = await fetch('/coach/checkin/status/' + SID, { headers: { Accept: 'application/json' } });
      if (!r.ok) return;
      const j = await r.json();
      if (!j || !j.ok) return;
      const prev = knownCount;
      knownCount = j.in_count;
      if (statIn) statIn.textContent = j.in_count;
      if (statMine) statMine.textContent = j.mine_in;
      if (doneCount) doneCount.textContent = j.in_count;
      if (doneList && j.items.length) {
        doneList.innerHTML = j.items.map(it =>
          '<div class="py-2.5 flex items-center gap-3">' + renderAvatar(it, 40) +
          '<div class="min-w-0 flex-1"><div class="font-semibold text-sm truncate">' + VitaFlow.esc(it.name) +
          ' <span class="text-xs text-muted font-normal">' + VitaFlow.esc(it.code) + '</span></div>' +
          '<div class="text-xs text-muted">' + VitaFlow.esc(it.time) + ' · ' + VitaFlow.esc(it.method_label) + '</div></div>' +
          '<span class="pill bg-emerald-100 text-emerald-700">Thành công</span></div>'
        ).join('');
      }
      if (mDoneList && j.items.length) {
        mDoneList.innerHTML = j.items.map(it =>
          '<div class="card p-3 flex items-center gap-3">' + renderAvatar(it, 42) +
          '<div class="min-w-0 flex-1"><div class="font-semibold text-sm truncate">' + VitaFlow.esc(it.name) +
          ' <span class="text-xs text-muted font-normal">' + VitaFlow.esc(it.code) + '</span></div>' +
          '<div class="text-xs text-muted">' + VitaFlow.esc(it.time) + ' · ' + VitaFlow.esc(it.method_label) + '</div></div>' +
          '<span class="pill bg-emerald-100 text-emerald-700">Thành công</span></div>'
        ).join('');
      }
      const privOpen = priv && !priv.classList.contains('hidden');
      if (!silent && prev !== null && j.in_count > prev && !privOpen && j.items[0]) {
        VitaFlow.toast('Điểm danh mới: ' + j.items[0].name + ' (' + j.items[0].code + ')', 'success');
      }
    } catch (e) {}
  }
  setInterval(() => refreshStatus(false), 4000);

  // Privacy mode (Chế độ chỉ hiện QR & thoát mượt mà không cần tải lại trang)
  const priv = document.getElementById('privacy'), pc = document.getElementById('privacy-clock');
  const exitModal = document.getElementById('m-exit'), exitPass = document.getElementById('exit-pass'), exitErr = document.getElementById('exit-err');
  if (pc) {
    pc.textContent = new Date().toLocaleTimeString('vi-VN');
    setInterval(() => { pc.textContent = new Date().toLocaleTimeString('vi-VN'); }, 1000);
  }
  const btnPrivacy = document.getElementById('btn-privacy');
  if (btnPrivacy && priv) {
    btnPrivacy.onclick = () => {
      priv.classList.remove('hidden');
      priv.classList.add('flex');
      if (document.documentElement.requestFullscreen) {
        document.documentElement.requestFullscreen().catch(() => {});
      }
    };
  }
  const btnExit = document.getElementById('btn-exit');
  if (btnExit && exitModal) {
    btnExit.onclick = () => {
      if (exitErr) exitErr.classList.add('hidden');
      if (exitPass) exitPass.value = '';
      exitModal.classList.remove('hidden');
      setTimeout(() => exitPass && exitPass.focus(), 60);
    };
  }
  const exitForm = document.getElementById('exit-form');
  if (exitForm) {
    exitForm.onsubmit = async (e) => {
      e.preventDefault();
      if (exitErr) exitErr.classList.add('hidden');
      const j = await VitaFlow.post('/coach/checkin/unlock', { password: exitPass ? exitPass.value : '' });
      if (j.ok) {
        exitModal.classList.add('hidden');
        priv.classList.add('hidden');
        priv.classList.remove('flex');
        exitForm.reset();
        if (document.fullscreenElement && document.exitFullscreen) {
          document.exitFullscreen().catch(() => {});
        }
        await refreshStatus(true);
        VitaFlow.toast('Đã quay lại giao diện quản lý ca tập.', 'success');
      } else if (exitErr) {
        exitErr.classList.remove('hidden');
        exitPass && exitPass.select();
      }
    };
  }

  // Quét / nhập mã hội viên trực tiếp bởi Coach
  const res = document.getElementById('scan-result');
  async function submitCode(code) {
    const j = await VitaFlow.post('/coach/checkin/scan', { code, shift_id: SID });
    res.classList.remove('hidden', 'bg-emerald-50', 'bg-red-50', 'text-emerald-700', 'text-red-700');
    res.classList.add(j.ok ? 'bg-emerald-50' : 'bg-red-50', j.ok ? 'text-emerald-700' : 'text-red-700');
    res.textContent = j.message || j.error;
    if (j.ok) {
      const inp = document.getElementById('manual-code');
      if (inp) inp.value = '';
      await refreshStatus(true);
    }
  }
  const manualForm = document.getElementById('manual-form');
  if (manualForm) {
    manualForm.onsubmit = (e) => {
      e.preventDefault();
      const v = document.getElementById('manual-code').value.trim();
      if (v) submitCode(v);
    };
  }
  document.addEventListener('vitaflow:qr', (e) => submitCode(e.detail));   // camera native (app)
  let scanner = null;
  const btnCam = document.getElementById('btn-camera');
  if (btnCam) {
    btnCam.onclick = async function () {
      const box = document.getElementById('reader');
      if (scanner) {
        await scanner.stop().catch(() => {});
        scanner = null;
        box.classList.add('hidden');
        this.lastChild.textContent = 'Bật camera quét QR cá nhân';
        return;
      }
      if (!window.Html5Qrcode) {
        await new Promise((ok, no) => {
          const s = document.createElement('script');
          s.src = 'https://cdn.jsdelivr.net/npm/html5-qrcode@2.3.8/html5-qrcode.min.js';
          s.onload = ok; s.onerror = no;
          document.head.appendChild(s);
        }).catch(() => VitaFlow.toast('Không tải được thư viện quét QR (cần internet).', 'error'));
      }
      if (!window.Html5Qrcode) return;
      box.classList.remove('hidden');
      scanner = new Html5Qrcode('reader', { experimentalFeatures: { useBarCodeDetectorIfSupported: true } });
      let busy = false;
      scanner.start(
        { facingMode: 'environment' },
        { fps: 15, qrbox: (w, h) => { const s = Math.round(Math.min(w, h) * 0.78); return { width: s, height: s }; } },
        async (txt) => {
          if (busy) return;
          busy = true;
          await submitCode(txt);
          setTimeout(() => { busy = false; }, 2500);
        }
      ).catch(() => {
        VitaFlow.toast('Không mở được camera. Hãy cấp quyền hoặc nhập mã tay.', 'error');
        box.classList.add('hidden');
        scanner = null;
      });
      this.lastChild.textContent = 'Tắt camera';
    };
  }
})();
