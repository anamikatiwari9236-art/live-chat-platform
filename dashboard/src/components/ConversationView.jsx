import { useEffect, useRef, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { api } from '../api.js';
import { useAction, useVisible } from '../hooks.js';
import { useSocket, useSocketEvent } from '../socket.jsx';
import Composer from './Composer.jsx';
import { Menu, useToast } from './overlays.jsx';
import Timeline from './Timeline.jsx';
import TransferDialog from './TransferDialog.jsx';
import { Avatar, Empty, Icon, IconButton, Loading, StatusPill } from './ui.jsx';
import VisitorDetails from './VisitorDetails.jsx';

const PAGE = 200;

export default function ConversationView({ id, user, back }) {
  const { connected, epoch, send } = useSocket();
  const navigate = useNavigate();
  const toast = useToast();
  const visible = useVisible();
  const { busy, run } = useAction();
  const [conversation, setConversation] = useState(null);
  const [rows, setRows] = useState(new Map()); // seq -> timeline row; the key removes duplicates
  const [firstNew, setFirstNew] = useState(null); // seq of the message under the "New messages" line
  const [typing, setTyping] = useState(''); // name of the person typing
  const [showDetails, setShowDetails] = useState(false); // on narrow screens the details are an overlay
  const [transferring, setTransferring] = useState(false);
  const [error, setError] = useState('');
  const lastSeq = useRef(0); // highest seq up to which nothing is missing
  const readSeq = useRef(0); // highest seq the server knows we have read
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
    const added = [];
    for (let after = lastSeq.current; ;) {
      const page = await api('GET', `/conversations/${id}/messages?after=${after}`);
      added.push(...page);
      if (page.length < PAGE) break;
      after = page.at(-1).seq;
    }
    addRows(added);
    return added;
  }

  // Runs on opening and after every reconnect. Subscribe first, so nothing falls in between.
  useEffect(() => {
    if (connected) send('subscribe', { conversation_id: id });
    const isFirst = !conversation;
    Promise.all([api('GET', `/conversations/${id}`), loadMissing()]).then(([loaded, added]) => {
      const unread = added.filter((row) => row.sender_type === 'visitor').slice(-loaded.unread_staff);
      // After a page reload this runs twice. The second time nothing is added, so the line stays.
      if (isFirst && loaded.unread_staff > 0 && unread.length) setFirstNew(unread[0].seq);
      if (!loaded.unread_staff) readSeq.current = lastSeq.current; // nothing to report
      setConversation(loaded);
      setError('');
    }, (e) => {
      setError(e.message);
      if (e.status === 403 || e.status === 404) setConversation(null); // our access was removed
    });
  }, [epoch, connected]);
  useEffect(() => () => { send('unsubscribe', { conversation_id: id }); clearTimeout(typingTimer.current); }, []);

  // Read means: on the screen, in a tab that is on the screen. This also runs on coming back to the tab.
  useEffect(() => {
    const hasUnread = [...rows.values()].some((row) => row.sender_type === 'visitor' && row.seq > readSeq.current);
    if (!visible || !conversation || !hasUnread) return;
    const before = readSeq.current;
    readSeq.current = lastSeq.current;
    api('POST', `/conversations/${id}/read`, { seq: lastSeq.current }).catch(() => { readSeq.current = before; });
  }, [visible, rows, Boolean(conversation)]);

  function showTyping(name) {
    clearTimeout(typingTimer.current);
    setTyping(name);
    if (name) typingTimer.current = setTimeout(() => setTyping(''), 6000);
  }

  useSocketEvent((type, data) => {
    if (type === 'conversation.updated' && data.id === id) setConversation((old) => old && { ...old, ...data });
    if (type === 'typing' && data.conversation_id === id && data.name !== user.name) {
      showTyping(data.is_typing ? data.name || 'visitor' : '');
    }
    if (type === 'message.created' && data.conversation_id === id) {
      if (data.seq > lastSeq.current + 1) loadMissing().catch(() => {}); // a gap: ask the server
      if (data.sender_type === 'visitor' && !visible && !(firstNew > readSeq.current)) setFirstNew(data.seq);
      if (data.kind === 'message') showTyping('');
      addRows([data]);
    }
  });

  const change = (request, done) => run(async () => {
    try {
      const changed = await request();
      setConversation((old) => ({ ...old, ...changed }));
      toast(done);
    } catch (e) { toast(e.message, { error: true }); }
  });

  const backButton = <IconButton icon="back" label="Back to the list" className="only-phone" onClick={() => navigate(back)} />;
  if (!conversation) {
    return (
      <>
        <section className="conversation">
          <div className="conversation-head">{backButton}</div>
          {error ? <Empty icon="info" title="Cannot open this chat">{error}</Empty> : <Loading />}
        </section>
        {/* Keeps the place of the details, so that the chat does not jump when it appears. */}
        {!error && <div className="details" aria-hidden="true"><div className="details-head" /></div>}
      </>
    );
  }

  const { assignee, status, visitor_name: name, visitor_email: email } = conversation;
  const setStatus = (next, done) => change(() => api('PUT', `/conversations/${id}/status`, { status: next }), done);
  const resolve = () => setStatus('resolved', email && user.sends_transcripts ? `Chat resolved. The transcript goes to ${email}` : 'Chat resolved');
  const isResolved = status === 'resolved';
  const pending = status === 'pending'
    ? { label: 'Mark open', icon: 'chat', onSelect: () => setStatus('open', 'Chat is open again') }
    : { label: 'Mark pending', icon: 'clock', onSelect: () => setStatus('pending', 'Chat is pending. It no longer counts towards the chat limit') };
  const transfer = { label: assignee ? 'Transfer' : 'Assign', icon: 'transfer', onSelect: () => setTransferring(true) };
  const actions = isResolved ? [] : [transfer, pending];
  const assignToMe = () => change(
    () => api('POST', `/conversations/${id}/transfer`, { target_id: user.id, note: '' }), 'The chat is now yours',
  );

  return (
    <>
      <section className="conversation" aria-label={`Chat with ${name}`}>
        <div className="conversation-head">
          {backButton}
          <Avatar name={name} />
          <div className="conversation-title">
            <h2>{name}</h2>
            <small>{!assignee ? 'Unassigned' : assignee.id === user.id ? 'Assigned to you' : `Assigned to ${assignee.name}`}</small>
          </div>
          {status !== 'open' && <StatusPill status={status} />}
          {!isResolved && <button className="only-wide" disabled={busy} onClick={pending.onSelect}><Icon name={pending.icon} />{pending.label}</button>}
          {isResolved
            ? <button className="primary" disabled={busy} onClick={() => setStatus('open', 'Chat reopened')}>Reopen</button>
            : <button className="primary" disabled={busy} onClick={resolve}><Icon name="check" />Resolve</button>}
          <Menu label="More" className="icon-button only-narrow" items={[
            ...actions, { label: 'Visitor details', icon: 'info', onSelect: () => setShowDetails(true) },
          ]}><Icon name="more" /></Menu>
        </div>
        {error && <div className="banner failed" role="alert">{error}</div>}
        {!assignee && !isResolved && (
          <div className="banner">
            <span>Nobody is answering this chat yet.</span>
            <button className="primary" disabled={busy} onClick={assignToMe}>Assign to me</button>
          </div>
        )}
        <Timeline rows={rows} visitorName={name} firstNew={firstNew} typing={typing === 'visitor' ? name : typing} />
        <Composer id={id} limit={user.max_message_length} resolved={isResolved} onSent={(row) => { setFirstNew(null); addRows([row]); }} />
      </section>
      <VisitorDetails conversation={conversation} shown={showDetails} onClose={() => setShowDetails(false)}>
        {!isResolved && (
          <div className="details-actions">
            {assignee && assignee.id !== user.id && <button className="tonal" disabled={busy} onClick={assignToMe}>Take over</button>}
            <button disabled={busy} onClick={transfer.onSelect}>{transfer.label}</button>
          </div>
        )}
      </VisitorDetails>
      {transferring && (
        <TransferDialog conversation={conversation} user={user} onClose={() => setTransferring(false)}
          onDone={(changed) => { setConversation((old) => ({ ...old, ...changed })); setTransferring(false); }} />
      )}
    </>
  );
}
