// Share and copy buttons on a paper's pages.
(function () {
  document.addEventListener('click', async (e) => {
    const share = e.target.closest('[data-share]');
    if (share) {
      try { await navigator.clipboard.writeText(share.dataset.share); } catch (err) { return; }
      const done = share.querySelector('.share-done');
      if (done) { done.hidden = false; setTimeout(() => { done.hidden = true; }, 1800); }
    }
    const copy = e.target.closest('[data-copy]');
    if (copy) {
      const src = document.querySelector(copy.dataset.copy);
      try { await navigator.clipboard.writeText(src.textContent); } catch (err) { return; }
      const label = copy.textContent;
      copy.textContent = 'Copied';
      setTimeout(() => { copy.textContent = label; }, 1500);
    }
  });
})();
