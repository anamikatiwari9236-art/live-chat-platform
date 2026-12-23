import { useEffect, useState } from 'react';
import { api, newId } from '../api.js';

const TYPES = { text: 'Text', email: 'Email', phone: 'Phone', dropdown: 'Dropdown', textarea: 'Long text' };

/* Edits a local copy of the form and saves it whole. `key` identifies rows that have no id yet. */
export default function PrechatEditor({ inboxId }) {
  const [enabled, setEnabled] = useState(false);
  const [fields, setFields] = useState(null);
  const [message, setMessage] = useState('');
  const [error, setError] = useState('');

  function show(form) {
    setEnabled(form.enabled);
    setFields(form.fields.map((f) => ({ ...f, key: f.id, options: f.options.join('\n') })));
  }
  useEffect(() => {
    api('GET', `/inboxes/${inboxId}/prechat-form`).then(show, (e) => setError(e.message));
  }, [inboxId]);

  function update(next) { setFields(next); setMessage(''); }
  const edit = (index, change) => update(fields.map((f, i) => (i === index ? { ...f, ...change } : f)));
  function move(index, by) {
    const next = [...fields];
    [next[index], next[index + by]] = [next[index + by], next[index]];
    update(next);
  }

  async function save(event) {
    event.preventDefault();
    const body = {
      enabled,
      fields: fields.map(({ key, options, ...f }) => ({
        ...f, options: f.type === 'dropdown' ? options.split('\n').map((o) => o.trim()).filter(Boolean) : [],
      })),
    };
    try { show(await api('PUT', `/inboxes/${inboxId}/prechat-form`, body)); setError(''); setMessage('Saved'); }
    catch (e) { setError(e.message); setMessage(''); }
  }

  if (!fields) return <p className="error">{error}</p>;
  return (
    <form className="stack" onSubmit={save}>
      <h2>Pre-chat form</h2>
      <label className="inline">
        <input type="checkbox" checked={enabled} onChange={(e) => { setEnabled(e.target.checked); setMessage(''); }} />
        Ask visitors to fill in this form first
      </label>
      {fields.map((f, i) => (
        <fieldset key={f.key}>
          <legend>Field {i + 1}</legend>
          <div className="row">
            <input aria-label="Label" placeholder="Label" value={f.label} required maxLength={100}
              onChange={(e) => edit(i, { label: e.target.value })} />
            <select aria-label="Type" value={f.type} onChange={(e) => edit(i, { type: e.target.value })}>
              {Object.entries(TYPES).map(([value, label]) => <option key={value} value={value}>{label}</option>)}
            </select>
          </div>
          {f.type === 'dropdown' && (
            <textarea aria-label="Options, one per line" placeholder="Options, one per line" rows={3} required
              value={f.options} onChange={(e) => edit(i, { options: e.target.value })} />
          )}
          <div className="row">
            <label className="inline">
              <input type="checkbox" checked={f.required} onChange={(e) => edit(i, { required: e.target.checked })} />Required
            </label>
            <span className="spacer" />
            <button type="button" disabled={i === 0} onClick={() => move(i, -1)}>Move up</button>
            <button type="button" disabled={i === fields.length - 1} onClick={() => move(i, 1)}>Move down</button>
            <button type="button" onClick={() => update(fields.filter((_, n) => n !== i))}>Remove</button>
          </div>
        </fieldset>
      ))}
      {error && <p className="error" role="alert">{error}</p>}
      <div className="row">
        <button type="button" onClick={() => update([...fields, { key: newId(), label: '', type: 'text', required: false, options: '' }])}>Add field</button>
        <button className="primary">Save form</button>
        <span role="status">{message}</span>
      </div>
    </form>
  );
}
