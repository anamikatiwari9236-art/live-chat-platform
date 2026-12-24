import { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { api } from '../api.js';
import { Bar } from '../components/charts.jsx';
import { Avatar, Card, Empty, Loading, PageHeader, Tabs, Tile, usePages } from '../components/ui.jsx';
import { duration } from '../format.js';
import { usePoll } from '../hooks.js';
import { useSocket } from '../socket.jsx';

const PERIODS = { 7: '7 days', 30: '30 days', 90: '90 days' };

export default function Reports() {
  const { epoch } = useSocket();
  const [days, setDays] = useState('7');
  const [reports, setReports] = useState({}); // by period, so a slow answer never shows under another one
  const [error, setError] = useState('');
  const report = reports[days];

  const agents = [...(report?.agents || [])].sort((a, b) => b.chats - a.chats || a.name.localeCompare(b.name));
  const { rows, pagination } = usePages(agents, 10);
  const mostChats = Math.max(1, ...agents.map((a) => a.chats));
  const slowest = Math.max(1, ...agents.map((a) => a.first_response_seconds));

  async function load() {
    try {
      const result = await api('GET', `/reports?days=${days}`);
      setReports((old) => ({ ...old, [days]: result }));
      setError('');
    } catch (e) { setError(e.message); }
  }
  useEffect(() => { load(); }, [days, epoch]);
  usePoll(load, 60000);

  const tiles = report && [
    ['New chats', report.chats, `${report.resolved} resolved`, 'chat', 'mint'],
    ['Answered', report.answered, `${report.chats - report.answered} without an answer`, 'send', 'sky'],
    ['First response', report.answered ? duration(report.first_response_seconds) : '–', report.answered ? 'Half of the visitors waited less' : 'No answers yet', 'clock', 'violet'],
    ['Without an agent', report.unassigned, report.unassigned ? 'Not assigned to anybody' : 'Every chat has an agent', 'people', 'coral'],
  ];

  return (
    <main className="page">
      <PageHeader title="Reports" action={<Tabs items={PERIODS} value={days} onChange={setDays} />}>
        How many chats each agent has, and how long visitors wait for the first answer.
      </PageHeader>
      {error && <p className="error" role="alert">{error}. <button className="text" onClick={load}>Try again</button></p>}
      {!report && !error && <Loading />}
      {report && (
        <>
          <div className="stats">
            {tiles.map(([label, value, note, icon, tone]) => (
              <div key={label} className="card"><Tile icon={icon} tone={tone} /><strong>{value}</strong><span>{label}</span><small>{note}</small></div>
            ))}
          </div>
          <Card title="By agent" note={`Chats that started in the last ${days} days`}>
            {agents.length === 0
              ? <Empty icon="people" title="No agents yet"><Link to="/agents">Add the first agent</Link> to start answering chats.</Empty>
              : (
                <table className="report">
                  <thead><tr><th>Agent</th><th>Chats</th><th>First response time</th></tr></thead>
                  <tbody>
                    {rows.map((a) => (
                      <tr key={a.id}>
                        <td><span className="person"><Avatar name={a.name} /><strong>{a.name}</strong></span></td>
                        <td data-label="Chats"><Bar value={a.chats} max={mostChats} /></td>
                        <td data-label="First response">
                          {a.answered
                            ? <Bar value={a.first_response_seconds} max={slowest} text={duration(a.first_response_seconds)} />
                            : <span className="muted">No answers yet</span>}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              )}
            {pagination}
          </Card>
        </>
      )}
    </main>
  );
}
