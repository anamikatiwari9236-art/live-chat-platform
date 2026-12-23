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
  // --c is the theme colour of the inbox, --on the text colour that is readable on it.
  var CSS = [
    ':host{all:initial}',
    '*{box-sizing:border-box;min-width:0;font:400 14px/20px system-ui,"Segoe UI",sans-serif}',
    '[hidden]{display:none!important}',
    'svg{display:block;fill:none;stroke:currentColor;stroke-width:1.7;stroke-linecap:round;stroke-linejoin:round}',
    'button{font-weight:500;border:0;cursor:pointer}button:disabled{opacity:.6;cursor:default}:focus-visible{outline:2px solid var(--c);outline-offset:2px}',
    '.launcher{position:fixed;right:20px;bottom:20px;width:56px;height:56px;display:grid;place-items:center;border-radius:18px 18px 4px 18px;background:var(--c);color:var(--on);box-shadow:0 4px 8px #0f1f231a,0 8px 24px #0f1f2333;z-index:2147483646}',
    '.launcher:hover,.go:hover:not(:disabled){filter:brightness(.92)}',
    '.badge{position:absolute;top:-6px;right:-6px;min-width:22px;padding:0 6px;border:2px solid #fff;border-radius:12px;background:#b3261e;color:#fff;font-size:12px;line-height:18px;font-weight:600;text-align:center}',
    '.panel{position:fixed;right:20px;bottom:88px;width:372px;max-width:calc(100vw - 40px);height:580px;max-height:calc(100vh - 108px);display:flex;flex-direction:column;overflow:hidden;border-radius:16px;background:#fff;color:#161d1f;box-shadow:0 4px 8px #0f1f231a,0 12px 32px #0f1f2333;z-index:2147483647}',
    '.head{display:flex;align-items:center;gap:12px;padding:14px 8px 14px 16px;background:var(--c);color:var(--on)}',
    '.initials{flex:none;width:36px;height:36px;display:grid;place-items:center;border-radius:50%;background:#fff;color:#161d1f;font-size:13px;font-weight:600}',
    '.names{flex:1}.names *{display:block;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}.title{font-weight:600}.sub{font-size:12px;line-height:16px}',
    '.close{width:40px;height:40px;display:grid;place-items:center;border-radius:8px;background:none;color:inherit}.close:hover{background:#0000001f}.close:focus-visible{outline-color:currentColor;outline-offset:-4px}',
    '.net{padding:7px 16px;background:#ffeac2;color:#775000;font-size:13px;line-height:18px}',
    '.body{flex:1;display:flex;flex-direction:column;gap:4px;padding:14px;overflow-y:auto;background:#f5f8f8}',
    '.msg{max-width:82%;align-self:flex-start;padding:9px 13px;border:1px solid #d6dfe1;border-radius:14px 14px 14px 4px;background:#fff;white-space:pre-wrap;overflow-wrap:anywhere}',
    '.msg.mine{align-self:flex-end;border-color:var(--c);border-radius:14px 14px 4px 14px;background:var(--c);color:var(--on)}.msg.waiting{opacity:.6}',
    '.who{margin:10px 2px 0;font-size:12px;line-height:16px;color:#49565a}.who.right{align-self:flex-end}',
    '.typing{padding:4px 16px 8px;background:#f5f8f8;color:#49565a;font-size:13px}.info{margin:12px 0;text-align:center;color:#49565a}',
    '.error{color:#b3261e;font-size:13px;line-height:18px;font-weight:400}',
    'form.pre{display:flex;flex-direction:column;gap:14px;margin-top:10px}label{display:flex;flex-direction:column;gap:6px;font-size:13px;font-weight:500}',
    'input,select,textarea{width:100%;min-height:40px;padding:9px 12px;border:1px solid #6f7d81;border-radius:8px;background:#fff;color:inherit}.bad{border-color:#b3261e;box-shadow:inset 0 0 0 1px #b3261e}',
    'textarea{display:block;resize:none}.send{display:flex;align-items:flex-end;gap:8px;padding:10px;border-top:1px solid #d6dfe1}.send textarea{max-height:120px;field-sizing:content}',
    '.go{flex:none;min-height:40px;padding:0 16px;border-radius:8px;background:var(--c);color:var(--on)}.send .go{width:40px;padding:0;display:grid;place-items:center}',
    '@media(max-width:480px){.panel{inset:0;width:auto;max-width:none;height:auto;max-height:none;border-radius:0}input,select,textarea{font-size:16px}}'
  ].join('');
  var ICONS = {
    chat: 'M4 5h16v11H10l-6 4V5ZM8.5 9.5h7M8.5 12.5h4',
    close: 'M6 6l12 12M18 6L6 18',
    send: 'M4 12L20.5 4 15 20l-3.5-6.5L4 12ZM11.5 13.5L20.5 4'
  };
  function icon(name, size) {
    var svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
    var path = document.createElementNS('http://www.w3.org/2000/svg', 'path');
    svg.setAttribute('viewBox', '0 0 24 24'); svg.setAttribute('width', size); svg.setAttribute('height', size);
    svg.setAttribute('aria-hidden', 'true'); path.setAttribute('d', ICONS[name]); svg.append(path);
    return svg;
  }

  function el(tag, props, children) {
    var node = Object.assign(document.createElement(tag), props || {});
    (children || []).forEach(function (child) { node.append(child); }); // strings become text nodes
    return node;
  }
  function textColorFor(hex) {
    var n = parseInt(hex.slice(1), 16);
    return ((n >> 16) * 299 + (n >> 8 & 255) * 587 + (n & 255) * 114) / 1000 > 150 ? '#161d1f' : '#ffffff';
  }

  function build() {
    var host = el('div', { id: 'livechat-widget' });
    var root = host.attachShadow({ mode: 'open' });
    var sheet = new CSSStyleSheet(); // not affected by the host page's style CSP
    sheet.replaceSync(CSS);
    root.adoptedStyleSheets = [sheet];

    ui.host = host;
    ui.badge = el('span', { className: 'badge', hidden: true });
    ui.launcher = el('button', { className: 'launcher', type: 'button', onclick: toggle }, [icon('chat', 26), ui.badge]);
    ui.initials = el('span', { className: 'initials' });
    ui.initials.setAttribute('aria-hidden', 'true');
    ui.title = el('span', { className: 'title' });
    ui.sub = el('span', { className: 'sub' });
    ui.close = el('button', { className: 'close', type: 'button', onclick: toggle }, [icon('close', 20)]);
    ui.close.setAttribute('aria-label', 'Close');
    ui.head = el('div', { className: 'head' }, [ui.initials, el('span', { className: 'names' }, [ui.title, ui.sub]), ui.close]);
    ui.net = el('div', { className: 'net', textContent: 'Connection lost. Messages are sent when it is back.', hidden: true });
    ui.body = el('div', { className: 'body' });
    ui.body.setAttribute('aria-live', 'polite');
    ui.typing = el('div', { className: 'typing', textContent: 'Typing…', hidden: true });
    ui.input = el('textarea', { rows: 1, maxLength: 4000, placeholder: 'Type a message' });
    ui.input.setAttribute('aria-label', 'Message');
    ui.input.oninput = onTyping;
    ui.input.onkeydown = function (e) {
      if (e.key === 'Enter' && !e.shiftKey && !e.isComposing) { e.preventDefault(); submitMessage(); }
    };
    ui.sendButton = el('button', { className: 'go', type: 'submit' }, [icon('send', 20)]);
    ui.sendButton.setAttribute('aria-label', 'Send');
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
    render();
    if (!isOpen) return ui.launcher.focus();
    ui.close.focus();
    markRead();
    if (!saved.conversationId) {
      // Read the form again so that changes made by an admin show without a page reload.
      try { await fetchConfig(); } catch (e) { return showNotice('Chat is not available right now'); }
      render();
    }
  }

  function showConnection(ok) {
    ui.net.hidden = ok;
    ui.sub.textContent = ok ? 'Chat with our team' : 'Reconnecting…';
  }
  function showTyping(on) {
    clearTimeout(showTyping.timer);
    ui.typing.hidden = !on;
    if (on) showTyping.timer = setTimeout(function () { ui.typing.hidden = true; }, 6000);
  }
  function showNotice(text) {
    ui.body.append(el('div', { className: 'info error', textContent: text }));
    ui.body.scrollTop = ui.body.scrollHeight;
  }

  function render() {
    ui.host.style.setProperty('--c', config.theme_color);
    ui.host.style.setProperty('--on', textColorFor(config.theme_color));
    ui.title.textContent = config.name;
    ui.initials.textContent = config.name.split(/\s+/).slice(0, 2).map(function (w) { return Array.from(w)[0] || ''; }).join('').toUpperCase();
    if (!ui.sub.textContent) showConnection(true);
    ui.badge.textContent = unread;
    ui.badge.hidden = !unread || isOpen;
    ui.launcher.setAttribute('aria-label', isOpen ? 'Hide chat' : unread ? 'Chat, unread messages: ' + unread : 'Chat');
    ui.launcher.replaceChildren(icon(isOpen ? 'close' : 'chat', 26), ui.badge);
    if (!isOpen) return;
    if (saved.conversationId) renderChat(); else renderStart();
  }

  function renderStart() {
    ui.composer.hidden = !config.enabled || config.prechat_enabled;
    var children = [];
    if (!config.enabled) children.push(el('div', { className: 'info', textContent: 'Chat is currently closed.' }));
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
    function showError(id, text) {
      errors[id].textContent = text;
      inputs[id].classList.toggle('bad', Boolean(text));
      inputs[id].setAttribute('aria-invalid', String(Boolean(text)));
    }
    var general = el('div', { className: 'error' });
    var button = el('button', { className: 'go', type: 'submit', textContent: 'Start chat' });
    form.append(general, button);
    form.onsubmit = async function (e) {
      e.preventDefault();
      var answers = {}, valid = true;
      general.textContent = '';
      Object.keys(inputs).forEach(function (id) {
        showError(id, inputs[id].checkValidity() ? '' : inputs[id].validationMessage);
        if (errors[id].textContent) { if (valid) inputs[id].focus(); valid = false; }
        if (inputs[id].value.trim()) answers[id] = inputs[id].value;
      });
      if (!valid) return;
      button.disabled = true; button.textContent = 'Starting…';
      try { await startConversation(answers); render(); ui.input.focus(); }
      catch (error) { // the server has the last word on what is valid
        general.textContent = error.message;
        Object.keys(error.fields || {}).forEach(function (id) {
          if (errors[id]) showError(id, error.fields[id]);
        });
      }
      button.disabled = false; button.textContent = 'Start chat';
    };
    return form;
  }

  // Messages by one person within 5 minutes share one heading.
  function sameGroup(a, b) {
    return a && a.sender_type === b.sender_type && a.sender_name === b.sender_name &&
      new Date(b.created_at) - new Date(a.created_at) < 300000;
  }

  function renderChat() {
    var ended = status === 'resolved';
    ui.composer.hidden = ended;
    var nodes = config.greeting ? [el('div', { className: 'msg', textContent: config.greeting })] : [];
    var previous = null;
    if (!messages.size && !ready && !saved.outbox.length) nodes.push(el('div', { className: 'info', textContent: 'Loading messages…' }));
    Array.from(messages.values()).sort(function (a, b) { return a.seq - b.seq; }).forEach(function (m) {
      var mine = m.sender_type === 'visitor';
      if (!sameGroup(previous, m)) {
        var time = new Date(m.created_at).toLocaleTimeString([], { hour: 'numeric', minute: '2-digit' });
        nodes.push(el('div', { className: 'who' + (mine ? ' right' : ''), textContent: mine ? time : m.sender_name + ' · ' + time }));
      }
      previous = m;
      nodes.push(el('div', { className: 'msg' + (mine ? ' mine' : ''), textContent: m.body }));
    });
    saved.outbox.forEach(function (m) {
      nodes.push(el('div', { className: 'msg mine waiting', textContent: m.body }));
    });
    if (saved.outbox.length && !ready) nodes.push(el('div', { className: 'who right', textContent: 'Waiting to send' }));
    if (ended) {
      nodes.push(el('div', { className: 'info', textContent: 'This chat has ended.' }));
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
