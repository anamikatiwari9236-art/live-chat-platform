import { useCallback, useEffect, useRef, useState } from 'react';
import { useLocation, useNavigate, useParams } from 'react-router-dom';
import { api } from '../api.js';
import ConversationView from '../components/ConversationView.jsx';
import Illustration from '../components/Illustration.jsx';
import { Avatar, Empty, Loading, StatusPill, Tabs } from '../components/ui.jsx';
import { ago } from '../format.js';
import { useSocket, useSocketEvent } from '../socket.jsx';

const VIEWS = { mine: 'Mine', unassigned: 'Unassigned', all: 'All' };
const PAGE = 50;

export default function Conversations({ user }) {
  const { id } = useParams();
  const navigate = useNavigate();
  const { epoch } = useSocket();
  const [view, setView] = useState(useLocation().state?.view || (user.role === 'admin' ? 'all' : 'mine'));
  const [inboxId, setInboxId] = useState('');
  const [status, setStatus] = useState('open');
  const [limit, setLimit] = useState(PAGE);
  const [inboxes, setInboxes] = useState([]);
  const [items, setItems] = useState(null);
  const [error, setError] = useState('');
  const request = useRef(0);

  // The list always comes from the server, so filters and permissions cannot drift.
  const load = useCallback(async () => {
    const current = ++request.current;
    const query = new URLSearchParams({ view, limit });
    if (inboxId) query.set('inbox_id', inboxId);
    if (status) query.set('status', status);
    try {
      const result = await api('GET', `/conversations?${query}`);
      if (current === request.current) { setItems(result); setError(''); }
    } catch (e) {
      if (current === request.current) setError(e.message);
    }
  }, [view, inboxId, status, limit]);

  useEffect(() => { load(); }, [load, epoch]);
  useEffect(() => { api('GET', '/me/inboxes').then(setInboxes, () => {}); }, [epoch]);

  // At most one reload per second, however many events arrive. The slow poll refreshes previews
  // of chats that belong to someone else, whose messages are not pushed to us.
  const timer = useRef(null);
  const loadSoon = () => {
    timer.current ??= setTimeout(() => { timer.current = null; latestLoad.current(); }, 1000);
  };
  const latestLoad = useRef(load);
  useEffect(() => { latestLoad.current = load; });
  useEffect(() => {
    const poll = setInterval(() => latestLoad.current(), 15000);
    return () => { clearInterval(poll); clearTimeout(timer.current); timer.current = null; };
  }, []);
  useSocketEvent((type) => {
    if (type === 'conversation.updated' || type === 'message.created') loadSoon();
  });

  const change = (setter) => (value) => { setter(value); setLimit(PAGE); };

  return (
    <main className={id ? 'chats has-chat' : 'chats'}>
      <aside className="list">
        <div className="list-head">
          <h1>Conversations</h1>
          <Tabs items={VIEWS} value={view} onChange={change(setView)} />
          <div className="filters">
            <select aria-label="Inbox" value={inboxId} onChange={(e) => change(setInboxId)(e.target.value)}>
              <option value="">All inboxes</option>
              {inboxes.map((i) => <option key={i.id} value={i.id}>{i.name}</option>)}
            </select>
            <select aria-label="Status" value={status} onChange={(e) => change(setStatus)(e.target.value)}>
              <option value="">Any status</option>
              <option value="open">Open</option>
              <option value="pending">Pending</option>
              <option value="resolved">Resolved</option>
            </select>
          </div>
        </div>
        {error && <p className="error" role="alert">{error}</p>}
        {!items && !error && <Loading rows={6} />}
        {items?.length === 0 && (
          <Empty icon="chat" title="No conversations here">
            {view === 'mine' ? 'Chats assigned to you appear here.' : 'New chats from your websites appear here.'}
          </Empty>
        )}
        <ul>
          {items?.map((c) => (
            <li key={c.id}>
              <button className={c.unread_staff > 0 ? 'chat unread' : 'chat'} aria-current={c.id === id} onClick={() => navigate(`/conversations/${c.id}`)}>
                <Avatar name={c.visitor_name} />
                <span className="chat-text">
                  <span className="chat-line">
                    <strong>{c.visitor_name}</strong>
                    <time dateTime={c.last_activity_at}>{ago(c.last_activity_at)}</time>
                  </span>
                  <span className="chat-line">
                    <span className="preview">{c.last_message_preview || 'No messages yet'}</span>
                    {c.unread_staff > 0 && <span className="badge">{c.unread_staff}</span>}
                  </span>
                  <span className="chat-line">
                    <small>{c.inbox.name} · {c.assignee ? c.assignee.name : 'Unassigned'}</small>
                    {c.status !== 'open' && <StatusPill status={c.status} />}
                  </span>
                </span>
              </button>
            </li>
          ))}
        </ul>
        {items?.length === limit && limit < 500 && (
          <button className="text more" onClick={() => setLimit(limit + PAGE)}>Show more</button>
        )}
      </aside>
      {id
        ? <ConversationView key={id} id={id} user={user} />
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
