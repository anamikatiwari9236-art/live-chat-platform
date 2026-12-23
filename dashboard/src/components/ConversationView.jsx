import { useEffect, useRef, useState } from 'react';
import { api, newId } from '../api.js';
import { useSocket, useSocketEvent } from '../socket.jsx';
import TransferForm from './TransferForm.jsx';

const PAGE = 200;
const time = (value) => new Date(value).toLocaleString([], { dateStyle: 'short', timeStyle: 'short' });

export default function ConversationView({ id, user }) {
  const { connected, epoch, send } = useSocket();
  const [conversation, setConversation] = useState(null);
  const [rows, setRows] = useState(new Map()); // seq -> timeline row; the key removes duplicates
  const [typing, setTyping] = useState(false);
  const [error, setError] = useState('');
  const lastSeq = useRef(0); // highest seq up to which nothing is missing
  const bottom = useRef(null);
  const typingTimer = useRef(null);

  function addRows(newRows) {
    setRows((old) => {
      const next = new Map(old);
      newRows.forEach((row) => next.set(row.seq, row));
      while (next.has(lastSeq.current + 1)) lastSeq.current += 1;
      return next;
    });
  }

  async function loadMissing() {
    let after = lastSeq.current;
    for (;;) {
      const page = await api('GET', `/conversations/${id}/messages?after=${after}`);
      addRows(page);
      if (page.length < PAGE) return;
      after = page.at(-1).seq;
    }
  }

  const markRead = () => {
    if (!document.hidden) api('POST', `/conversations/${id}/read`).catch(() => {});
  };

  // Runs on opening and after every reconnect. Subscribe first, so nothing falls in between.
  useEffect(() => {
    if (connected) send('subscribe', { conversation_id: id });
    Promise.all([api('GET', `/conversations/${id}`).then(setConversation), loadMissing()])
      .then(() => { setError(''); markRead(); }, (e) => setError(e.message));
  }, [epoch, connected]);
  useEffect(() => () => send('unsubscribe', { conversation_id: id }), []);

  useSocketEvent((type, data) => {
    if (type === 'conversation.updated' && data.id === id) setConversation((old) => old && { ...old, ...data });
    if (type === 'typing' && data.conversation_id === id && !data.name) {
      clearTimeout(typingTimer.current);
      setTyping(data.is_typing);
      typingTimer.current = setTimeout(() => setTyping(false), 6000);
    }
    if (type === 'message.created' && data.conversation_id === id) {
      if (data.seq > lastSeq.current + 1) loadMissing().catch(() => {}); // a gap: ask the server
      addRows([data]);
      if (data.sender_type === 'visitor') { setTyping(false); markRead(); }
    }
  });

  useEffect(() => { bottom.current?.scrollIntoView({ block: 'nearest' }); }, [rows]);

  async function run(action) {
    try { setConversation({ ...conversation, ...(await action()) }); setError(''); return true; }
    catch (e) { setError(e.message); return false; }
  }
  const setStatus = (status) => run(() => api('PUT', `/conversations/${id}/status`, { status }));
  const transfer = (target_id, note) => run(() => api('POST', `/conversations/${id}/transfer`, { target_id, note }));

  if (!conversation) return <p className={error ? 'notice error' : 'notice'}>{error || 'Loading…'}</p>;
  const timeline = [...rows.values()].sort((a, b) => a.seq - b.seq);

  return (
    <>
      <section className="conversation">
        <div className="toolbar">
          <strong>{conversation.visitor_name}</strong>
          <span className="tag">{conversation.status}</span>
          <span className="spacer" />
          {conversation.status === 'open' && <button onClick={() => setStatus('pending')}>Mark pending</button>}
          {conversation.status === 'pending' && <button onClick={() => setStatus('open')}>Mark open</button>}
          {conversation.status === 'resolved'
            ? <button className="primary" onClick={() => setStatus('open')}>Reopen</button>
            : <button className="primary" onClick={() => setStatus('resolved')}>Resolve</button>}
        </div>
        {error && <p className="error" role="alert">{error}</p>}
        <div className="timeline">
          {timeline.map((row) => <TimelineRow key={row.seq} row={row} />)}
          <div ref={bottom} />
        </div>
        <div className="typing">{typing && `${conversation.visitor_name} is typing…`}</div>
        <Composer id={id} resolved={conversation.status === 'resolved'} onSent={(row) => addRows([row])} />
      </section>
      <aside className="details">
        <h2>Assigned to</h2>
        <p>{conversation.assignee ? `${conversation.assignee.name} (${conversation.assignee.role})` : 'Nobody yet'}</p>
        {conversation.status !== 'resolved' && (
          <TransferForm key={conversation.assignee?.id} conversation={conversation} user={user} onTransfer={transfer} />
        )}
        <h2>Pre-chat answers</h2>
        {conversation.prechat_answers.length === 0 && <p>None collected.</p>}
        <dl>
          {conversation.prechat_answers.map((a, i) => (
            <div key={i}><dt>{a.label}</dt><dd>{a.value}</dd></div>
          ))}
        </dl>
        <h2>Visitor</h2>
        <dl>
          <div><dt>Inbox</dt><dd>{conversation.inbox.name}</dd></div>
          <div><dt>Started</dt><dd>{time(conversation.created_at)}</dd></div>
          <div><dt>Page</dt><dd>{conversation.visitor.page_url || 'Unknown'}</dd></div>
          <div><dt>IP address</dt><dd>{conversation.visitor.ip}</dd></div>
          <div><dt>Browser</dt><dd>{conversation.visitor.user_agent || 'Unknown'}</dd></div>
        </dl>
      </aside>
    </>
  );
}

