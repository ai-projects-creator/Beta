// Nothing is loaded from Instagram until the reader taps.
for (const b of document.querySelectorAll('[data-video]')) b.addEventListener('click', () => {
  const box = b.closest('.video'), f = document.createElement('iframe');
  f.src = b.dataset.video + 'embed/'; f.title = b.dataset.title; f.allow = 'autoplay; encrypted-media; fullscreen'; f.referrerPolicy = 'strict-origin';
  box.classList.add('on'); box.replaceChildren(f); f.focus();
});
for (const b of document.querySelectorAll('[data-share]')) b.addEventListener('click', async () => {
  const d = {title: document.title, text: b.dataset.share, url: document.querySelector('link[rel=canonical]').href};
  try {
    if (navigator.share) { await navigator.share(d); return; }
    await navigator.clipboard.writeText(d.text + ' ' + d.url); b.textContent = 'Link copied';
  } catch (e) { if (e.name !== 'AbortError') b.textContent = 'Copy the address from your browser'; }
});
