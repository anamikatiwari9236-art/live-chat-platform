import { useEffect, useRef, useState } from 'react';
import { Link, useParams, useSearchParams } from 'react-router-dom';
import { api } from '../api.js';
import ConversationView from '../components/ConversationView.jsx';
import Illustration from '../components/Illustration.jsx';
import { Select, useToast } from '../components/overlays.jsx';
import { Avatar, Empty, Icon, Loading, StatusPill, Tabs, Unread } from '../components/ui.jsx';
import { ago } from '../format.js';
import { usePoll, useReload, useVisible } from '../hooks.js';
import { useSocket, useSocketEvent } from '../socket.jsx';

const VIEWS = { mine: 'Mine', unassigned: 'Unassigned', all: 'All' };
const STATUSES = [
  { value: 'open', label: 'Open' }, { value: 'pending', label: 'Pending' },
  { value: 'resolved', label: 'Resolved' }, { value: 'any', label: 'Any status' },
];
const EMPTY = {
  mine: ['No chats assigned to you', 'New chats arrive here while you are online.'],
  unassigned: ['Nobody is waiting', 'Chats without an agent appear here.'],
  all: ['No open chats', 'New chats from your websites appear here.'],
};
const PAGE = 50;

export default function Conversations({ user, pendingUnread }) {
  const { id } = useParams();
  const { epoch } = useSocket();
  const visible = useVisible();
  const toast = useToast();
  const [params, setParams] = useSearchParams(); // the filters are in the address, so a refresh keeps them
  const usual = { view: user.role === 'admin' ? 'all' : 'mine', status: 'open', inbox: '' };
  const view = VIEWS[params.get('view')] ? params.get('view') : usual.view;
  const status = params.get('status') || usual.status;
  const inbox = params.get('inbox') || usual.inbox;
  const [limit, setLimit] = useState(PAGE);
  const [inboxes, setInboxes] = useState([]);
  const [result, setResult] = useState(null); // { filters, items }
  const [error, setError] = useState('');
  const asked = useRef(0);
  const shown = useRef(0);

  function change(name, value) {
    const next = new URLSearchParams(params);
    if (value === usual[name]) next.delete(name); else next.set(name, value);
    setParams(next, { replace: true });
    setLimit(PAGE);
  }

  // The list always comes from the server, so filters, order and unread counts cannot drift.
  const query = new URLSearchParams({ view, limit });
  if (inbox) query.set('inbox_id', inbox);
  if (status !== 'any') query.set('status', status);
  const filters = `${view} ${inbox} ${status}`;
  async function load() {
    const number = ++asked.current;
    try {
      const items = await api('GET', `/conversations?${query}`);
      if (number < shown.current) return; // a newer answer was faster
      shown.current = number;
      setResult({ filters, items });
      setError('');
    } catch (e) {
      if (e.status !== 403 || !inbox) return setError(e.message);
      change('inbox', ''); // our access was removed while we were looking at this inbox
      toast('You cannot see that inbox any more. Showing all your inboxes', { error: true });
    }
  }
  const reload = useReload(load, 1000);
  useEffect(() => { load(); }, [query.toString(), epoch]);
  useEffect(() => { api('GET', '/me/inboxes').then(setInboxes, () => {}); }, [epoch]);
  useSocketEvent((type) => {
    if (['conversation.updated', 'message.created', 'conversation.read'].includes(type)) reload();
  });
  // Messages in chats of other people are not pushed to us, so those views ask more often.
  usePoll(load, view === 'mine' ? 15000 : 5000);

  const items = error && result?.filters !== filters ? null : result?.items; // no old list under an error
  const filtered = status !== usual.status || inbox !== usual.inbox;
  const [emptyTitle, emptyText] = user.role === 'admin' && view === 'mine' // admins are not assigned chats automatically
    ? [EMPTY.mine[0], 'Chats that you take over appear here.'] : EMPTY[view];

  return (
    <main className={id ? 'chats has-chat' : 'chats'}>
      <aside className="list">
        <div className="list-head">
          <h1>Conversations</h1>
          <Tabs items={VIEWS} value={view} onChange={(value) => change('view', value)} />
          <div className="filters">
            <Select label="Inbox" value={inbox} onChange={(value) => change('inbox', value)}
              options={[{ value: '', label: 'All inboxes' }, ...inboxes.map((i) => ({ value: i.id, label: i.name }))]} />
            <Select label="Status" value={status} onChange={(value) => change('status', value)} options={STATUSES} />
          </div>
        </div>
        {error && <p className="error" role="alert">{error}. <button className="text" onClick={load}>Try again</button></p>}
        {pendingUnread > 0 && status === 'open' && (
          <Link className="notice" to="/conversations?view=mine&status=pending">
            {pendingUnread === 1 ? '1 pending chat has a new message' : `${pendingUnread} pending chats have new messages`}<Icon name="chevron" size={18} />
          </Link>
        )}
        {!items && !error && <Loading rows={6} />}
        {items?.length === 0 && (filtered
          ? <Empty icon="search" title="No matching chats"><button className="tonal" onClick={() => { setParams(view === usual.view ? {} : { view }, { replace: true }); }}>Clear filters</button></Empty>
          : <Empty icon="chat" title={emptyTitle}>{emptyText}</Empty>
        )}
        <ul className={result && result.filters !== filters ? 'stale' : undefined} aria-label="Conversations">
          {items?.map((c) => {
            const count = c.status === 'resolved' || (visible && c.id === id) ? 0 : c.unread_staff;
            return (
              <li key={c.id}>
                <Link className={count > 0 ? 'chat unread' : 'chat'} aria-current={c.id === id ? 'true' : undefined} to={`/conversations/${c.id}?${params}`}>
                  <Avatar name={c.visitor_name} />
                  <span className="chat-text">
                    <span className="chat-line">
                      <strong>{c.visitor_name}</strong>
                      <time dateTime={c.last_activity_at}>{ago(c.last_activity_at)}</time>
                    </span>
                    <span className="chat-line">
                      <span className="preview">{c.last_message_preview || 'No messages yet'}</span>
                      {count > 0 && <Unread count={count} quiet={c.assignee && c.assignee.id !== user.id} />}
                    </span>
                    <span className="chat-line">
                      <small>{c.inbox.name}{view !== 'mine' && c.assignee && ` · ${c.assignee.id === user.id ? 'You' : c.assignee.name}`}</small>
                      {c.status !== 'open' && status === 'any' && <StatusPill status={c.status} />}
                      {!c.assignee && c.status !== 'resolved' && view !== 'unassigned' && <span className="pill coral">Unassigned</span>}
                    </span>
                  </span>
                </Link>
              </li>
            );
          })}
        </ul>
        {items?.length === limit && limit < 500 && (
          <button className="text more" onClick={() => setLimit(limit + PAGE)}>Show more</button>
        )}
      </aside>
      {id
        ? <ConversationView key={id} id={id} user={user} back={`/conversations?${params}`} />
        : (
          <section className="nothing-open">
            <Illustration />
            <h2>Pick a conversation</h2>
            <p>Choose a chat on the left to read it and reply. New messages arrive by themselves.</p>
          </section>
        )}
    </main>
  );
}
