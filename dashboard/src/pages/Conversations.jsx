import { useCallback, useEffect, useRef, useState } from 'react';
import { useNavigate, useParams } from 'react-router-dom';
import { api } from '../api.js';
import ConversationView from '../components/ConversationView.jsx';
import { useSocket, useSocketEvent } from '../socket.jsx';

const VIEWS = { mine: 'Mine', unassigned: 'Unassigned', all: 'All' };
const PAGE = 50;

export default function Conversations({ user }) {
  const { id } = useParams();
  const navigate = useNavigate();
  const { epoch } = useSocket();
  const [view, setView] = useState(user.role === 'admin' ? 'all' : 'mine');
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
    <main className="chats">
      <aside>
        <div className="tabs">
          {Object.entries(VIEWS).map(([key, label]) => (
            <button key={key} aria-pressed={view === key} onClick={() => change(setView)(key)}>{label}</button>
          ))}
        </div>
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
        {error && <p className="error">{error}</p>}
        {items?.length === 0 && <p className="notice">No conversations match these filters.</p>}
        <ul>
          {items?.map((c) => (
            <li key={c.id}>
              <button className={`chat ${c.id === id ? 'selected' : ''}`} onClick={() => navigate(`/conversations/${c.id}`)}>
                <span className="row">
                  <strong>{c.visitor_name}</strong>
                  {c.unread_staff > 0 && <span className="badge">{c.unread_staff}</span>}
                </span>
                <span className="preview">{c.last_message_preview || 'No messages yet'}</span>
                <small>{c.inbox.name} · {c.assignee ? c.assignee.name : 'Unassigned'} · {c.status}</small>
              </button>
            </li>
          ))}
        </ul>
        {items?.length === limit && limit < 500 && (
          <button onClick={() => setLimit(limit + PAGE)}>Show more</button>
        )}
      </aside>
      {id
        ? <ConversationView key={id} id={id} user={user} />
        : <p className="notice">Select a conversation.</p>}
    </main>
  );
}
