import { Fragment, useEffect, useRef, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { api, newId } from '../api.js';
import { browserName, capital, clock, day, fullTime } from '../format.js';
import { useSocket, useSocketEvent } from '../socket.jsx';
import TransferForm from './TransferForm.jsx';
import { Avatar, Empty, Icon, IconButton, Loading, StatusPill, Tabs, useToast } from './ui.jsx';

const PAGE = 200;
const GROUP_MS = 5 * 60 * 1000; // messages by one person within 5 minutes share one heading

export default function ConversationView({ id, user }) {
  const { connected, epoch, send } = useSocket();
  const navigate = useNavigate();
  const toast = useToast();
  const [conversation, setConversation] = useState(null);
  const [rows, setRows] = useState(new Map()); // seq -> timeline row; the key removes duplicates
  const [typing, setTyping] = useState(false);
  const [showDetails, setShowDetails] = useState(false); // on narrow screens the details are an overlay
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

  useEffect(() => { bottom.current?.scrollIntoView({ block: 'nearest' }); }, [rows, Boolean(conversation)]); // also when the page appears after the messages

  async function run(action, done) {
    try {
      const changed = await action();
      setConversation((old) => ({ ...old, ...changed }));
      toast(done);
      return true;
    } catch (e) { toast(e.message, 'error'); return false; }
  }
  const setStatus = (status) => run(() => api('PUT', `/conversations/${id}/status`, { status }), `Conversation marked as ${status}`);
  const transfer = (target_id, note) => run(() => api('POST', `/conversations/${id}/transfer`, { target_id, note }), 'Conversation assigned');

  const back = <IconButton icon="back" label="Back to the list" className="only-phone" onClick={() => navigate('/conversations')} />;
  if (!conversation) {
    return <section className="conversation">{back}{error ? <Empty icon="info" title="Cannot open this conversation">{error}</Empty> : <Loading />}</section>;
  }
  const { assignee, visitor, status, visitor_name: name } = conversation;
  const timeline = [...rows.values()].sort((a, b) => a.seq - b.seq);

  return (
    <>
      <section className="conversation">
        <div className="conversation-head">
          {back}
          <Avatar name={name} />
          <div className="conversation-title">
            <h2>{name}</h2>
            <small>{!assignee ? 'Unassigned' : assignee.id === user.id ? 'With you' : `With ${assignee.name}`}</small>
          </div>
          {status !== 'open' && <StatusPill status={status} />}
          {status === 'open' && <button className="only-wide" onClick={() => setStatus('pending')}>Mark pending</button>}
          {status === 'pending' && <button className="only-wide" onClick={() => setStatus('open')}>Mark open</button>}
          {status === 'resolved'
            ? <button className="primary" onClick={() => setStatus('open')}>Reopen</button>
            : <button className="primary" onClick={() => setStatus('resolved')}><Icon name="check" />Resolve</button>}
          <IconButton icon="info" label="Details" className="only-narrow" onClick={() => setShowDetails(true)} />
        </div>
        {error && <div className="banner error" role="alert">{error}</div>}
        <div className="timeline" role="log" aria-label="Messages" tabIndex={0}>
          {timeline.map((row, i) => <TimelineRow key={row.seq} row={row} previous={timeline[i - 1]} />)}
          <div ref={bottom} />
        </div>
        <div className="typing">{typing && `${name} is typing…`}</div>
        <Composer id={id} resolved={status === 'resolved'} onSent={(row) => addRows([row])} />
      </section>
      <aside className={showDetails ? 'details shown' : 'details'}>
        <IconButton icon="close" label="Close details" className="only-narrow close-details" onClick={() => setShowDetails(false)} />
        <div className="visitor-card">
          <Avatar name={name} size="large" />
          <h2>{name}</h2>
          {conversation.visitor_email && <a href={`mailto:${conversation.visitor_email}`}>{conversation.visitor_email}</a>}
          <div><StatusPill status={status} /><span className="pill">{conversation.inbox.name}</span></div>
        </div>
        {status !== 'resolved' && (
          <section className="only-narrow">
            <button onClick={() => setStatus(status === 'open' ? 'pending' : 'open')}>{status === 'open' ? 'Mark pending' : 'Mark open'}</button>
          </section>
        )}
        <section>
          <h3>Assignment</h3>
          {assignee
            ? <p className="person"><Avatar name={assignee.name} /><span><strong>{assignee.name}</strong><small>{capital(assignee.role)}</small></span></p>
            : <p className="muted">Nobody yet. The next free agent gets this chat.</p>}
          {status !== 'resolved' && <TransferForm key={assignee?.id} conversation={conversation} user={user} onTransfer={transfer} />}
        </section>
        <section>
          <h3>Pre-chat answers</h3>
          {conversation.prechat_answers.length === 0 && <p className="muted">None collected.</p>}
          <dl>{conversation.prechat_answers.map((a, i) => <div key={i}><dt>{a.label}</dt><dd>{a.value}</dd></div>)}</dl>
        </section>
        <section>
          <h3>About this visit</h3>
          <dl>
            <div><dt>Started</dt><dd>{fullTime(conversation.created_at)}</dd></div>
            <div><dt>Page</dt><dd>{visitor.page_url || 'Unknown'}</dd></div>
            <div><dt>Browser</dt><dd title={visitor.user_agent}>{browserName(visitor.user_agent)}</dd></div>
            <div><dt>IP address</dt><dd>{visitor.ip}</dd></div>
          </dl>
        </section>
      </aside>
    </>
  );
}

// React escapes text, so markup in a message is shown literally.
function TimelineRow({ row, previous }) {
  const newDay = !previous || day(previous.created_at) !== day(row.created_at);
  const grouped = !newDay && previous.kind === row.kind && previous.sender_id === row.sender_id
    && previous.sender_type === row.sender_type && new Date(row.created_at) - new Date(previous.created_at) < GROUP_MS;
  return (
    <Fragment>
      {newDay && <div className="day">{day(row.created_at)}</div>}
      {row.kind === 'event'
        ? <div className="event" title={fullTime(row.created_at)}>{row.body} · {clock(row.created_at)}</div>
        : (
          <div className={`message ${row.kind === 'note' ? 'note' : row.sender_type}`}>
            {!grouped && (
              <small>{row.kind === 'note' && <Icon name="lock" size={14} />}{row.sender_name} · {clock(row.created_at)}{row.kind === 'note' && ' · Internal note'}</small>
            )}
            <p title={fullTime(row.created_at)}>{row.body}</p>
          </div>
        )}
    </Fragment>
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
    <form className={kind === 'note' ? 'composer internal' : 'composer'} onSubmit={submit}>
      <div className="composer-head">
        <Tabs items={{ message: 'Reply', note: 'Internal note' }} value={kind} onChange={setKind} />
        <small className="only-wide">{kind === 'note' ? 'Never shown to the visitor' : 'Enter to send'}</small>
      </div>
      {error && <p className="error" role="alert">{error}</p>}
      <div className="composer-row">
        <textarea
          aria-label={kind === 'note' ? 'Internal note' : 'Reply'} rows={1} maxLength={4000} value={text}
          onChange={onChange} disabled={blocked}
          placeholder={blocked ? 'Reopen the conversation to reply' : kind === 'note' ? 'Only your team can see this' : 'Write a reply'}
          onKeyDown={(e) => { if (e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing) { e.preventDefault(); submit(); } }}
        />
        <button className="primary" disabled={blocked || busy || !text.trim()}>
          <Icon name={kind === 'note' ? 'lock' : 'send'} />{kind === 'note' ? 'Add note' : 'Send'}
        </button>
      </div>
    </form>
  );
}
