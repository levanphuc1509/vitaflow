/* Bảng tin dùng chung (Member / Coach / Manager): thả tim, bình luận nhanh, nước uống, chế độ nghỉ giữ streak */
(function () {
  document.querySelectorAll('[data-like]').forEach((b) => {
    b.addEventListener('click', async () => {
      const j = await VitaFlow.post('/api/feed/' + b.dataset.like + '/like');
      if (!j.ok) return;
      b.classList.toggle('text-rose-600', j.liked);
      b.classList.toggle('text-primary', j.liked);
      b.classList.toggle('text-muted', !j.liked);
      const ic = b.querySelector('.material-symbols-outlined');
      if (ic) ic.style.fontVariationSettings = "'FILL' " + (j.liked ? 1 : 0);
      const cnt = b.querySelector('.like-count');
      if (cnt) cnt.textContent = j.count;
    });
  });

  document.querySelectorAll('[data-water]').forEach((b) => {
    b.addEventListener('click', async () => {
      const j = await VitaFlow.post('/app/water', { ml: b.dataset.water });
      if (!j.ok) return;
      const mlEl = document.getElementById('water-ml');
      if (mlEl) mlEl.textContent = j.ml;
      const barEl = document.getElementById('water-bar');
      if (barEl) barEl.style.width = Math.min(100, Math.round((j.ml / j.goal) * 100)) + '%';
      const cupsText = document.getElementById('water-count-text');
      if (cupsText) cupsText.textContent = Math.round(j.ml / 250) + '/' + Math.round(j.goal / 250) + ' ly';
      VitaFlow.toast('Đã cập nhật lượng nước hôm nay: ' + j.ml + 'ml 💧');
    });
  });

  document.querySelectorAll('[data-period-toggle], #period').forEach((btn) => {
    btn.addEventListener('click', async function () {
      const j = await VitaFlow.post('/app/period-mode');
      if (!j.ok) return;
      document.querySelectorAll('#period').forEach((sw) => {
        sw.className = 'w-12 h-7 rounded-full transition relative ' + (j.on ? 'bg-primary-dark' : 'bg-slate-300');
        if (sw.firstElementChild) {
          sw.firstElementChild.className = 'absolute top-0.5 w-6 h-6 rounded-full bg-white shadow transition-all ' + (j.on ? 'left-[22px]' : 'left-0.5');
        }
      });
      document.querySelectorAll('[data-period-state]').forEach((el) => {
        el.textContent = j.on ? 'Bật' : 'Tắt';
      });
      VitaFlow.toast(j.on ? 'Đã bật Chế độ nghỉ giữ Streak. Chuỗi ngày tập của bạn được bảo vệ 💗' : 'Đã tắt Chế độ nghỉ giữ Streak.');
    });
  });

  document.querySelectorAll('form[data-feed-comment]').forEach((f) => {
    f.addEventListener('submit', async (e) => {
      e.preventDefault();
      const pid = f.dataset.feedComment;
      const inp = f.querySelector('input[name="body"]');
      const body = inp ? inp.value.trim() : '';
      if (!body) return;
      const j = await VitaFlow.post('/api/feed/' + pid + '/comment', { body });
      if (j.ok) location.reload();
      else VitaFlow.toast(j.error || 'Không gửi được bình luận', 'error');
    });
  });

  document.addEventListener('click', async (e) => {
    const rp = e.target.closest('[data-report-post],[data-report-comment]');
    if (rp) {
      const reason = prompt('Lý do báo cáo (ví dụ: nội dung phản cảm, spam, quấy rối):');
      if (reason === null) return;
      const url = rp.dataset.reportPost ? '/app/post/' + rp.dataset.reportPost + '/report' : '/app/comment/' + rp.dataset.reportComment + '/report';
      const j = await VitaFlow.post(url, { reason });
      VitaFlow.toast(j.message || j.error || 'Đã gửi báo cáo', j.ok ? 'success' : 'error');
      return;
    }
    const bl = e.target.closest('[data-block-user]');
    if (bl && confirm('Chặn ' + (bl.dataset.name || 'người dùng này') + '? Bạn sẽ không còn thấy bài viết và bình luận của họ.')) {
      const j = await VitaFlow.post('/app/user/' + bl.dataset.blockUser + '/block');
      j.ok ? location.reload() : VitaFlow.toast(j.error || 'Không chặn được', 'error');
    }
  });
})();
