import { useEffect, useState } from 'react';
import { api } from '../api.js';

const EMPTY = { name: '', email: '', role: 'agent', all_inboxes: false, inbox_ids: [], is_active: true, max_open_chats: 500 };

export default function Agents({ me }) {
  const [agents, setAgents] = useState([]);
  const [inboxes, setInboxes] = useState([]);
  const [selected, setSelected] = useState(null);
  const [error, setError] = useState('');

  const load = () => api('GET', '/agents').then(setAgents, (e) => setError(e.message));
  useEffect(() => { load(); api('GET', '/inboxes').then(setInboxes, () => {}); }, []);

  async function run(action) {
    try { await action(); setError(''); } catch (e) { setError(e.message); }
    load();
  }
  function remove(agent) {
    if (!window.confirm(`Delete ${agent.name}? Their open chats go back to the queue.`)) return;
    setSelected(null);
    run(() => api('DELETE', `/agents/${agent.id}`));
  }
  const access = (a) => a.all_inboxes ? 'All inboxes'
    : inboxes.filter((i) => a.inbox_ids.includes(i.id)).map((i) => i.name).join(', ') || 'None';

  return (
    <main className="page">
      <div className="toolbar">
        <h1>Agents</h1>
        <span className="spacer" />
        <button className="primary" onClick={() => setSelected(EMPTY)}>New agent</button>
      </div>
      {error && <p className="error" role="alert">{error}</p>}
      <table>
        <thead><tr><th>Name</th><th>Email</th><th>Role</th><th>Status</th><th>Inboxes</th><th>Max chats</th><th></th></tr></thead>
        <tbody>
          {agents.map((a) => (
            <tr key={a.id}>
              <td>{a.name}</td><td>{a.email}</td><td>{a.role}</td>
              <td>{a.is_active ? a.availability : 'deactivated'}</td>
              <td>{access(a)}</td><td>{a.max_open_chats}</td>
              <td className="row">
                <button onClick={() => setSelected(a)}>Edit</button>
                {a.id !== me.id && (
                  <>
                    <button onClick={() => run(() => api('PATCH', `/agents/${a.id}`, { is_active: !a.is_active }))}>
                      {a.is_active ? 'Deactivate' : 'Activate'}
                    </button>
                    <button onClick={() => remove(a)}>Delete</button>
                  </>
                )}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
      {selected && (
        <AgentForm key={selected.id || 'new'} agent={selected} inboxes={inboxes}
          onClose={() => setSelected(null)} onSaved={() => { setSelected(null); load(); }} />
      )}
    </main>
  );
}

function AgentForm({ agent, inboxes, onSaved, onClose }) {
  const [role, setRole] = useState(agent.role);
  const [all, setAll] = useState(agent.all_inboxes);
  const [error, setError] = useState('');

  async function submit(event) {
    event.preventDefault();
    const form = new FormData(event.target);
    const body = {
      name: form.get('name'), email: form.get('email'), max_open_chats: Number(form.get('max_open_chats')),
      ...(role === 'agent' && { all_inboxes: all, inbox_ids: all ? agent.inbox_ids : form.getAll('inbox') }),
      ...(form.get('password') && { password: form.get('password') }),
    };
    try {
      await (agent.id ? api('PATCH', `/agents/${agent.id}`, body) : api('POST', '/agents', { ...body, role }));
      onSaved();
    } catch (e) { setError(e.message); }
  }

  return (
    <form className="stack narrow" onSubmit={submit}>
      <h2>{agent.id ? `Edit ${agent.name}` : 'New agent'}</h2>
      <label>Name<input name="name" defaultValue={agent.name} required maxLength={100} /></label>
      <label>Email<input name="email" type="email" defaultValue={agent.email} required /></label>
      <label>{agent.id ? 'New password (leave empty to keep the current one)' : 'Password'}
        <input name="password" type="password" minLength={10} autoComplete="new-password" required={!agent.id} />
      </label>
      {!agent.id && (
        <label>Role
          <select value={role} onChange={(e) => setRole(e.target.value)}>
            <option value="agent">Agent</option><option value="admin">Admin</option>
          </select>
        </label>
      )}
      <label>Max open chats<input name="max_open_chats" type="number" min={1} max={10000} defaultValue={agent.max_open_chats} required /></label>
      {role === 'agent' && (
        <fieldset>
          <legend>Inbox access</legend>
          <label className="inline"><input type="checkbox" checked={all} onChange={(e) => setAll(e.target.checked)} />All inboxes</label>
          {!all && inboxes.map((i) => (
            <label className="inline" key={i.id}>
              <input type="checkbox" name="inbox" value={i.id} defaultChecked={agent.inbox_ids.includes(i.id)} />{i.name}
            </label>
          ))}
        </fieldset>
      )}
      {error && <p className="error" role="alert">{error}</p>}
      <div className="row"><button className="primary">Save agent</button><button type="button" onClick={onClose}>Cancel</button></div>
    </form>
  );
}
