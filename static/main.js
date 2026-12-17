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


// JUKA delegated share controls: one listener serves every product card.
document.addEventListener('click', async function (event) {
  const shareButton = event.target.closest('.share-trigger');
  if (shareButton) {
    event.preventDefault();
    event.stopPropagation();
    const title = shareButton.dataset.title || 'JUKA listing';
    const url = shareButton.dataset.url || window.location.href;
    const text = shareButton.dataset.text || '';
    if (navigator.share) {
      try { await navigator.share({ title, text, url }); }
      catch (error) { if (error.name !== 'AbortError') console.warn('Share failed:', error); }
      return;
    }
    const wrap = shareButton.closest('[class*="share-wrap-"]');
    const menu = wrap && wrap.querySelector('[class*="share-menu-"]');
    document.querySelectorAll('[class*="share-menu-"]').forEach(item => { if (item !== menu) item.style.display = 'none'; });
    if (menu) menu.style.display = menu.style.display === 'block' ? 'none' : 'block';
    return;
  }
  const copyButton = event.target.closest('.share-copy');
  if (copyButton) {
    event.preventDefault();
    try {
      const url = copyButton.dataset.url || '';
      if (navigator.clipboard && navigator.clipboard.writeText) await navigator.clipboard.writeText(url);
      else {
        const field = document.createElement('textarea');
        field.value = url; field.style.position = 'fixed'; field.style.opacity = '0';
        document.body.appendChild(field); field.select(); document.execCommand('copy'); field.remove();
      }
      copyButton.textContent = 'Copied!';
    } catch (_) { copyButton.textContent = 'Copy failed'; }
    return;
  }
  if (!event.target.closest('[class*="share-wrap-"]')) {
    document.querySelectorAll('.share-menu').forEach(menu => { menu.style.display = 'none'; });
  }
});


// ── First-visit engagement prompts: Google first, optional PWA install later ──
(function () {
  const KEY = 'juka_engagement_prompts_v1';
  const GOOGLE_AFTER_MS = 45 * 1000;
  const INSTALL_AFTER_MS = 120 * 1000;
  const GOOGLE_SCROLL = 0.20;
  const INSTALL_SCROLL = 0.45;
  let deferredInstallPrompt = null;
  let engagedMs = 0;
  let maxScroll = 0;
  let activePrompt = null;
  let dismissed = false;

  function readState() {
    try { return JSON.parse(localStorage.getItem(KEY) || 'null'); }
    catch (_) { return null; }
  }
  function saveState(state) {
    try { localStorage.setItem(KEY, JSON.stringify(state)); } catch (_) {}
  }
  const state = readState();
  // Returning visitors are not interrupted. Incognito/private sessions start clean.
  if (state && (state.installDone || state.dismissedUntil > Date.now())) return;

  const shell = document.getElementById('juka-engagement-prompt');
  const googlePanel = document.getElementById('juka-google-prompt');
  const installPanel = document.getElementById('juka-install-prompt');
  if (!shell || !googlePanel || !installPanel) return;

  const nextState = Object.assign({ googleDone: false, installDone: false, dismissedUntil: 0 }, state || {});
  const googleLink = document.getElementById('juka-google-prompt-link');
  const googleAvailable = shell.dataset.googleAvailable === 'true' && !!googleLink;
  const isIOS = /iphone|ipad|ipod/i.test(navigator.userAgent) && !window.MSStream;

  window.addEventListener('beforeinstallprompt', function (event) {
    event.preventDefault();
    deferredInstallPrompt = event;
  });

  function scrollProgress() {
    const doc = document.documentElement;
    const total = Math.max(1, doc.scrollHeight - window.innerHeight);
    maxScroll = Math.max(maxScroll, Math.min(1, window.scrollY / total));
  }
  function hidePrompt() {
    shell.classList.remove('is-visible');
    activePrompt = null;
  }
  function finishGoogle() {
    nextState.googleDone = true;
    saveState(nextState);
    hidePrompt();
  }
  function showGoogle() {
    if (!googleAvailable || nextState.googleDone || dismissed) {
      nextState.googleDone = true;
      saveState(nextState);
      return false;
    }
    googlePanel.hidden = false;
    installPanel.hidden = true;
    shell.classList.add('is-visible');
    activePrompt = 'google';
    nextState.googleDone = true;
    saveState(nextState);
    return true;
  }
  function showInstall() {
    if (nextState.installDone || dismissed) return;
    // On desktop/mobile Chromium show only when installability has been signalled.
    // iOS uses a short manual Add to Home Screen instruction instead.
    if (!deferredInstallPrompt && !isIOS) return;
    googlePanel.hidden = true;
    installPanel.hidden = false;
    const help = document.getElementById('juka-install-help');
    const installButton = document.getElementById('juka-install-button');
    if (isIOS) {
      installButton.hidden = true;
      help.hidden = false;
    } else {
      installButton.hidden = false;
      help.hidden = true;
    }
    shell.classList.add('is-visible');
    activePrompt = 'install';
  }

  document.querySelectorAll('[data-juka-prompt-dismiss]').forEach(button => {
    button.addEventListener('click', function () {
      // Dismissing Google only closes that invitation; the later install
      // invitation can still appear once the visitor reaches its own threshold.
      if (activePrompt === 'google') nextState.googleDone = true;
      if (activePrompt === 'install') {
        nextState.installDone = true;
        dismissed = true;
      }
      saveState(nextState);
      hidePrompt();
    });
  });
  document.querySelectorAll('[data-juka-prompt-next]').forEach(button => {
    button.addEventListener('click', function () {
      finishGoogle();
      // The install invitation still has its own later engagement threshold.
    });
  });
  const installButton = document.getElementById('juka-install-button');
  if (installButton) installButton.addEventListener('click', async function () {
    if (!deferredInstallPrompt) return;
    deferredInstallPrompt.prompt();
    try { await deferredInstallPrompt.userChoice; } catch (_) {}
    deferredInstallPrompt = null;
    nextState.installDone = true;
    saveState(nextState);
    hidePrompt();
  });
  window.addEventListener('appinstalled', function () {
    nextState.installDone = true;
    saveState(nextState);
    hidePrompt();
  });
  window.addEventListener('scroll', scrollProgress, { passive: true });
  scrollProgress();

  // Count only time the visitor is actively viewing the page, not background time.
  window.setInterval(function () {
    if (document.visibilityState !== 'visible' || dismissed || activePrompt) return;
    engagedMs += 1000;
    if (!nextState.googleDone && engagedMs >= GOOGLE_AFTER_MS && maxScroll >= GOOGLE_SCROLL) {
      showGoogle();
      return;
    }
    if (nextState.googleDone && !nextState.installDone &&
        engagedMs >= INSTALL_AFTER_MS && maxScroll >= INSTALL_SCROLL) {
      showInstall();
    }
  }, 1000);
})();
