import { useEffect, useState } from 'react';
import { api } from '../api.js';
import PrechatEditor from '../components/PrechatEditor.jsx';

const EMPTY = {
  name: '', website_url: 'https://', allowed_origins: [], greeting: 'Hi! How can we help?',
  theme_color: '#1f6feb', auto_assign: true, is_enabled: true,
};

export default function Inboxes() {
  const [inboxes, setInboxes] = useState([]);
  const [selected, setSelected] = useState(null); // an inbox, EMPTY for a new one, or null
  const [error, setError] = useState('');

  const load = () => api('GET', '/inboxes').then(setInboxes, (e) => setError(e.message));
  useEffect(() => { load(); }, []);

  return (
    <main className="page">
      <div className="toolbar">
        <h1>Inboxes</h1>
        <span className="spacer" />
        <button className="primary" onClick={() => setSelected(EMPTY)}>New inbox</button>
      </div>
      {error && <p className="error">{error}</p>}
      <table>
        <thead><tr><th>Name</th><th>Website</th><th>Status</th><th>Auto-assign</th><th></th></tr></thead>
        <tbody>
          {inboxes.map((i) => (
            <tr key={i.id}>
              <td>{i.name}</td><td>{i.website_url}</td>
              <td>{i.is_enabled ? 'Enabled' : 'Disabled'}</td><td>{i.auto_assign ? 'On' : 'Off'}</td>
              <td><button onClick={() => setSelected(i)}>Edit</button></td>
            </tr>
          ))}
        </tbody>
      </table>
      {selected && (
        <InboxEditor key={selected.id || 'new'} inbox={selected} onClose={() => setSelected(null)}
          onSaved={(saved) => { load(); setSelected(saved); }} />
      )}
    </main>
  );
}

function InboxEditor({ inbox, onSaved, onClose }) {
  const [message, setMessage] = useState('');
  const [error, setError] = useState('');

  async function submit(event) {
    event.preventDefault();
    const form = new FormData(event.target);
    const body = {
      name: form.get('name'), website_url: form.get('website_url'), greeting: form.get('greeting'),
      theme_color: form.get('theme_color'),
      allowed_origins: form.get('allowed_origins').split(/[\s,]+/).filter(Boolean),
      auto_assign: form.has('auto_assign'), is_enabled: form.has('is_enabled'),
    };
    try {
      onSaved(await (inbox.id ? api('PUT', `/inboxes/${inbox.id}`, body) : api('POST', '/inboxes', body)));
      setError(''); setMessage('Saved');
    } catch (e) { setError(e.message); setMessage(''); }
  }

  async function copy() {
    try { await navigator.clipboard.writeText(inbox.snippet); setMessage('Snippet copied'); }
    catch { setMessage('Select the snippet and copy it by hand'); }
  }

  return (
    <div className="editor">
      <form className="stack" onSubmit={submit} onChange={() => setMessage('')}>
        <h2>{inbox.id ? `Edit ${inbox.name}` : 'New inbox'}</h2>
        <label>Name<input name="name" defaultValue={inbox.name} required maxLength={100} /></label>
        <label>Website URL<input name="website_url" type="url" defaultValue={inbox.website_url} required /></label>
        <label>Allowed origins, one per line
          <textarea name="allowed_origins" rows={3} defaultValue={inbox.allowed_origins.join('\n')}
            placeholder="https://www.example.com" required />
        </label>
        <label>Greeting<textarea name="greeting" rows={2} maxLength={500} defaultValue={inbox.greeting} /></label>
        <label>Theme colour<input name="theme_color" type="color" defaultValue={inbox.theme_color} /></label>
        <label className="inline"><input name="auto_assign" type="checkbox" defaultChecked={inbox.auto_assign} />Assign new chats automatically</label>
        <label className="inline"><input name="is_enabled" type="checkbox" defaultChecked={inbox.is_enabled} />Enabled</label>
        {error && <p className="error" role="alert">{error}</p>}
        <div className="row">
          <button className="primary">Save inbox</button>
          <button type="button" onClick={onClose}>Close</button>
          <span role="status">{message}</span>
        </div>
      </form>
      {inbox.id && (
        <div>
          <h2>Widget snippet</h2>
          <p>Paste this into the <code>&lt;head&gt;</code> of the website.</p>
          <pre>{inbox.snippet}</pre>
          <button onClick={copy}>Copy snippet</button>
          <PrechatEditor inboxId={inbox.id} />
        </div>
      )}
    </div>
  );
}
