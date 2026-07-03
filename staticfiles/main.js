/**
 * JUKA Marketplace — main.js
 */

// ── CSRF token ──────────────────────────────────────────────────────────────
function getCsrfToken() {
  const name = 'csrftoken';
  const val = `; ${document.cookie}`;
  const parts = val.split(`; ${name}=`);
  if (parts.length === 2) return decodeURIComponent(parts.pop().split(';').shift());
  const meta = document.querySelector('[name=csrfmiddlewaretoken]');
  return meta ? meta.value : '';
}

// ── Toast ───────────────────────────────────────────────────────────────────
function showToast(message, type) {
  const bg = type === 'error' ? 'bg-danger' : 'bg-success';
  const wrap = document.createElement('div');
  wrap.className = 'toast-container position-fixed bottom-0 end-0 p-3';
  wrap.style.zIndex = '10500';
  wrap.innerHTML = `<div class="toast align-items-center text-white ${bg} border-0" role="alert">
    <div class="d-flex">
      <div class="toast-body">${message}</div>
      <button type="button" class="btn-close btn-close-white me-2 m-auto" data-bs-dismiss="toast"></button>
    </div></div>`;
  document.body.appendChild(wrap);
  const t = new bootstrap.Toast(wrap.querySelector('.toast'), { delay: 2800 });
  t.show();
  wrap.querySelector('.toast').addEventListener('hidden.bs.toast', () => wrap.remove());
}

// ── AJAX fetch helper ────────────────────────────────────────────────────────
function ajaxGet(url) {
  return fetch(url, {
    method: 'GET',
    credentials: 'same-origin',
    headers: {
      'X-Requested-With': 'XMLHttpRequest',
      'X-CSRFToken': getCsrfToken(),
    }
  });
}

// ── DOMContentLoaded ─────────────────────────────────────────────────────────
document.addEventListener('DOMContentLoaded', function () {

  // ── Save buttons ──────────────────────────────────────────────────────────
  document.querySelectorAll('.save-btn').forEach(btn => {
    btn.addEventListener('click', function (e) {
      e.preventDefault();
      const id  = this.dataset.advertId;
      const url = this.getAttribute('href');
      const icon = this.querySelector('.heart-icon');
      const lbl  = this.querySelector('.action-label');
      const cnt  = document.querySelector('.save-count-' + id);

      // Optimistic UI
      const wasSaved = this.dataset.saved === '1';
      if (wasSaved) {
        icon && icon.classList.remove('saved');
        this.dataset.saved = '0';
      } else {
        icon && icon.classList.add('saved');
        this.dataset.saved = '1';
      }

      ajaxGet(url)
        .then(r => {
          if (r.status === 401) {
            // Show login modal
            const modal = document.getElementById('loginModal');
            if (modal) new bootstrap.Modal(modal).show();
            return null;
          }
          return r.json();
        })
        .then(d => {
          if (!d) return;
          const saved = d.saved;
          if (saved) {
            icon && icon.classList.add('saved');
            this.dataset.saved = '1';
          } else {
            icon && icon.classList.remove('saved');
            this.dataset.saved = '0';
          }
          if (cnt && d.save_count !== undefined) cnt.textContent = d.save_count;
          if (lbl) {
            lbl.innerHTML = `<span class="save-count-${id}">${d.save_count ?? ''}</span> ${saved ? 'Saved' : 'Save'}`;
          }
          if (icon) { icon.style.transform = 'scale(1.4)'; setTimeout(() => icon.style.transform = '', 220); }
        })
        .catch(() => { window.location.href = url; });
    });
  });

  // ── Like buttons ──────────────────────────────────────────────────────────
  document.querySelectorAll('.like-btn').forEach(btn => {
    btn.addEventListener('click', function (e) {
      e.preventDefault();
      const id  = this.dataset.advertId;
      const url = this.getAttribute('href');
      const icon = this.querySelector('.like-icon');
      const lbl  = document.querySelector('.like-label-' + id);

      const wasLiked = this.dataset.liked === '1';
      if (wasLiked) { icon && icon.classList.remove('liked'); this.dataset.liked = '0'; }
      else          { icon && icon.classList.add('liked');    this.dataset.liked = '1'; }

      ajaxGet(url)
        .then(r => {
          if (r.status === 401) {
            const modal = document.getElementById('loginModal');
            if (modal) new bootstrap.Modal(modal).show();
            if (wasLiked) { icon && icon.classList.add('liked'); this.dataset.liked = '1'; }
            else { icon && icon.classList.remove('liked'); this.dataset.liked = '0'; }
            return null;
          }
          return r.json();
        })
        .then(d => {
          if (!d) return;
          if (d.liked) { icon && icon.classList.add('liked'); this.dataset.liked = '1'; }
          else         { icon && icon.classList.remove('liked'); this.dataset.liked = '0'; }
          if (lbl && d.like_count !== undefined) lbl.textContent = d.like_count;
          if (icon) { icon.style.transform = 'scale(1.4)'; setTimeout(() => icon.style.transform = '', 220); }
        })
        .catch(() => { window.location.href = url; });
    });
  });

  // ── Product detail save button (different structure) ─────────────────────
  const detailSaveBtn = document.getElementById('save-btn');
  if (detailSaveBtn) {
    detailSaveBtn.addEventListener('click', function (e) {
      e.preventDefault();
      const id   = this.dataset.advertId;
      const url  = `/customers/save/${id}/`;
      const icon = document.getElementById('heart-icon');
      const cnt  = document.getElementById('save-count');
      const was  = this.dataset.saved === 'true';

      ajaxGet(url)
        .then(r => r.ok ? r.json() : null)
        .then(d => {
          if (!d) return;
          if (d.saved) {
            this.dataset.saved = 'true';
            if (icon) { icon.classList.remove('far'); icon.classList.add('fas', 'text-danger'); }
          } else {
            this.dataset.saved = 'false';
            if (icon) { icon.classList.remove('fas', 'text-danger'); icon.classList.add('far'); }
          }
          if (cnt && d.save_count !== undefined) cnt.textContent = '(' + d.save_count + ')';
          if (icon) { icon.style.transform = 'scale(1.4)'; setTimeout(() => icon.style.transform = '', 220); }
          showToast(d.saved ? '❤️ Saved!' : 'Removed from saved');
        })
        .catch(() => {});
    });
  }

  // ── Google login banner ───────────────────────────────────────────────────
  const banner = document.getElementById('google-login-banner');
  if (banner && !localStorage.getItem('glb_dismissed')) {
    setTimeout(() => banner.classList.remove('d-none'), 2000);
  }
  document.getElementById('dismiss-google-banner')?.addEventListener('click', function () {
    banner && banner.classList.add('d-none');
    localStorage.setItem('glb_dismissed', '1');
  });

});

// ── Lazy image fade-in ───────────────────────────────────────────────────────
if ('IntersectionObserver' in window) {
  const imgObserver = new IntersectionObserver((entries) => {
    entries.forEach(entry => {
      if (entry.isIntersecting) {
        const img = entry.target;
        img.classList.remove('img-loading');
        img.classList.add('loaded');
        imgObserver.unobserve(img);
      }
    });
  }, { rootMargin: '100px' });

  document.addEventListener('DOMContentLoaded', () => {
    document.querySelectorAll('img[loading="lazy"]').forEach(img => {
      if (img.complete) {
        img.classList.add('loaded');
      } else {
        // Don't hide — just observe
        img.addEventListener('load', () => img.classList.add('loaded'));
        img.addEventListener('error', () => img.classList.add('loaded'));
        imgObserver.observe(img);
      }
    });
  });
}
