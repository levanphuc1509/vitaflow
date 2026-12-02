/* AI Coach & nhật ký bữa ăn (dùng chung PC & mobile) */
const area = document.getElementById('menu-area');
const form = document.getElementById('nutri-form');
const formulaInput = form.elements.formula_parameter;
const formulaFields = ['age', 'height', 'weight'].map(name => form.elements[name]);
function syncFormulaFields() {
  const required = formulaInput.value !== 'skip';
  formulaFields.forEach(input => { input.required = required; });
}
formulaInput.addEventListener('change', syncFormulaFields);
syncFormulaFields();
function showStats(s) {
  const b = document.getElementById('stats-box');
  if (!s) {
    b.classList.add('hidden');
    b.querySelectorAll('[data-stat]').forEach(e => { e.textContent = ''; });
    document.querySelectorAll('[data-hero-label]').forEach(e => { e.textContent = 'Chưa có mục tiêu công thức'; });
    document.querySelectorAll('[data-hero-kcal]').forEach(e => { e.firstChild.textContent = '—'; });
    return;
  }
  document.querySelectorAll('[data-hero-label]').forEach(e => { e.textContent = 'Mục tiêu năng lượng tham khảo'; });
  document.querySelectorAll('[data-hero-kcal]').forEach(e => { e.firstChild.textContent = Math.round(s.calo_muc_tieu); });
  b.classList.remove('hidden');
  ['bmr', 'tdee', 'calo_muc_tieu'].forEach(k => b.querySelector('[data-stat=' + k + ']').textContent = Math.round(s[k]));
  b.querySelector('[data-stat=macro]').textContent = s.macro.protein_g + ' / ' + s.macro.carb_g + ' / ' + s.macro.fat_g + 'g'; }
form.onsubmit = async (e) => {
  e.preventDefault(); const btn = document.getElementById('btn-gen'), fd = new FormData(e.target); fd.set('fresh', area.querySelector('[data-followed],[data-swap]') ? '1' : '');
  btn.disabled = true; btn.lastElementChild.textContent = form.dataset.aiConsent === '1' && formulaInput.value !== 'skip' ? 'Đang tạo gợi ý…' : 'Đang tạo gợi ý offline…';
  const j = await VitaFlow.post('/app/nutrition/generate', fd); btn.disabled = false; btn.lastElementChild.textContent = 'Tạo lại gợi ý';
  if (j.ok) { area.innerHTML = j.html; showStats(j.stats); document.querySelectorAll('.modal').forEach(m => m.classList.add('hidden')); } else VitaFlow.toast(j.error, 'error'); };
area.addEventListener('click', async (e) => {
  const sw = e.target.closest('[data-swap]'), fl = e.target.closest('[data-followed]'), ph = e.target.closest('[data-photo-meal]');
  if (ph) document.getElementById('photo-meal').value = ph.dataset.photoMeal;
  if (sw) { sw.disabled = true; const j = await VitaFlow.post('/app/nutrition/swap', { meal: sw.dataset.meal, index: sw.dataset.index }); j.ok ? area.innerHTML = j.html : (VitaFlow.toast(j.error, 'error'), sw.disabled = false); }
  if (fl) { const j = await VitaFlow.post('/app/nutrition/followed', { meal: fl.dataset.meal });
    if (j.ok) { fl.outerHTML = '<span class="btn btn-ghost btn-sm cursor-default"><span class="material-symbols-outlined text-[18px]" style="font-variation-settings:\'FILL\' 1">check_circle</span>Đã ăn chuẩn theo AI</span>'; j.gained && VitaFlow.toast('+' + j.gained + ' điểm chuyên cần! 🎉'); } }
});
