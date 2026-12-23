import { useEffect, useRef, useState } from 'react';
import { Link } from 'react-router-dom';
import { api } from '../api.js';
import { Availability, Avatar, Empty, Loading, PageHeader } from '../components/ui.jsx';
import { ago } from '../format.js';
import { useSocket, useSocketEvent } from '../socket.jsx';

const LIMIT = 500; // the most conversations the API returns at once
const SHOWN = 8;
const ORDER = { online: 0, busy: 1, offline: 2 };
const count = (list) => (list.length === LIMIT ? `${LIMIT}+` : list.length);
const conversations = (view) => api('GET', `/conversations?view=${view}&status=open&limit=${LIMIT}`);

export default function Overview() {
  const { epoch } = useSocket();
  const [data, setData] = useState(null);
  const [error, setError] = useState('');

  async function load() {
    try {
      const [waiting, open, staff, inboxes] = await Promise.all([
        conversations('unassigned'), conversations('all'), api('GET', '/agents'), api('GET', '/inboxes'),
      ]);
      waiting.sort((a, b) => a.created_at.localeCompare(b.created_at)); // longest waiting first
      const agents = staff.filter((a) => a.role === 'agent' && a.is_active)
        .sort((a, b) => ORDER[a.availability] - ORDER[b.availability] || a.name.localeCompare(b.name));
      setData({ waiting, open, agents, inboxes });
      setError('');
    } catch (e) { setError(e.message); }
  }

  // Events ask for a refresh, at most one every 5 seconds. The slow poll covers agents' status.
  const timer = useRef(null);
  useEffect(() => { load(); }, [epoch]);
  useEffect(() => {
    const poll = setInterval(load, 15000);
    return () => { clearInterval(poll); clearTimeout(timer.current); timer.current = null; };
  }, []);
  useSocketEvent((type) => {
    if (type === 'conversation.updated') timer.current ??= setTimeout(() => { timer.current = null; load(); }, 5000);
  });

  if (!data) return <main className="page">{error ? <p className="error">{error}</p> : <Loading />}</main>;
  const { waiting, open, agents, inboxes } = data;
  const withStatus = (status) => agents.filter((a) => a.availability === status).length;
  const enabled = inboxes.filter((i) => i.is_enabled).length;
  const stats = [
    ['Waiting for an agent', count(waiting), waiting.length ? `Oldest started: ${ago(waiting[0].created_at)}` : 'Nobody is waiting'],
    ['Open chats', count(open), 'Across all inboxes'],
    ['Agents online', `${withStatus('online')} of ${agents.length}`, `${withStatus('busy')} busy, ${withStatus('offline')} offline`],
    ['Active inboxes', enabled, `${inboxes.length - enabled} disabled`],
  ];

  return (
    <main className="page">
      <PageHeader title="Overview">Updates by itself while this page is open.</PageHeader>
      {error && <p className="error" role="alert">{error}</p>}
      <dl className="stats">
        {stats.map(([label, value, note]) => <div key={label}><dt>{label}</dt><dd>{value}</dd><small>{note}</small></div>)}
      </dl>
      <div className="columns">
        <section>
          <h2>Waiting for an agent</h2>
          {waiting.length === 0
            ? <Empty icon="check" title="No chats waiting">New chats appear here when no agent is free.</Empty>
            : (
              <table>
                <thead><tr><th>Visitor</th><th>Inbox</th><th>Started</th><th></th></tr></thead>
                <tbody>
                  {waiting.slice(0, SHOWN).map((c) => (
                    <tr key={c.id}>
                      <td><span className="person"><Avatar name={c.visitor_name} small /><strong>{c.visitor_name}</strong></span></td>
                      <td data-label="Inbox">{c.inbox.name}</td><td data-label="Started">{ago(c.created_at)}</td>
                      <td className="end"><Link className="button text" to={`/conversations/${c.id}`}>Open</Link></td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
        </section>
        <section>
          <h2>Team</h2>
          {agents.length === 0
            ? <Empty icon="people" title="No agents yet"><Link to="/agents">Add the first agent</Link> to start answering chats.</Empty>
            : (
              <table>
                <thead><tr><th>Agent</th><th>Status</th></tr></thead>
                <tbody>
                  {agents.slice(0, SHOWN).map((a) => (
                    <tr key={a.id}>
                      <td><span className="person"><Avatar name={a.name} small /><strong>{a.name}</strong></span></td>
                      <td data-label="Status"><Availability value={a.availability} /></td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
          {agents.length > SHOWN && <Link className="button text" to="/agents">See all {agents.length} agents</Link>}
        </section>
      </div>
    </main>
  );
}
