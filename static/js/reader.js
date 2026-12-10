// The paper in the site's own reader (PDF.js): pages render as they scroll into view, text can be selected
// and quoted to the assistant, and page citations (#page=4) jump to the page.
const root = document.querySelector('.pdf-reader');
const pagesEl = root.querySelector('.reader-pages');
const pageInput = root.querySelector('.page-at input');
const totalEl = root.querySelector('.page-total');
const zoomEl = root.querySelector('.zoom-level');
const quoteBtn = root.querySelector('.quote-ask');
const ZOOMS = [0.5, 0.67, 0.8, 0.9, 1, 1.1, 1.25, 1.5, 1.75, 2, 2.5, 3];

const pdfjs = await import(root.dataset.lib);
pdfjs.GlobalWorkerOptions.workerSrc = root.dataset.worker;

let doc, baseWidth = 612, zoomIndex = 4, fit = 1, current = 1;
const pages = [];  // {el, rendered, task}

function scale() { return fit * ZOOMS[zoomIndex]; }

function layout() {
  const s = scale();
  pages.forEach(p => {
    p.el.style.width = Math.floor(p.w * s) + 'px';
    p.el.style.height = Math.floor(p.h * s) + 'px';
    p.el.style.setProperty('--scale-factor', s);
    p.el.style.setProperty('--total-scale-factor', s);
    if (p.rendered) { p.rendered = false; p.el.replaceChildren(); }
  });
  zoomEl.textContent = Math.round(ZOOMS[zoomIndex] * 100) + '%';
}

async function render(p, n) {
  if (p.rendered) return;
  p.rendered = true;
  const page = await doc.getPage(n);
  const viewport = page.getViewport({scale: scale()});
  const ratio = window.devicePixelRatio || 1;
  const canvas = document.createElement('canvas');
  canvas.width = Math.floor(viewport.width * ratio);
  canvas.height = Math.floor(viewport.height * ratio);
  canvas.style.width = Math.floor(viewport.width) + 'px';
  canvas.style.height = Math.floor(viewport.height) + 'px';
  const text = document.createElement('div');
  text.className = 'textLayer';
  p.el.replaceChildren(canvas, text);
  await page.render({canvas, canvasContext: canvas.getContext('2d'), viewport,
                     transform: ratio !== 1 ? [ratio, 0, 0, ratio, 0, 0] : null}).promise;
  await new pdfjs.TextLayer({textContentSource: page.streamTextContent(), container: text, viewport}).render();
}

const near = new IntersectionObserver((entries) => {
  entries.forEach(e => { if (e.isIntersecting) render(pages[e.target.dataset.n - 1], +e.target.dataset.n); });
}, {root: pagesEl, rootMargin: '600px 0px'});

const seen = new IntersectionObserver((entries) => {
  entries.forEach(e => {
    if (e.isIntersecting && e.intersectionRatio > 0.4) { current = +e.target.dataset.n; pageInput.value = current; }
  });
}, {root: pagesEl, threshold: [0.4]});

function goTo(n) {
  n = Math.max(1, Math.min(pages.length, n | 0));
  if (pages[n - 1]) pages[n - 1].el.scrollIntoView({block: 'start'});
}

try {
  doc = await pdfjs.getDocument({url: root.dataset.pdf}).promise;
  const first = (await doc.getPage(1)).getViewport({scale: 1});
  baseWidth = first.width;
  fit = Math.min(1.6, (pagesEl.clientWidth - 48) / baseWidth);
  pagesEl.replaceChildren();
  for (let n = 1; n <= doc.numPages; n++) {
    const el = document.createElement('div');
    el.className = 'pdf-page';
    el.dataset.n = n;
    el.setAttribute('aria-label', 'Page ' + n);
    pagesEl.appendChild(el);
    pages.push({el, w: first.width, h: first.height, rendered: false});
    near.observe(el);
    seen.observe(el);
  }
  totalEl.textContent = doc.numPages;
  layout();
  const m = location.hash.match(/page=(\d+)/);
  if (m) goTo(+m[1]);
} catch (err) {
  pagesEl.replaceChildren();
  const p = document.createElement('p');
  p.className = 'reader-note';
  p.innerHTML = 'The PDF could not be opened here. <a target="_blank" rel="noopener"></a>';
  p.querySelector('a').href = root.dataset.pdf;
  p.querySelector('a').textContent = 'Open it in a new tab';
  pagesEl.appendChild(p);
}

root.querySelectorAll('[data-zoom]').forEach(b => b.addEventListener('click', () => {
  const at = current;
  zoomIndex = Math.max(0, Math.min(ZOOMS.length - 1, zoomIndex + (+b.dataset.zoom)));
  layout();
  goTo(at);
}));
pageInput.addEventListener('change', () => goTo(+pageInput.value));
pageInput.addEventListener('keydown', (e) => { if (e.key === 'Enter') goTo(+pageInput.value); });

// Page citations anywhere on the page (overview, assistant answers) scroll the reader.
document.addEventListener('click', (e) => {
  const a = e.target.closest('a.cite[data-page]');
  if (!a || !pages.length) return;
  e.preventDefault();
  goTo(+a.dataset.page);
  history.replaceState(null, '', '#page=' + a.dataset.page);
});
window.addEventListener('hashchange', () => {
  const m = location.hash.match(/page=(\d+)/);
  if (m) goTo(+m[1]);
});

// Select text in the paper to quote it to the assistant.
let picked = '';
pagesEl.addEventListener('mouseup', () => {
  const sel = window.getSelection();
  const text = sel ? sel.toString().replace(/\s+/g, ' ').trim() : '';
  if (text.length < 4 || !pagesEl.contains(sel.anchorNode)) { quoteBtn.hidden = true; return; }
  picked = text.slice(0, 1500);
  const r = sel.getRangeAt(0).getBoundingClientRect();
  const box = root.getBoundingClientRect();
  quoteBtn.style.top = (r.bottom - box.top + 8) + 'px';
  quoteBtn.style.left = Math.max(8, r.left - box.left) + 'px';
  quoteBtn.hidden = false;
});
document.addEventListener('mousedown', (e) => { if (e.target !== quoteBtn) quoteBtn.hidden = true; });
quoteBtn.addEventListener('click', () => {
  quoteBtn.hidden = true;
  window.dispatchEvent(new CustomEvent('wrd:quote', {detail: {text: picked}}));
});