// React escapes text, so markup in a message is shown literally.
function TimelineRow({ row }) {
  if (row.kind === 'event') return <div className="event">{row.body} · {time(row.created_at)}</div>;
  return (
    <div className={`message ${row.kind === 'note' ? 'note' : row.sender_type}`}>
      <small>{row.sender_name}{row.kind === 'note' && ' (internal note)'} · {time(row.created_at)}</small>
      <p>{row.body}</p>
    </div>
  );
}

function Composer({ id, resolved, onSent }) {
  const { send } = useSocket();
  const [text, setText] = useState('');
  const [kind, setKind] = useState('message');
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const attempt = useRef(null); // keeps the client_id, so sending the same text again is safe
  const typingAt = useRef(0);

  function onChange(event) {
    setText(event.target.value);
    if (kind === 'message' && Date.now() - typingAt.current > 3000) {
      typingAt.current = Date.now();
      send('typing', { conversation_id: id, is_typing: true });
    }
  }

  async function submit(event) {
    event?.preventDefault();
    const body = text.trim();
    if (!body || busy) return;
    if (attempt.current?.body !== body || attempt.current?.kind !== kind) {
      attempt.current = { client_id: newId(), body, kind };
    }
    setBusy(true);
    try {
      onSent(await api('POST', `/conversations/${id}/messages`, attempt.current));
      attempt.current = null;
      setText(''); setError('');
      if (typingAt.current) send('typing', { conversation_id: id, is_typing: false });
      typingAt.current = 0;
    } catch (e) {
      setError(`Not sent: ${e.message}`);
    }
    setBusy(false);
  }

  const blocked = resolved && kind === 'message';
  return (
    <form className={`composer ${kind}`} onSubmit={submit}>
      <div className="tabs">
        <button type="button" aria-pressed={kind === 'message'} onClick={() => setKind('message')}>Reply</button>
        <button type="button" aria-pressed={kind === 'note'} onClick={() => setKind('note')}>Internal note</button>
      </div>
      {error && <p className="error" role="alert">{error}</p>}
      <div className="row">
        <textarea
          aria-label={kind === 'note' ? 'Internal note' : 'Reply'} rows={3} maxLength={4000} value={text}
          onChange={onChange} disabled={blocked}
          placeholder={blocked ? 'Reopen the conversation to reply' : 'Enter to send, Shift+Enter for a new line'}
          onKeyDown={(e) => { if (e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing) { e.preventDefault(); submit(); } }}
        />
        <button className="primary" disabled={blocked || busy || !text.trim()}>
          {kind === 'note' ? 'Add note' : 'Send'}
        </button>
      </div>
    </form>
  );
}
