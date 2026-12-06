/* AI Coach & nhật ký bữa ăn (dùng chung PC & mobile) */
const area = document.getElementById('menu-area');
const form = document.getElementById('nutri-form');
if (form) {
  const formulaInput = form.elements.formula_parameter;
  document.querySelectorAll('[data-nutri-sex]').forEach((btn) => {
    btn.addEventListener('click', () => {
      const val = btn.dataset.nutriSex;
      if (formulaInput) formulaInput.value = val === 'male' ? 'plus_5' : 'minus_161';
      btn.parentElement.querySelectorAll('[data-nutri-sex]').forEach((b) => {
        const active = b.dataset.nutriSex === val;
        b.className = active
          ? 'py-1.5 rounded-lg text-xs font-extrabold bg-[#b60051] text-white shadow-sm'
          : 'py-1.5 rounded-lg text-xs font-bold text-[#5c4f54]';
      });
    });
  });

  function showStats(s) {
    const b = document.getElementById('stats-box');
    if (!b) return;
    if (!s) {
      b.classList.add('hidden');
      b.querySelectorAll('[data-stat]').forEach((e) => { e.textContent = ''; });
      document.querySelectorAll('[data-hero-label]').forEach((e) => { e.textContent = 'Chưa có mục tiêu năng lượng'; });
      document.querySelectorAll('[data-hero-kcal]').forEach((e) => { e.firstChild.textContent = '—'; });
      return;
    }
    document.querySelectorAll('[data-hero-label]').forEach((e) => { e.textContent = 'Mục tiêu năng lượng tham khảo'; });
    document.querySelectorAll('[data-hero-kcal]').forEach((e) => { e.firstChild.textContent = Math.round(s.calo_muc_tieu); });
    b.classList.remove('hidden');
    ['bmr', 'tdee', 'calo_muc_tieu'].forEach((k) => {
      const el = b.querySelector('[data-stat=' + k + ']');
      if (el) el.textContent = Math.round(s[k]);
    });
    const mEl = b.querySelector('[data-stat=macro]');
    if (mEl) mEl.textContent = s.macro.protein_g + ' / ' + s.macro.carb_g + ' / ' + s.macro.fat_g + 'g';
  }

  form.onsubmit = async (e) => {
    e.preventDefault();
    const btn = document.getElementById('btn-gen');
    const fd = new FormData(e.target);
    fd.set('fresh', area && area.querySelector('[data-followed],[data-swap]') ? '1' : '');
    if (btn) {
      if (window.VitaFlow && VitaFlow.setLoading) VitaFlow.setLoading(btn, true);
      else btn.disabled = true;
      btn.lastElementChild.textContent = form.dataset.aiConsent === '1' ? 'Đang tạo gợi ý…' : 'Đang tạo gợi ý offline…';
    }
    try {
      const j = await VitaFlow.post('/app/nutrition/generate', fd);
      if (j.ok) {
        if (area) area.innerHTML = j.html;
        showStats(j.stats);
        document.querySelectorAll('.modal').forEach((m) => m.classList.add('hidden'));
        VitaFlow.toast('Đã cập nhật thực đơn phù hợp chỉ số & sở thích! 🥗');
      } else {
        VitaFlow.toast(j.error, 'error');
      }
    } finally {
      if (btn) {
        if (window.VitaFlow && VitaFlow.setLoading) VitaFlow.setLoading(btn, false);
        else btn.disabled = false;
        btn.lastElementChild.textContent = 'Tạo lại gợi ý thực đơn';
      }
    }
  };
}

if (area) {
  area.addEventListener('click', async (e) => {
    const sw = e.target.closest('[data-swap]');
    const fl = e.target.closest('[data-followed]');
    const ph = e.target.closest('[data-photo-meal]');
    if (ph) {
      const pm = document.getElementById('photo-meal');
      if (pm) pm.value = ph.dataset.photoMeal;
    }
    if (sw) {
      sw.disabled = true;
      const j = await VitaFlow.post('/app/nutrition/swap', { meal: sw.dataset.meal, index: sw.dataset.index });
      if (j.ok) area.innerHTML = j.html;
      else {
        VitaFlow.toast(j.error, 'error');
        sw.disabled = false;
      }
    }
    if (fl) {
      const j = await VitaFlow.post('/app/nutrition/followed', { meal: fl.dataset.meal });
      if (j.ok) {
        fl.outerHTML = '<span class="btn btn-ghost btn-sm cursor-default"><span class="material-symbols-outlined text-[18px]" style="font-variation-settings:\'FILL\' 1">check_circle</span>Đã ăn chuẩn theo AI</span>';
        if (j.gained) VitaFlow.toast('+' + j.gained + ' điểm chuyên cần! 🎉');
      }
    }
  });
}
