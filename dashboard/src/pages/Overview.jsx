import { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { api } from '../api.js';
import { Bars, Columns, StatusBar } from '../components/charts.jsx';
import Illustration from '../components/Illustration.jsx';
import { Availability, Avatar, Card, Empty, Icon, Loading, Tile } from '../components/ui.jsx';
import { ago } from '../format.js';
import { usePoll, useReload } from '../hooks.js';
import { useSocket, useSocketEvent } from '../socket.jsx';

const LIMIT = 500; // the most conversations the API returns at once
const HOUR = 3600 * 1000;
const ORDER = { online: 0, busy: 1, offline: 2 };
const count = (list) => (list.length === LIMIT ? `${LIMIT}+` : list.length);
const conversations = (query) => api('GET', `/conversations?${query}&limit=${LIMIT}`);

function greeting(name) {
  const hour = new Date().getHours();
  return `Good ${hour < 12 ? 'morning' : hour < 18 ? 'afternoon' : 'evening'}, ${name.split(' ')[0]}`;
}

/* One entry for each of the last 24 hours, oldest first. */
function chatsPerHour(list) {
  const thisHour = Math.floor(Date.now() / HOUR);
  return Array.from({ length: 24 }, (_, i) => {
    const hour = thisHour - 23 + i;
    const start = new Date(hour * HOUR).toLocaleTimeString([], { hour: 'numeric' });
    const value = list.filter((c) => Math.floor(new Date(c.created_at) / HOUR) === hour).length;
    return { label: start, tick: i % 4 === 3 ? start : '', value };
  });
}

function chatsPerInbox(list) {
  const totals = {};
  list.forEach((c) => { totals[c.inbox.name] = (totals[c.inbox.name] || 0) + 1; });
  return Object.entries(totals).map(([label, value]) => ({ label, value })).sort((a, b) => b.value - a.value).slice(0, 5);
}

export default function Overview({ user }) {
  const { epoch } = useSocket();
  const [data, setData] = useState(null);
  const [error, setError] = useState('');

  async function load() {
    try {
      const [waiting, open, recent, staff, inboxes] = await Promise.all([
        conversations('view=unassigned&status=open'), conversations('view=all&status=open'), conversations('view=all'),
        api('GET', '/agents'), api('GET', '/inboxes'),
      ]);
      waiting.sort((a, b) => a.created_at.localeCompare(b.created_at)); // longest waiting first
      const agents = staff.filter((a) => a.role === 'agent' && a.is_active)
        .sort((a, b) => ORDER[a.availability] - ORDER[b.availability] || a.name.localeCompare(b.name));
      setData({ waiting, open, recent, agents, inboxes });
      setError('');
    } catch (e) { setError(e.message); }
  }

  // Events ask for a refresh, at most one every 5 seconds. The slow poll covers agents' status.
  const reload = useReload(load, 5000);
  usePoll(load, 20000);
  useEffect(() => { load(); }, [epoch]);
  useSocketEvent((type) => { if (type === 'conversation.updated') reload(); });

  if (!data) return <main className="page">{error ? <p className="error" role="alert">{error}</p> : <Loading />}</main>;
  const { waiting, open, recent, agents, inboxes } = data;
  const status = Object.fromEntries(Object.keys(ORDER).map((s) => [s, agents.filter((a) => a.availability === s).length]));
  const enabled = inboxes.filter((i) => i.is_enabled).length;
  const headline = !waiting.length ? 'All caught up. Nobody is waiting.'
    : `${count(waiting)} ${waiting.length === 1 ? 'visitor is' : 'visitors are'} waiting${status.online ? '' : ', and no agent is online'}.`;
  const stats = [
    ['Waiting', count(waiting), waiting.length ? `Longest wait: ${ago(waiting[0].created_at)}` : 'Queue is empty', 'clock', 'coral', '/conversations?view=unassigned'],
    ['Open chats', count(open), 'In all inboxes', 'chat', 'mint', '/conversations?view=all'],
    ['Agents online', status.online, `Of ${agents.length} in the team`, 'people', 'violet', '/agents'],
    ['Active inboxes', enabled, inboxes.length > enabled ? `${inboxes.length - enabled} disabled` : 'All enabled', 'inbox', 'amber', '/inboxes'],
  ];

  return (
    <main className="page">
      {error && <p className="error" role="alert">{error}</p>}
      <div className="overview">
        <div className="hero">
          <div>
            <h1>{greeting(user.name)}</h1>
            <p>{headline}</p>
            <Link className="button primary" to={`/conversations?view=${waiting.length ? 'unassigned' : 'all'}`}>
              <Icon name="chat" />{waiting.length ? 'Open the queue' : 'See all chats'}
            </Link>
          </div>
          <Illustration />
        </div>
        <div className="stats">
          {stats.map(([label, value, note, icon, tone, to]) => (
            <Link key={label} to={to} className="card"><Tile icon={icon} tone={tone} /><strong>{value}</strong><span>{label}</span><small>{note}</small></Link>
          ))}
        </div>
        <Card title="Team" className="team" action={<Link className="button text" to="/agents">Manage</Link>}>
          {agents.length === 0
            ? <Empty icon="people" title="No agents yet"><Link to="/agents">Add the first agent</Link> to start answering chats.</Empty>
            : (
              <>
                <StatusBar counts={status} />
                <ul className="rows">
                  {agents.slice(0, 5).map((a) => (
                    <li key={a.id}><Avatar name={a.name} /><strong>{a.name}</strong><Availability value={a.availability} /></li>
                  ))}
                </ul>
              </>
            )}
        </Card>
        <Card title="Waiting for an agent" note={waiting.length > 5 ? `The 5 oldest of ${count(waiting)}` : 'Longest wait first'} className="queue">
          {waiting.length === 0
            ? <Empty icon="check" title="No chats waiting">New chats appear here when no agent is free.</Empty>
            : (
              <ul className="rows">
                {waiting.slice(0, 5).map((c) => (
                  <li key={c.id}>
                    <Avatar name={c.visitor_name} />
                    <span><strong>{c.visitor_name}</strong><small>{c.last_message_preview || 'No messages yet'}</small></span>
                    <small className="not-phone">{c.inbox.name}</small><span className="pill pending">{ago(c.created_at)}</span>
                    <Link className="button tonal" to={`/conversations/${c.id}?view=unassigned`} aria-label={`Open the chat with ${c.visitor_name}`}>Open</Link>
                  </li>
                ))}
              </ul>
            )}
        </Card>
        <Card title="Open chats by inbox" note={open.length === LIMIT ? `Counted from the ${LIMIT} most recent` : 'Right now'} className="by-inbox">
          {open.length ? <Bars data={chatsPerInbox(open)} /> : <Empty icon="inbox" title="No open chats">Counts appear here when visitors write.</Empty>}
        </Card>
        <Card title="New chats per hour" note={recent.length === LIMIT ? `Last 24 hours, counted from the ${LIMIT} most recently active chats` : 'Last 24 hours'} className="per-hour">
          <Columns data={chatsPerHour(recent)} unit="new chats" />
        </Card>
      </div>
    </main>
  );
}
