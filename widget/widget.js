/* Live chat widget. Plain JavaScript, no dependencies, everything inside a shadow root.
 * All text is written with textContent, never innerHTML, so messages cannot inject markup. */
(function () {
  'use strict';

  var script = document.currentScript;
  if (!script) return;
  var KEY = script.getAttribute('data-widget-key');
  var API = (script.getAttribute('data-api-url') || '').replace(/\/+$/, '');
  if (!KEY || !API) return console.error('[livechat] data-widget-key and data-api-url are required');

  var STORE = 'livechat:' + KEY;
  var PING_EVERY = 25000;
  var ACK_TIMEOUT = 10000;
  // Events from two servers can arrive out of order, so a resync asks for a few extra rows.
  var SYNC_OVERLAP = 20;

  // ---------- state ----------
  var saved = load();            // {token, conversationId, outbox: [{client_id, body}]}
  var config = null;
  var messages = new Map();      // seq -> message; the key removes duplicates
  var status = 'open';
  var unread = 0;
  var isOpen = false;
  var ui = {};

  function load() {
    try {
      var value = JSON.parse(localStorage.getItem(STORE)) || {};
      return { token: value.token, conversationId: value.conversationId, outbox: value.outbox || [] };
    } catch (e) { return { outbox: [] }; }
  }
  function save() {
    try { localStorage.setItem(STORE, JSON.stringify(saved)); } catch (e) { /* storage blocked */ }
  }
  function lastSeq() { return messages.size ? Math.max.apply(null, Array.from(messages.keys())) : 0; }

  function uuid() {
    if (window.crypto.randomUUID) return crypto.randomUUID(); // needs https or localhost
    var b = crypto.getRandomValues(new Uint8Array(16));
    b[6] = (b[6] & 15) | 64; b[8] = (b[8] & 63) | 128;
    var h = Array.from(b, function (x) { return x.toString(16).padStart(2, '0'); }).join('');
    return [h.slice(0, 8), h.slice(8, 12), h.slice(12, 16), h.slice(16, 20), h.slice(20)].join('-');
  }

  // ---------- HTTP ----------
  async function request(method, path, body) {
    var headers = {};
    if (body) headers['Content-Type'] = 'application/json';
    if (saved.token) headers.Authorization = 'Bearer ' + saved.token;
    var response = await fetch(API + '/api/widget' + path, {
      method: method, headers: headers, body: body && JSON.stringify(body), credentials: 'omit'
    });
    var data = await response.json().catch(function () { return {}; });
    if (!response.ok) {
      var detail = data.detail;
      var error = new Error((detail && detail.message) || (typeof detail === 'string' && detail) || 'Something went wrong');
      error.status = response.status;
      error.fields = (detail && detail.fields) || {};
      throw error;
    }
    return data;
  }
  function fetchConfig() {
    return request('GET', '/config?key=' + encodeURIComponent(KEY)).then(function (c) { config = c; });
  }

  async function startConversation(answers) {
    for (var attempt = 0; ; attempt++) {
      if (!saved.token) {
        saved.token = (await request('POST', '/sessions', {
          widget_key: KEY, page_url: location.href.slice(0, 1000)
        })).token;
        save();
      }
      try {
        var conversation = await request('POST', '/conversations', { answers: answers });
        saved.conversationId = conversation.id;
        status = conversation.status;
        save();
        connect();
        return;
      } catch (error) {
        if (error.status !== 401 || attempt) throw error;
        saved.token = null; // expired: get a new session once
      }
    }
  }

  // ---------- WebSocket ----------
  var socket = null, ready = false, retries = 0, reconnectTimer, pingTimer, pongTimer, ackTimer;

  function connect() {
    clearTimeout(reconnectTimer);
    if (!saved.conversationId || socket) return;
    var ws = socket = new WebSocket(API.replace(/^http/, 'ws') + '/ws/visitor');
    ws.onopen = function () {
      send({
        type: 'auth', token: saved.token, conversation_id: saved.conversationId,
        after: Math.max(0, lastSeq() - SYNC_OVERLAP)
      });
      pingTimer = setInterval(function () {
        send({ type: 'ping' });
        clearTimeout(pongTimer);
        pongTimer = setTimeout(function () { drop(ws); }, 10000);
      }, PING_EVERY);
    };
    ws.onmessage = function (event) { if (socket === ws) receive(JSON.parse(event.data)); };
    ws.onclose = function (event) { if (socket === ws) closed(event.code); };
  }

  // After a network loss the close event can take minutes, so do not wait for it.
  function drop(ws) { if (socket === ws) { closed(0); ws.close(); } }

  function closed(code) {
    socket = null; ready = false;
    clearInterval(pingTimer); clearTimeout(pongTimer); clearTimeout(ackTimer);
    showTyping(false);
    if (code === 4401 || code === 4404) return forgetConversation(true);
    if (code === 4403) return;
    showConnection(false);
    var delay = Math.min(500 * Math.pow(2, retries++), 10000);
    reconnectTimer = setTimeout(connect, delay / 2 + Math.random() * delay / 2);
  }

  function send(frame) {
    if (socket && socket.readyState === WebSocket.OPEN) socket.send(JSON.stringify(frame));
  }

  function receive(frame) {
    var data = frame.data;
    switch (frame.type) {
      case 'ready':
        ready = true; retries = 0; status = data.status; unread = data.unread;
        showConnection(true); render(); markRead(); flushOutbox();
        break;
      case 'messages.sync':
        data.messages.forEach(store); render();
        break;
      case 'message.created':
        var isNew = store(data);
        if (isNew && data.sender_type === 'staff') { unread++; showTyping(false); markRead(); }
        render();
        break;
      case 'message.ack':
        store(data); dequeue(data.client_id); render(); flushOutbox();
        break;
      case 'message.error':
        clearTimeout(ackTimer);
        if (data.retry) { ackTimer = setTimeout(flushOutbox, 3000); }
        else { dequeue(data.client_id); showNotice(data.message); render(); flushOutbox(); }
        break;
      case 'conversation.status':
        status = data.status; render();
        break;
      case 'typing': showTyping(data.is_typing); break;
      case 'resync': send({ type: 'sync', after: Math.max(0, lastSeq() - SYNC_OVERLAP) }); break;
      case 'pong': clearTimeout(pongTimer); break;
    }
  }

  function store(message) {
    if (messages.has(message.seq)) return false;
    messages.set(message.seq, message);
    return true;
  }

  // The outbox survives reloads. One message is in flight at a time, which keeps the order.
  // Retrying is safe: the server stores each client_id once.
  function flushOutbox() {
    clearTimeout(ackTimer);
    if (!ready || !saved.outbox.length) return;
    var next = saved.outbox[0];
    send({ type: 'message.send', client_id: next.client_id, body: next.body });
    ackTimer = setTimeout(flushOutbox, ACK_TIMEOUT);
  }
  function dequeue(clientId) {
    saved.outbox = saved.outbox.filter(function (m) { return m.client_id !== clientId; });
    save();
  }
  function markRead() {
    if (isOpen && unread) { unread = 0; send({ type: 'read' }); }
  }

  function forgetConversation(dropToken) {
    saved.conversationId = null;
    if (dropToken) saved.token = null;
    saved.outbox = []; save();
    messages.clear(); status = 'open'; unread = 0;
    if (socket) { var old = socket; socket = null; ready = false; clearInterval(pingTimer); old.close(); }
    showConnection(true);
    render();
  }

  // ---------- UI ----------
  var CSS = [
    ':host{all:initial}',
    '*{box-sizing:border-box;font-family:system-ui,sans-serif;font-size:14px;line-height:1.4}',
    '.launcher{position:fixed;right:20px;bottom:20px;height:48px;padding:0 20px;border:0;border-radius:24px;background:var(--c);color:var(--on);font-weight:600;cursor:pointer;box-shadow:0 2px 10px #0004;z-index:2147483646}',
    '.badge{background:#c62828;color:#fff;border-radius:10px;padding:1px 7px;margin-left:8px;font-size:12px}',
    '.panel{position:fixed;right:20px;bottom:80px;width:350px;max-width:calc(100vw - 40px);height:500px;max-height:calc(100vh - 100px);display:flex;flex-direction:column;background:#fff;color:#1b1f24;border-radius:10px;overflow:hidden;box-shadow:0 6px 28px #0005;z-index:2147483647}',
    '[hidden]{display:none!important}',
    '.head{background:var(--c);color:var(--on);padding:14px 16px;font-weight:600}',
    '.net{background:#fff3cd;color:#5c4400;padding:6px 16px;font-size:13px}',
    '.body{flex:1;overflow-y:auto;padding:14px 16px;display:flex;flex-direction:column;gap:8px}',
    '.msg{max-width:82%;padding:8px 11px;border-radius:10px;background:#eef0f3;white-space:pre-wrap;overflow-wrap:anywhere;align-self:flex-start}',
    '.msg.mine{align-self:flex-end;background:var(--c);color:var(--on)}.msg.waiting{opacity:.6}',
    '.who{font-size:12px;color:#57606a;margin-bottom:-4px}',
    '.typing{padding:0 16px 6px;color:#57606a;font-size:13px}',
    '.error{color:#b3261e;font-size:13px}',
    'form.pre{display:flex;flex-direction:column;gap:12px}label{display:flex;flex-direction:column;gap:4px;font-weight:600}',
    'input,select,textarea{font-weight:400;padding:8px 10px;border:1px solid #8c959f;border-radius:6px;background:#fff;color:inherit;width:100%}',
    'textarea{resize:none}.send{display:flex;gap:8px;padding:10px;border-top:1px solid #d0d7de}',
    'button.go{border:0;border-radius:6px;background:var(--c);color:var(--on);font-weight:600;padding:9px 14px;cursor:pointer}',
    'button:disabled{opacity:.6}:focus-visible{outline:2px solid #0b57d0;outline-offset:2px}'
  ].join('');

  function el(tag, props, children) {
    var node = Object.assign(document.createElement(tag), props || {});
    (children || []).forEach(function (child) { node.append(child); }); // strings become text nodes
    return node;
  }
  function textColorFor(hex) {
    var n = parseInt(hex.slice(1), 16);
    return ((n >> 16) * 299 + (n >> 8 & 255) * 587 + (n & 255) * 114) / 1000 > 150 ? '#1b1f24' : '#ffffff';
  }

  function build() {
    var host = el('div', { id: 'livechat-widget' });
    var root = host.attachShadow({ mode: 'open' });
    var sheet = new CSSStyleSheet(); // not affected by the host page's style CSP
    sheet.replaceSync(CSS);
    root.adoptedStyleSheets = [sheet];

    ui.host = host;
    ui.badge = el('span', { className: 'badge', hidden: true });
    ui.launcher = el('button', { className: 'launcher', type: 'button', onclick: toggle }, ['Chat', ui.badge]);
    ui.head = el('div', { className: 'head' });
    ui.net = el('div', { className: 'net', textContent: 'Reconnecting…', hidden: true });
    ui.body = el('div', { className: 'body' });
    ui.body.setAttribute('aria-live', 'polite');
    ui.typing = el('div', { className: 'typing', textContent: 'Typing…', hidden: true });
    ui.input = el('textarea', { rows: 2, maxLength: 4000, placeholder: 'Type a message' });
    ui.input.setAttribute('aria-label', 'Message');
    ui.input.oninput = onTyping;
    ui.input.onkeydown = function (e) {
      if (e.key === 'Enter' && !e.shiftKey && !e.isComposing) { e.preventDefault(); submitMessage(); }
    };
    ui.sendButton = el('button', { className: 'go', type: 'submit', textContent: 'Send' });
    ui.composer = el('form', { className: 'send' }, [ui.input, ui.sendButton]);
    ui.composer.onsubmit = function (e) { e.preventDefault(); submitMessage(); };
    ui.panel = el('div', { className: 'panel', hidden: true }, [ui.head, ui.net, ui.body, ui.typing, ui.composer]);
    ui.panel.setAttribute('role', 'dialog');
    ui.panel.setAttribute('aria-label', 'Chat');
    ui.panel.onkeydown = function (e) { if (e.key === 'Escape') toggle(); };
    root.append(ui.launcher, ui.panel);
    document.body.append(host);
  }

  async function toggle() {
    isOpen = !isOpen;
    ui.panel.hidden = !isOpen;
    if (!isOpen) return ui.launcher.focus();
    markRead(); render();
    if (!saved.conversationId) {
      // Read the form again so that changes made by an admin show without a page reload.
      try { await fetchConfig(); } catch (e) { return showNotice('Chat is not available right now'); }
      render();
    }
  }

  function showConnection(ok) { ui.net.hidden = ok; }
  function showTyping(on) {
    clearTimeout(showTyping.timer);
    ui.typing.hidden = !on;
    if (on) showTyping.timer = setTimeout(function () { ui.typing.hidden = true; }, 6000);
  }
  function showNotice(text) {
    ui.body.append(el('div', { className: 'error', textContent: text }));
    ui.body.scrollTop = ui.body.scrollHeight;
  }

  function render() {
    ui.host.style.setProperty('--c', config.theme_color);
    ui.host.style.setProperty('--on', textColorFor(config.theme_color));
    ui.head.textContent = config.name;
    ui.badge.textContent = unread;
    ui.badge.hidden = !unread || isOpen;
    if (!isOpen) return;
    if (saved.conversationId) renderChat(); else renderStart();
  }

  function renderStart() {
    ui.composer.hidden = !config.enabled || config.prechat_enabled;
    var children = [];
    if (!config.enabled) children.push(el('div', { textContent: 'Chat is currently closed.' }));
    else {
      children.push(el('div', { className: 'msg', textContent: config.greeting }));
      if (config.prechat_enabled) children.push(buildForm());
    }
    ui.body.replaceChildren.apply(ui.body, children);
  }

  function buildForm() {
    var inputs = {}, errors = {};
    var form = el('form', { className: 'pre', noValidate: true });
    config.fields.forEach(function (field) {
      var input;
      if (field.type === 'dropdown') {
        input = el('select', {}, [el('option', { value: '', textContent: 'Select…' })].concat(
          field.options.map(function (o) { return el('option', { value: o, textContent: o }); })));
      } else if (field.type === 'textarea') input = el('textarea', { rows: 3 });
      else input = el('input', { type: { email: 'email', phone: 'tel' }[field.type] || 'text' });
      input.required = field.required;
      inputs[field.id] = input;
      errors[field.id] = el('span', { className: 'error' });
      form.append(el('label', {}, [field.label + (field.required ? ' *' : ''), input, errors[field.id]]));
    });
    var general = el('div', { className: 'error' });
    var button = el('button', { className: 'go', type: 'submit', textContent: 'Start chat' });
    form.append(general, button);
    form.onsubmit = async function (e) {
      e.preventDefault();
      var answers = {}, valid = true;
      general.textContent = '';
      Object.keys(inputs).forEach(function (id) {
        errors[id].textContent = inputs[id].checkValidity() ? '' : inputs[id].validationMessage;
        if (errors[id].textContent) valid = false;
        if (inputs[id].value.trim()) answers[id] = inputs[id].value;
      });
      if (!valid) return;
      button.disabled = true;
      try { await startConversation(answers); render(); ui.input.focus(); }
      catch (error) { // the server has the last word on what is valid
        general.textContent = error.message;
        Object.keys(error.fields || {}).forEach(function (id) {
          if (errors[id]) errors[id].textContent = error.fields[id];
        });
      }
      button.disabled = false;
    };
    return form;
  }

  function renderChat() {
    var ended = status === 'resolved';
    ui.composer.hidden = ended;
    var nodes = [el('div', { className: 'msg', textContent: config.greeting })], lastWho = '';
    Array.from(messages.values()).sort(function (a, b) { return a.seq - b.seq; }).forEach(function (m) {
      var mine = m.sender_type === 'visitor';
      if (!mine && m.sender_name !== lastWho) nodes.push(el('div', { className: 'who', textContent: m.sender_name }));
      lastWho = mine ? '' : m.sender_name;
      nodes.push(el('div', { className: 'msg' + (mine ? ' mine' : ''), textContent: m.body }));
    });
    saved.outbox.forEach(function (m) {
      nodes.push(el('div', { className: 'msg mine waiting', textContent: m.body }));
    });
    if (ended) {
      nodes.push(el('div', { textContent: 'This chat has ended.' }));
      nodes.push(el('button', {
        className: 'go', type: 'button', textContent: 'Start a new chat',
        onclick: async function () {
          try { await fetchConfig(); } catch (e) { /* keep the form we have */ }
          forgetConversation(false);
        }
      }));
    }
    ui.body.replaceChildren.apply(ui.body, nodes);
    ui.body.scrollTop = ui.body.scrollHeight;
  }

  async function submitMessage() {
    var body = ui.input.value.trim();
    if (!body || ui.sendButton.disabled) return;
    if (!saved.conversationId) { // no pre-chat form: the first message opens the chat
      ui.sendButton.disabled = true;
      try { await startConversation({}); }
      catch (error) { showNotice(error.message); return; }
      finally { ui.sendButton.disabled = false; }
    }
    ui.input.value = '';
    saved.outbox.push({ client_id: uuid(), body: body });
    save(); render();
    setTyping(false);
    if (saved.outbox.length === 1) flushOutbox();
  }

  var typing = false, typingTimer, typingSentAt = 0;
  function setTyping(on) {
    clearTimeout(typingTimer);
    if (on) typingTimer = setTimeout(function () { setTyping(false); }, 3000);
    if (on === typing && (!on || Date.now() - typingSentAt < 3000)) return;
    typing = on; typingSentAt = Date.now();
    if (ready) send({ type: 'typing', is_typing: on });
  }
  function onTyping() { setTyping(ui.input.value.length > 0); }

  // ---------- start ----------
  async function init() {
    try { await fetchConfig(); }
    catch (error) { return console.warn('[livechat] widget not started: this origin may not be allowed'); }
    if (!config.enabled && !saved.conversationId) return;
    build(); render(); connect();
    window.addEventListener('online', function () { if (!socket) connect(); });
    window.addEventListener('offline', function () { if (socket) drop(socket); });
  }
  if (document.body) init(); else document.addEventListener('DOMContentLoaded', init);
})();
