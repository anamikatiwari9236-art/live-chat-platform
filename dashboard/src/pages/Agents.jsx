import { useEffect, useState } from 'react';
import { api } from '../api.js';
import { Confirm, Dialog, Menu, Select, useToast } from '../components/overlays.jsx';
import {
  Availability, Avatar, Card, Empty, Field, Icon, Loading, PageHeader, PasswordInput, SearchBar, Switch, usePages, validate,
} from '../components/ui.jsx';
import { capital } from '../format.js';
import { useAction, usePoll } from '../hooks.js';

const STATUSES = { '': 'Everyone', online: 'Online', busy: 'Busy', offline: 'Offline', deactivated: 'Deactivated' };
const ROLES = [{ value: 'agent', label: 'Agent' }, { value: 'admin', label: 'Admin' }];
const statusOf = (agent) => (agent.is_active ? agent.availability : 'deactivated');
const EMPTY = { name: '', email: '', role: 'agent', all_inboxes: false, inbox_ids: [], is_active: true, max_open_chats: 500 };

export default function Agents({ me }) {
  const toast = useToast();
  const [agents, setAgents] = useState(null);
  const [inboxes, setInboxes] = useState([]);
  const [search, setSearch] = useState('');
  const [status, setStatus] = useState('');
  const [selected, setSelected] = useState(null); // an agent, EMPTY for a new one, or null
  const [asking, setAsking] = useState(null); // { agent, action: 'delete' or 'deactivate' }
  const [added, setAdded] = useState(null); // id of a new agent, to show the right page and mark the row
  const [error, setError] = useState('');

  // Both lists together: without the inboxes the form could not show, and would remove, an agent's access.
  const load = () => Promise.all([api('GET', '/agents'), api('GET', '/inboxes')]).then(([people, sites]) => {
    setAgents(people);
    setInboxes(sites);
    setError('');
  }, (e) => setError(e.message));
  usePoll(load, 10000); // who is online changes all the time
  useEffect(() => { load(); }, []);

  const text = search.trim().toLowerCase();
  const found = (agents || []).filter((a) => `${a.name} ${a.email}`.toLowerCase().includes(text)
    && (!status || statusOf(a) === status));
  const { rows, pagination, goTo } = usePages(found, 12);
  const total = (key) => (agents || []).filter((a) => !key || statusOf(a) === key).length;
  useEffect(() => { if (added) goTo(found.findIndex((a) => a.id === added)); }, [added, agents?.length]);

  async function saved(agent) {
    if (!selected.id) { setStatus(''); setSearch(''); setAdded(agent.id); }
    await load();
    setSelected(null);
    toast(selected.id ? `${agent.name} saved` : `${agent.name} added`);
  }
  async function setActive(agent, active) {
    await api('PATCH', `/agents/${agent.id}`, { is_active: active });
    await load();
    setAsking(null);
    toast(`${agent.name} ${active ? 'activated' : 'deactivated'}`);
  }
  async function remove(agent) {
    await api('DELETE', `/agents/${agent.id}`);
    await load();
    setAsking(null);
    toast(`${agent.name} deleted`);
  }
  function access(agent) {
    if (agent.all_inboxes) return <span className="pill mint">All inboxes</span>;
    const names = inboxes.filter((i) => agent.inbox_ids.includes(i.id)).map((i) => i.name);
    if (!names.length) return <span className="pill coral">No inbox yet</span>;
    return (
      <span className="pills" title={names.join(', ')}>
        {names.slice(0, 2).map((name) => <span key={name} className="pill">{name}</span>)}
        {names.length > 2 && <span className="pill">+{names.length - 2}</span>}
      </span>
    );
  }

  return (
    <main className="page">
      <PageHeader title="Agents" action={<button className="primary" disabled={!agents} onClick={() => setSelected(EMPTY)}><Icon name="plus" />New agent</button>}>
        People who answer chats, and the inboxes they can see.
      </PageHeader>
      <div className="filter-tiles" role="group" aria-label="Filter by status">
        {Object.entries(STATUSES).map(([key, label]) => (
          <button key={key} aria-pressed={status === key} onClick={() => { setStatus(key); goTo(0); }}>
            <b>{agents ? total(key) : '–'}</b><span>{key && <i className={`dot ${key}`} />}{label}</span>
          </button>
        ))}
      </div>
      <Card>
        <div className="toolbar"><SearchBar label="Search name or email" value={search} onChange={(value) => { setSearch(value); goTo(0); }} /></div>
        {error && <p className="error" role="alert">{error}. <button className="text" onClick={load}>Try again</button></p>}
        {!agents && !error && <Loading />}
        {agents && found.length === 0 && (
          <Empty icon="people" title="No agents found">
            <button className="tonal" onClick={() => { setSearch(''); setStatus(''); }}>Show everyone</button>
          </Empty>
        )}
        {rows.length > 0 && (
          <table>
            <thead><tr><th>Name</th><th>Role</th><th>Status</th><th>Inboxes</th><th>Chat limit</th><th><span className="hidden">Actions</span></th></tr></thead>
            <tbody>
              {rows.map((a) => (
                <tr key={a.id} className={a.id === added ? 'fresh' : undefined}>
                  <td><span className="person"><Avatar name={a.name} /><span><strong>{a.name}{a.id === me.id && ' (you)'}</strong><small>{a.email}</small></span></span></td>
                  <td data-label="Role"><span className={a.role === 'admin' ? 'pill violet' : 'pill'}>{capital(a.role)}</span></td>
                  <td data-label="Status">{a.is_active ? <Availability value={a.availability} /> : <span className="pill deactivated">Deactivated</span>}</td>
                  <td data-label="Inboxes">{access(a)}</td>
                  <td data-label="Chat limit">{a.max_open_chats}</td>
                  <td className="end">
                    <button className="tonal" onClick={() => setSelected(a)} aria-label={`Edit ${a.name}`}><Icon name="edit" size={18} />Edit</button>
                    {a.id !== me.id && (
                      <Menu label={`More actions for ${a.name}`} items={[
                        a.is_active
                          ? { label: 'Deactivate', icon: 'power', onSelect: () => setAsking({ agent: a, action: 'deactivate' }) }
                          : { label: 'Activate', icon: 'power', onSelect: () => setActive(a, true).catch((e) => toast(e.message, { error: true })) },
                        { label: 'Delete', icon: 'trash', danger: true, onSelect: () => setAsking({ agent: a, action: 'delete' }) },
                      ]}><Icon name="more" /></Menu>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
        {pagination}
      </Card>
      {selected && (
        <Dialog title={selected.id ? `Edit ${selected.name}` : 'New agent'} icon="people" tone="violet" onClose={() => setSelected(null)}>
          <AgentForm agent={selected} inboxes={inboxes} onClose={() => setSelected(null)} onSaved={saved} />
        </Dialog>
      )}
      {asking?.action === 'deactivate' && (
        <Confirm title={`Deactivate ${asking.agent.name}?`} action="Deactivate" icon="power" onClose={() => setAsking(null)}
          onConfirm={() => setActive(asking.agent, false)}>
          They are signed out and cannot sign in until you activate the account again. Their open chats go back to the queue.
        </Confirm>
      )}
      {asking?.action === 'delete' && (
        <Confirm title={`Delete ${asking.agent.name}?`} action="Delete agent" onClose={() => setAsking(null)} onConfirm={() => remove(asking.agent)}>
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
  const { busy, error, run } = useAction();

  function submit(event) {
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
    run(async () => onSaved(await (agent.id ? api('PATCH', `/agents/${agent.id}`, body) : api('POST', '/agents', { ...body, role }))));
  }

  return (
    <form className="stack" onSubmit={submit} noValidate>
      <div className="form-grid">
        <Field label="Name" error={errors.name}><input name="name" defaultValue={agent.name} required maxLength={100} autoFocus /></Field>
        <Field label="Email" hint="Used to sign in." error={errors.email}><input name="email" type="email" defaultValue={agent.email} required /></Field>
        <Field label={agent.id ? 'New password' : 'Password'} error={errors.password} hint={agent.id ? 'Leave empty to keep the current one.' : 'At least 10 characters.'}>
          <PasswordInput name="password" minLength={10} autoComplete="new-password" required={!agent.id} />
        </Field>
        <Field label="Chat limit" hint="Open chats at the same time." error={errors.max_open_chats}>
          <input name="max_open_chats" type="number" min={1} max={10000} defaultValue={agent.max_open_chats} required />
        </Field>
        {!agent.id && (
          <Field label="Role" hint={role === 'admin' ? 'Manages agents and inboxes, and sees all chats.' : 'Answers chats in the inboxes below.'}>
            <Select value={role} onChange={setRole} options={ROLES} />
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
      {error && <p className="error boxed" role="alert">{error}</p>}
      <div className="actions">
        <button type="button" className="text" onClick={onClose}>Cancel</button>
        <button className="primary" disabled={busy}>{busy ? 'Saving…' : agent.id ? 'Save agent' : 'Add agent'}</button>
      </div>
    </form>
  );
}
