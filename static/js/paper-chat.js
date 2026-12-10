// Chat beside a paper. "Your Claude" sends the reader's own Anthropic key (kept in this browser only) with each
// message and streams the answer back; "Site assistant" is the built-in Ask form.
(function () {
  const root = document.querySelector('.chat');
  if (!root) return;
  const KEY = 'wrd.anthropicKey';
  const MODE = 'wrd.chatMode';
  const transcriptKey = 'wrd.chat.' + root.dataset.paper;
  const csrf = (JSON.parse(document.body.getAttribute('hx-headers') || '{}'))['X-CSRFToken'];
  const keyForm = root.querySelector('.chat-key');
  const log = root.querySelector('.chat-log');
  const form = root.querySelector('.chat-form');
  const hint = root.querySelector('.chat-hint');
  let messages = [];
  try { messages = JSON.parse(sessionStorage.getItem(transcriptKey) || '[]'); } catch (e) { messages = []; }

  function setMode(mode) {
    root.querySelectorAll('.chat-mode [role=radio]').forEach(b => b.setAttribute('aria-checked', b.dataset.mode === mode));
    root.querySelectorAll('.chat-body').forEach(p => { p.hidden = p.dataset.pane !== mode; });
    localStorage.setItem(MODE, mode);
    if (mode === 'claude') showKeyForm(!localStorage.getItem(KEY));
  }
  function showKeyForm(on) {
    keyForm.hidden = !on;
    log.hidden = form.hidden = on;
    keyForm.querySelector('[data-act=cancel-key]').hidden = !localStorage.getItem(KEY);
    if (on) keyForm.key.focus();
  }

  // Plain text with paragraphs, **bold** and `code`; everything is escaped first.
  function render(el, text) {
    const esc = text.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;');
    el.innerHTML = esc.split(/\n{2,}/).map(p => '<p>' + p
      .replace(/\*\*(.+?)\*\*/g, '<strong>$1</strong>')
      .replace(/`([^`]+)`/g, '<code>$1</code>')
      .replace(/\n/g, '<br>') + '</p>').join('');
  }
  function bubble(role, text) {
    hint && hint.remove();
    const div = document.createElement('div');
    div.className = 'msg ' + role;
    render(div, text);
    log.appendChild(div);
    log.scrollTop = log.scrollHeight;
    return div;
  }
  messages.forEach(m => bubble(m.role, m.content));

  async function send(text) {
    messages.push({role: 'user', content: text});
    bubble('user', text);
    const out = bubble('assistant', '');
    out.classList.add('busy');
    const tools = document.createElement('p');
    tools.className = 'msg-tools small muted';
    let answer = '';
    const button = form.querySelector('button');
    button.disabled = true;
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
          else if (ev.t === 'tool') { tools.textContent = (tools.textContent ? tools.textContent + ', ' : 'Used site tools: ') + ev.v; out.before(tools); }
          else if (ev.t === 'error') { throw new Error(ev.v); }
        }
        log.scrollTop = log.scrollHeight;
      }
      messages.push({role: 'assistant', content: answer || '(no answer)'});
    } catch (e) {
      messages.pop();  // the question goes back in the box, so the transcript stays user/assistant pairs
      form.message.value = text;
      out.classList.remove('busy');
      out.classList.add('bad');
      render(out, e.message);
    } finally {
      button.disabled = false;
      sessionStorage.setItem(transcriptKey, JSON.stringify(messages));
    }
  }

  root.querySelectorAll('.chat-mode [role=radio]').forEach(b => b.addEventListener('click', () => setMode(b.dataset.mode)));
  keyForm.addEventListener('submit', (e) => {
    e.preventDefault();
    const k = keyForm.key.value.trim();
    if (!k.startsWith('sk-ant-')) return;
    localStorage.setItem(KEY, k);
    keyForm.reset();
    showKeyForm(false);
    form.message.focus();
  });
  keyForm.querySelector('[data-act=cancel-key]').addEventListener('click', () => showKeyForm(false));
  root.querySelector('[data-act=key]').addEventListener('click', () => showKeyForm(true));
  root.querySelector('[data-act=clear]').addEventListener('click', () => {
    messages = [];
    sessionStorage.removeItem(transcriptKey);
    log.querySelectorAll('.msg, .msg-tools').forEach(n => n.remove());
  });
  form.addEventListener('submit', (e) => {
    e.preventDefault();
    const text = form.message.value.trim();
    if (!text || form.querySelector('button').disabled) return;
    form.reset();
    send(text);
  });
  form.message.addEventListener('keydown', (e) => {
    if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); form.requestSubmit(); }
  });
  setMode(localStorage.getItem(MODE) || 'claude');
})();
