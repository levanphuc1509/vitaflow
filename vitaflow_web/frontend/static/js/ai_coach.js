/* Logic tương tác cho trung tâm AI Coach Cá Nhân (dùng chung Member / Coach / Manager, Web & Mobile) */
(function () {
  const dataEl = document.getElementById('ai-coach-week-data');
  let weekDays = [];
  let currentDayIdx = 0;
  if (dataEl) {
    try {
      const parsed = JSON.parse(dataEl.textContent || '{}');
      weekDays = parsed.weekDays || [];
      currentDayIdx = typeof parsed.todayIdx === 'number' ? parsed.todayIdx : 0;
    } catch (_) {
      weekDays = [];
    }
  }

  // Chọn giới tính Nữ / Nam (ẩn hoàn toàn hằng số y tế)
  document.querySelectorAll('[data-sex-btn]').forEach((btn) => {
    btn.addEventListener('click', () => {
      const val = btn.dataset.sexBtn;
      const wrap = btn.parentElement;
      const hidden = wrap.closest('form')?.querySelector('input[name="sex"]');
      if (hidden) hidden.value = val;
      wrap.querySelectorAll('[data-sex-btn]').forEach((b) => {
        const active = b.dataset.sexBtn === val;
        b.className = active
          ? 'py-2 rounded-lg text-xs font-extrabold bg-[#b60051] text-white shadow-sm transition'
          : 'py-2 rounded-lg text-xs font-bold text-[#5c4f54] hover:text-[#1f1a1c] transition';
      });
    });
  });

  // Hiện thêm ô % mỡ khi chọn nguồn Máy đo thiết bị
  const srcSelect = document.getElementById('ai-coach-source');
  const bfWrap = document.getElementById('ai-coach-bf-wrap');
  if (srcSelect && bfWrap) {
    const syncBf = () => bfWrap.classList.toggle('hidden', srcSelect.value !== 'device');
    srcSelect.addEventListener('change', syncBf);
    syncBf();
  }

  // Chip gợi ý đồ kiêng / dị ứng / sở thích
  document.querySelectorAll('[data-ai-chip]').forEach((chip) => {
    chip.addEventListener('click', () => {
      const inp = document.getElementById('ai-coach-food-notes');
      if (!inp) return;
      const text = chip.dataset.aiChip;
      const cur = inp.value.trim();
      if (!cur.toLowerCase().includes(text.toLowerCase())) {
        inp.value = cur ? cur + ', ' + text : text;
      }
      inp.focus();
    });
  });

  // Lưu làm lịch mẫu tham khảo (dành cho Coach)
  const tplBtn = document.getElementById('btn-save-template');
  if (tplBtn) {
    tplBtn.addEventListener('click', () => {
      const f = tplBtn.closest('form');
      const h = f?.querySelector('input[name="save_as_template"]');
      if (h) h.value = '1';
      if (f?.requestSubmit) f.requestSubmit();
      else f?.submit();
    });
  }

  function renderDay(idx) {
    const day = weekDays[idx];
    if (!day) return;
    currentDayIdx = idx;
    const titleEl = document.getElementById('ai-coach-day-title');
    if (titleEl) titleEl.textContent = day.title || day.label;
    document.querySelectorAll('[data-ai-day]').forEach((b) => {
      const on = Number(b.dataset.aiDay) === idx;
      b.className = on
        ? 'ai-day-btn py-2 rounded-xl text-xs font-extrabold bg-[#5516be] text-white shadow-sm transition'
        : 'ai-day-btn py-2 rounded-xl text-xs font-extrabold bg-[#f5f1fa] text-[#5516be] hover:bg-[#e9ddff] transition';
    });
    const listEl = document.getElementById('ai-coach-exercises');
    if (!listEl) return;
    listEl.innerHTML = '';
    (day.exercises || []).forEach((ex) => {
      const row = document.createElement('div');
      row.className = 'p-3 rounded-2xl bg-[#fdfbfc] border border-[#e9ddff] flex items-center justify-between gap-2';
      row.innerHTML = `
        <label class="flex items-center gap-2.5 cursor-pointer min-w-0 flex-1">
          <input type="checkbox" data-ex-toggle="${ex.key}" ${ex.done ? 'checked' : ''} class="w-4 h-4 accent-[#b60051] rounded shrink-0">
          <div class="min-w-0">
            <p class="ex-name text-xs font-extrabold ${ex.done ? 'line-through text-slate-400' : 'text-[#1f1a1c]'}">${ex.name}${ex.sets ? ' • ' + ex.sets : ''}</p>
            <p class="ex-caution text-[10px] text-[#5c4f54]">${ex.caution || ''}</p>
          </div>
        </label>
        <button type="button" data-ex-swap="${ex.key}" class="px-2.5 py-1.5 rounded-lg bg-[#ffd9e4]/70 text-[#b60051] text-[10px] font-bold shrink-0 hover:bg-[#ffd9e4] transition">Đổi bài (khi mỏi khớp)</button>
      `;
      listEl.appendChild(row);
    });
  }

  document.querySelectorAll('[data-ai-day]').forEach((b) => {
    b.addEventListener('click', () => renderDay(Number(b.dataset.aiDay)));
  });

  const exContainer = document.getElementById('ai-coach-exercises');
  if (exContainer) {
    exContainer.addEventListener('change', async (e) => {
      const chk = e.target.closest('[data-ex-toggle]');
      if (!chk) return;
      const key = chk.dataset.exToggle;
      const j = await VitaFlow.post('/api/ai-coach/exercise-toggle', { key });
      if (j.ok) {
        const d = weekDays[currentDayIdx];
        const item = d && (d.exercises || []).find((x) => x.key === key);
        if (item) item.done = j.done;
        renderDay(currentDayIdx);
        if (j.done) VitaFlow.toast('Đã đánh dấu hoàn thành bài tập! 💪');
      }
    });

    exContainer.addEventListener('click', async (e) => {
      const btn = e.target.closest('[data-ex-swap]');
      if (!btn) return;
      if (window.VitaFlow && VitaFlow.setLoading) VitaFlow.setLoading(btn, true);
      else btn.disabled = true;
      const key = btn.dataset.exSwap;
      try {
        const j = await VitaFlow.post('/api/ai-coach/exercise-swap', { key });
        if (j.ok && j.exercise) {
          const d = weekDays[currentDayIdx];
          const idx = d ? (d.exercises || []).findIndex((x) => x.key === key) : -1;
          if (idx >= 0) d.exercises[idx] = j.exercise;
          renderDay(currentDayIdx);
          VitaFlow.toast('Đã chuyển sang bài tập giảm áp lực khớp!');
        } else {
          VitaFlow.toast(j.error || 'Không đổi được bài tập.', 'error');
        }
      } finally {
        if (window.VitaFlow && VitaFlow.setLoading) VitaFlow.setLoading(btn, false);
        else btn.disabled = false;
      }
    });
  }

  // Đổi món & Đã ăn đúng gợi ý & Chụp ảnh bữa ăn
  const mealsBox = document.getElementById('ai-coach-meals');
  if (mealsBox) {
    mealsBox.addEventListener('click', async (e) => {
      const swapBtn = e.target.closest('[data-ai-meal-swap]');
      if (swapBtn) {
        if (window.VitaFlow && VitaFlow.setLoading) VitaFlow.setLoading(swapBtn, true);
        else swapBtn.disabled = true;
        const meal = swapBtn.dataset.aiMealSwap;
        const idx = swapBtn.dataset.index || '0';
        try {
          const j = await VitaFlow.post('/api/ai-coach/meal-swap', { meal, index: idx });
          if (j.ok) {
            const card = swapBtn.closest('[data-meal-card]');
            const txt = card?.querySelector('.meal-text');
            const cal = card?.querySelector('.meal-kcal');
            if (txt) txt.textContent = j.meal_summary;
            if (cal) cal.textContent = j.meal_calo + ' kcal';
            swapBtn.dataset.index = String((Number(idx) + 1) % 3);
            VitaFlow.toast('Đã đổi sang món phù hợp bộ lọc của bạn! 🥗');
          } else {
            VitaFlow.toast(j.error || 'Chưa có món thay thế.', 'error');
          }
        } finally {
          if (window.VitaFlow && VitaFlow.setLoading) VitaFlow.setLoading(swapBtn, false);
          else swapBtn.disabled = false;
        }
        return;
      }

      const folBtn = e.target.closest('[data-ai-meal-followed]');
      if (folBtn) {
        const meal = folBtn.dataset.aiMealFollowed;
        const j = await VitaFlow.post('/api/ai-coach/meal-followed', { meal });
        if (j.ok) {
          folBtn.className = 'flex-1 py-1.5 rounded-xl bg-[#b60051] text-white text-[11px] font-bold transition';
          folBtn.textContent = '✓ Đã ghi nhận ăn chuẩn gợi ý';
          if (j.gained) VitaFlow.toast('+' + j.gained + ' điểm chuyên cần! 🎉');
        }
        return;
      }

      const photoBtn = e.target.closest('[data-ai-meal-photo]');
      if (photoBtn) {
        const sel = document.getElementById('ai-photo-meal-select');
        if (sel) sel.value = photoBtn.dataset.aiMealPhoto;
        const modal = document.getElementById('m-ai-meal-photo');
        if (modal) modal.classList.remove('hidden');
      }
    });
  }

  // Hỏi / Điều chỉnh nhanh với AI Coach
  const chatBtn = document.getElementById('ai-coach-chat-send');
  const chatIn = document.getElementById('ai-coach-chat-in');
  const chatRep = document.getElementById('ai-coach-chat-reply');
  async function sendQuickChat() {
    if (!chatIn || !chatRep || !chatIn.value.trim()) return;
    const message = chatIn.value.trim();
    if (window.VitaFlow && VitaFlow.setLoading) VitaFlow.setLoading(chatBtn, true);
    else if (chatBtn) chatBtn.disabled = true;
    try {
      const j = await VitaFlow.post('/api/ai-coach/quick-chat', { message });
      if (j.ok) {
        chatRep.textContent = j.reply;
        chatRep.classList.remove('hidden');
        chatIn.value = '';
      } else {
        VitaFlow.toast(j.error || 'Không gửi được yêu cầu.', 'error');
      }
    } finally {
      if (window.VitaFlow && VitaFlow.setLoading) VitaFlow.setLoading(chatBtn, false);
      else if (chatBtn) chatBtn.disabled = false;
    }
  }
  if (chatBtn) chatBtn.addEventListener('click', sendQuickChat);
  if (chatIn) {
    chatIn.addEventListener('keydown', (e) => {
      if (e.key === 'Enter') {
        e.preventDefault();
        sendQuickChat();
      }
    });
  }

  if (weekDays.length) renderDay(currentDayIdx);
})();
