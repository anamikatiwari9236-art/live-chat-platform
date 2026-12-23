import { useEffect, useState } from 'react';
import { api } from '../api.js';
import {
  Availability, Avatar, Card, Confirm, Dialog, Empty, Field, Icon, Loading, PageHeader, SearchBar, Switch, usePages, useToast, validate,
} from '../components/ui.jsx';
import { capital } from '../format.js';

const STATUSES = { '': 'Everyone', online: 'Online', busy: 'Busy', offline: 'Offline', deactivated: 'Deactivated' };
const statusOf = (agent) => (agent.is_active ? agent.availability : 'deactivated');
const EMPTY = { name: '', email: '', role: 'agent', all_inboxes: false, inbox_ids: [], is_active: true, max_open_chats: 500 };

export default function Agents({ me }) {
  const toast = useToast();
  const [agents, setAgents] = useState(null);
  const [inboxes, setInboxes] = useState([]);
  const [search, setSearch] = useState('');
  const [status, setStatus] = useState('');
  const [selected, setSelected] = useState(null); // an agent, EMPTY for a new one, or null
  const [deleting, setDeleting] = useState(null);
  const [error, setError] = useState('');

  const load = () => api('GET', '/agents').then(setAgents, (e) => setError(e.message));
  useEffect(() => { load(); api('GET', '/inboxes').then(setInboxes, () => {}); }, []);

  const text = search.trim().toLowerCase();
  const found = (agents || []).filter((a) => `${a.name} ${a.email}`.toLowerCase().includes(text)
    && (!status || statusOf(a) === status));
  const { rows, pagination } = usePages(found, 12);
  const total = (key) => (agents || []).filter((a) => !key || statusOf(a) === key).length;

  async function run(action, done) {
    setSelected(null);
    setDeleting(null);
    try { await action(); toast(done); } catch (e) { toast(e.message, 'error'); }
    load();
  }
  function saved(agent) {
    // Show a new agent at once; with many agents it would be on another page.
    if (!selected.id) { setStatus(''); setSearch(agent.email); }
    setSelected(null);
    toast('Agent saved');
    load();
  }
  const setActive = (agent, active) => run(
    () => api('PATCH', `/agents/${agent.id}`, { is_active: active }), `${agent.name} ${active ? 'activated' : 'deactivated'}`,
  );
  function access(agent) {
    if (agent.all_inboxes) return <span className="pill mint">All inboxes</span>;
    const names = inboxes.filter((i) => agent.inbox_ids.includes(i.id)).map((i) => i.name);
    if (!names.length) return <span className="muted">None</span>;
    return (
      <span className="pills" title={names.join(', ')}>
        {names.slice(0, 2).map((name) => <span key={name} className="pill">{name}</span>)}
        {names.length > 2 && <span className="pill">+{names.length - 2}</span>}
      </span>
    );
  }

  return (
    <main className="page">
      <PageHeader title="Agents" action={<button className="primary" onClick={() => setSelected(EMPTY)}><Icon name="plus" />New agent</button>}>
        People who answer chats, and the inboxes they can see.
      </PageHeader>
      <div className="filter-tiles">
        {Object.entries(STATUSES).map(([key, label]) => (
          <button key={key} aria-pressed={status === key} onClick={() => setStatus(key)}>
            <b>{total(key)}</b><span>{key && <i className={`dot ${key}`} />}{label}</span>
          </button>
        ))}
      </div>
      <Card>
        <div className="toolbar"><SearchBar label="Search name or email" value={search} onChange={setSearch} /></div>
        {error && <p className="error" role="alert">{error}</p>}
        {!agents && !error && <Loading />}
        {agents && found.length === 0 && <Empty icon="people" title="No agents found">Try another name, email or status.</Empty>}
        {rows.length > 0 && (
          <table>
            <thead><tr><th>Name</th><th>Role</th><th>Status</th><th>Inboxes</th><th>Chat limit</th><th></th></tr></thead>
            <tbody>
              {rows.map((a) => (
                <tr key={a.id}>
                  <td><span className="person"><Avatar name={a.name} /><span><strong>{a.name}</strong><small>{a.email}</small></span></span></td>
                  <td data-label="Role"><span className={`pill ${a.role === 'admin' ? 'violet' : ''}`}>{capital(a.role)}</span></td>
                  <td data-label="Status">{a.is_active ? <Availability value={a.availability} /> : <span className="pill deactivated">Deactivated</span>}</td>
                  <td data-label="Inboxes">{access(a)}</td>
                  <td data-label="Chat limit">{a.max_open_chats}</td>
                  <td className="end"><button className="tonal" onClick={() => setSelected(a)}><Icon name="edit" />Edit</button></td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
        {pagination}
      </Card>
      {selected && (
        <Dialog title={selected.id ? `Edit ${selected.name}` : 'New agent'} icon="people" tone="violet" onClose={() => setSelected(null)}>
          <AgentForm agent={selected} inboxes={inboxes} onClose={() => setSelected(null)}
            onSaved={saved} />
          {selected.id && selected.id !== me.id && (
            <div className="dialog-extra">
              <div>
                <span>{selected.is_active ? 'Sign this person out and block the account.' : 'This account is blocked.'}</span>
                <button type="button" onClick={() => setActive(selected, !selected.is_active)}>{selected.is_active ? 'Deactivate' : 'Activate'}</button>
              </div>
              <div>
                <span>Remove the account for good.</span>
                <button type="button" className="danger-text" onClick={() => { setDeleting(selected); setSelected(null); }}>Delete</button>
              </div>
            </div>
          )}
        </Dialog>
      )}
      {deleting && (
        <Confirm title={`Delete ${deleting.name}?`} action="Delete agent" onClose={() => setDeleting(null)}
          onConfirm={() => run(() => api('DELETE', `/agents/${deleting.id}`), `${deleting.name} deleted`)}>
          Their open chats go back to the queue. This cannot be undone.
        </Confirm>
      )}
    </main>
  );
}

function AgentForm({ agent, inboxes, onSaved, onClose }) {
  const [role, setRole] = useState(agent.role);
  const [all, setAll] = useState(agent.all_inboxes);
  const [errors, setErrors] = useState({});

  async function submit(event) {
    event.preventDefault();
    const found = validate(event.target);
    setErrors(found);
    if (Object.keys(found).length) return;
    const form = new FormData(event.target);
    const body = {
      name: form.get('name'), email: form.get('email'), max_open_chats: Number(form.get('max_open_chats')),
      ...(role === 'agent' && { all_inboxes: all, inbox_ids: all ? agent.inbox_ids : form.getAll('inbox') }),
      ...(form.get('password') && { password: form.get('password') }),
    };
    try {
      onSaved(await (agent.id ? api('PATCH', `/agents/${agent.id}`, body) : api('POST', '/agents', { ...body, role })));
    } catch (e) { setErrors({ form: e.message }); }
  }

  return (
    <form className="stack" onSubmit={submit} noValidate>
      <div className="form-grid">
        <Field label="Name" error={errors.name}><input name="name" defaultValue={agent.name} required maxLength={100} autoFocus /></Field>
        <Field label="Email" error={errors.email}><input name="email" type="email" defaultValue={agent.email} required /></Field>
        <Field label="Password" error={errors.password} hint={agent.id ? 'Leave empty to keep the current one.' : 'At least 10 characters.'}>
          <input name="password" type="password" minLength={10} autoComplete="new-password" required={!agent.id} />
        </Field>
        <Field label="Chat limit" hint="Open chats at the same time." error={errors.max_open_chats}>
          <input name="max_open_chats" type="number" min={1} max={10000} defaultValue={agent.max_open_chats} required />
        </Field>
        {!agent.id && (
          <Field label="Role">
            <select value={role} onChange={(e) => setRole(e.target.value)}><option value="agent">Agent</option><option value="admin">Admin</option></select>
          </Field>
        )}
      </div>
      {role === 'agent' && (
        <fieldset>
          <legend>Inbox access</legend>
          <Switch label="All inboxes" hint="Also the ones created later." checked={all} onChange={(e) => setAll(e.target.checked)} />
          {!all && (
            <div className="choices">
              {inboxes.map((i) => (
                <label className="choice" key={i.id}>
                  <input type="checkbox" name="inbox" value={i.id} defaultChecked={agent.inbox_ids.includes(i.id)} />{i.name}
                </label>
              ))}
              {inboxes.length === 0 && <p className="muted">There are no inboxes yet.</p>}
            </div>
          )}
        </fieldset>
      )}
      {errors.form && <p className="error" role="alert">{errors.form}</p>}
      <div className="actions">
        <button type="button" className="text" onClick={onClose}>Cancel</button>
        <button className="primary">Save agent</button>
      </div>
    </form>
  );
}
