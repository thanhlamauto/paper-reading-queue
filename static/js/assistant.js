// The assistant beside the PDF. "Your Claude" sends the reader's own Anthropic key (kept in this browser only)
// with each message and streams the answer; "Site assistant" posts to the built-in Ask, which cites pages.
(function () {
  const root = document.querySelector('.chat');
  if (!root) return;
  const KEY = 'wrd.anthropicKey', MODE = 'wrd.chatMode';
  const transcriptKey = 'wrd.chat.' + root.dataset.paper;
  const csrf = (JSON.parse(document.body.getAttribute('hx-headers') || '{}'))['X-CSRFToken'];
  const scroll = root.querySelector('.chat-scroll');
  const start = root.querySelector('.chat-start');
  const logs = {claude: root.querySelector('[data-log=claude]'), site: root.querySelector('[data-log=site]'), app: root.querySelector('[data-log=app]')};
  const keyForm = root.querySelector('.chat-key');
  const form = root.querySelector('.composer');
  const quoted = form.querySelector('.quoted');
  const modeSelect = form.mode;
  let mode = 'claude';
  let messages = [];
  try { messages = JSON.parse(sessionStorage.getItem(transcriptKey) || '[]'); } catch (e) { messages = []; }

  function refresh() {
    Object.entries(logs).forEach(([m, el]) => { el.hidden = m !== mode; });
    start.hidden = logs[mode].children.length > 0;
  }
  function setMode(m) {
    mode = m;
    modeSelect.value = m;
    const hint = form.querySelector('.mode-hint');
    if (hint) hint.textContent = modeSelect.selectedOptions[0]?.dataset.hint || '';
    localStorage.setItem(MODE, m);
    showKeyForm(false);
    refresh();
  }
  function showKeyForm(on) {
    keyForm.hidden = !on;
    form.hidden = scroll.hidden = on;
    if (on) keyForm.key.focus();
  }

  // Plain text with paragraphs, lists, **bold**, `code` and | tables |; everything is escaped first.
  function render(el, text) {
    const esc = text.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;');
    const inline = (s) => s.replace(/\*\*(.+?)\*\*/g, '<strong>$1</strong>').replace(/`([^`]+)`/g, '<code>$1</code>')
      .replace(/\(p\. ?(\d+)\)/g, '(<a class="page-ref cite" data-page="$1" href="#page=$1">p. $1</a>)');
    el.innerHTML = esc.split(/\n{2,}/).map(block => {
      const lines = block.split('\n');
      if (lines.every(l => /^\s*\|.*\|\s*$/.test(l))) {
        const rows = lines.filter(l => !/^\s*\|[\s:|-]+\|\s*$/.test(l))
          .map(l => l.trim().slice(1, -1).split('|').map(c => inline(c.trim())));
        return '<table><thead><tr>' + rows[0].map(c => '<th>' + c + '</th>').join('') + '</tr></thead><tbody>'
          + rows.slice(1).map(r => '<tr>' + r.map(c => '<td>' + c + '</td>').join('') + '</tr>').join('') + '</tbody></table>';
      }
      if (lines.every(l => /^\s*([-*]|\d+\.)\s/.test(l))) {
        const tag = /^\s*\d+\./.test(lines[0]) ? 'ol' : 'ul';
        return '<' + tag + '>' + lines.map(l => '<li>' + inline(l.replace(/^\s*([-*]|\d+\.)\s/, '')) + '</li>').join('') + '</' + tag + '>';
      }
      if (/^#{1,4}\s/.test(block)) return '<h4>' + inline(block.replace(/^#+\s/, '')) + '</h4>';
      return '<p>' + inline(block).replace(/\n/g, '<br>') + '</p>';
    }).join('');
  }
  function bubble(role, text) {
    const div = document.createElement('div');
    div.className = 'msg ' + role;
    render(div, text);
    logs.claude.appendChild(div);
    refresh();
    scroll.scrollTop = scroll.scrollHeight;
    return div;
  }
  messages.forEach(m => bubble(m.role, m.content));

  async function askClaude(text) {
    messages.push({role: 'user', content: text});
    bubble('user', text);
    const out = bubble('assistant', '');
    out.classList.add('busy');
    let answer = '', tools = null;
    try {
      const resp = await fetch(root.dataset.url, {
        method: 'POST',
        headers: {'Content-Type': 'application/json', 'X-CSRFToken': csrf, 'X-Anthropic-Key': localStorage.getItem(KEY) || ''},
        body: JSON.stringify({messages: messages}),
      });
      if (!resp.ok) {
        const err = await resp.json().catch(() => ({}));
        throw new Error(err.error || 'The chat could not start (' + resp.status + ').');
      }
      const reader = resp.body.getReader();
      const dec = new TextDecoder();
      let buf = '';
      for (;;) {
        const {value, done} = await reader.read();
        if (done) break;
        buf += dec.decode(value, {stream: true});
        let nl;
        while ((nl = buf.indexOf('\n')) >= 0) {
          const ev = JSON.parse(buf.slice(0, nl));
          buf = buf.slice(nl + 1);
          if (ev.t === 'text') { answer += ev.v; render(out, answer); out.classList.remove('busy'); }
          else if (ev.t === 'tool') {
            if (!tools) { tools = document.createElement('p'); tools.className = 'msg-tools'; out.before(tools); }
            tools.textContent = (tools.textContent ? tools.textContent + ', ' : 'Used site tools: ') + ev.v;
          } else if (ev.t === 'error') { throw new Error(ev.v); }
        }
        scroll.scrollTop = scroll.scrollHeight;
      }
      messages.push({role: 'assistant', content: answer || '(no answer)'});
    } catch (e) {
      messages.pop();  // the question goes back in the box, so the transcript stays user/assistant pairs
      form.message.value = text;
      out.classList.remove('busy');
      out.classList.add('bad');
      render(out, e.message);
    } finally {
      sessionStorage.setItem(transcriptKey, JSON.stringify(messages));
    }
  }

  async function askSite(text) {
    const body = new FormData();
    body.append('question', text.slice(0, 500));
    const resp = await fetch(root.dataset.ask, {method: 'POST', headers: {'X-CSRFToken': csrf}, body: body});
    const html = await resp.text();
    logs.site.insertAdjacentHTML('beforeend', html);
    if (window.htmx) window.htmx.process(logs.site.lastElementChild);
    refresh();
    scroll.scrollTop = scroll.scrollHeight;
  }

  // "Your Claude": the reader's own Claude app with this site connected (MCP). The question opens there.
  function askApp(text) {
    const prompt = 'Using Weekly Research, open the paper arXiv ' + root.dataset.paper + ' ("' + root.dataset.title + '") and answer from it, citing pages.\n\n' + text;
    navigator.clipboard?.writeText(prompt).catch(() => {});
    window.open('https://claude.ai/new?q=' + encodeURIComponent(prompt), '_blank', 'noopener');
    const note = document.createElement('div');
    note.className = 'msg note';
    note.innerHTML = '<p></p><p class="small muted">Sent to claude.ai in a new tab; Claude answers there. The prompt is also copied, to paste into Claude Code instead.</p>';
    note.firstChild.textContent = text;
    if (!root.dataset.connected) {
      const warn = document.createElement('p');
      warn.className = 'small';
      warn.innerHTML = 'Claude can only open this paper once the Weekly Research connector is added. <a></a>';
      warn.querySelector('a').href = root.dataset.connect;
      warn.querySelector('a').textContent = 'Add it in one step';
      note.appendChild(warn);
    }
    logs.app.appendChild(note);
    refresh();
  }

  let pending = null;  // a message waiting for the key to be added
  async function send(text) {
    if (mode === 'claude' && !localStorage.getItem(KEY)) { pending = text; showKeyForm(true); return; }
    const q = quoted.hidden ? '' : quoted.textContent;
    const full = q ? '> ' + q.replace(/\n/g, '\n> ') + '\n\n' + text : text;
    quoted.hidden = true; quoted.textContent = '';
    const button = form.querySelector('.send');
    button.disabled = true;
    try { await (mode === 'claude' ? askClaude(full) : mode === 'app' ? askApp(full) : askSite(full)); } finally { button.disabled = false; }
  }

  // The reader hands over selected text to quote.
  window.addEventListener('wrd:quote', (e) => {
    quoted.textContent = e.detail.text;
    quoted.hidden = false;
    form.message.focus();
  });
  quoted.addEventListener('click', () => { quoted.hidden = true; quoted.textContent = ''; });

  root.querySelectorAll('[data-prompt]').forEach(b => b.addEventListener('click', () => send(b.dataset.prompt)));
  modeSelect.addEventListener('change', () => setMode(modeSelect.value));
  keyForm.addEventListener('submit', (e) => {
    e.preventDefault();
    const k = keyForm.key.value.trim();
    if (!k.startsWith('sk-ant-')) return;
    localStorage.setItem(KEY, k);
    keyForm.reset();
    showKeyForm(false);
    form.message.focus();
    if (pending) { const t = pending; pending = null; send(t); }
  });
  keyForm.querySelector('[data-act=cancel-key]').addEventListener('click', () => {
    setMode('site');
    if (pending) { const t = pending; pending = null; send(t); }
  });
  root.querySelector('[data-act=clear]').addEventListener('click', () => {
    messages = [];
    sessionStorage.removeItem(transcriptKey);
    logs.claude.replaceChildren();
    refresh();
  });
  form.addEventListener('submit', (e) => {
    e.preventDefault();
    const text = form.message.value.trim();
    if (!text || form.querySelector('.send').disabled) return;
    form.reset();
    modeSelect.value = mode;
    send(text);
  });
  form.message.addEventListener('keydown', (e) => {
    if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); form.requestSubmit(); }
  });
  setMode(localStorage.getItem(MODE) || root.dataset.default);
})();
