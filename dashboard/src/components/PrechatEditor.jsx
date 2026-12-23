import { useEffect, useState } from 'react';
import { api, newId } from '../api.js';
import { Card, Empty, Icon, IconButton, Loading, Switch, useToast } from './ui.jsx';

const TYPES = { text: 'Text', email: 'Email', phone: 'Phone', dropdown: 'Dropdown', textarea: 'Long text' };

/* Edits a local copy of the form and saves it whole. `key` identifies rows that have no id yet.
 * `onChange` reports every edit, for the preview. */
export default function PrechatEditor({ inboxId, onChange }) {
  const toast = useToast();
  const [enabled, setEnabled] = useState(false);
  const [fields, setFields] = useState(null);
  const [error, setError] = useState('');

  function show(form) {
    setEnabled(form.enabled);
    setFields(form.fields.map((f) => ({ ...f, key: f.id, options: f.options.join('\n') })));
  }
  useEffect(() => {
    api('GET', `/inboxes/${inboxId}/prechat-form`).then(show, (e) => setError(e.message));
  }, [inboxId]);
  useEffect(() => { if (fields) onChange({ enabled, fields }); }, [enabled, fields]);

  const edit = (index, change) => setFields(fields.map((f, i) => (i === index ? { ...f, ...change } : f)));
  function move(index, by) {
    const next = [...fields];
    [next[index], next[index + by]] = [next[index + by], next[index]];
    setFields(next);
  }

  async function save(event) {
    event.preventDefault();
    const body = {
      enabled,
      fields: fields.map(({ key, options, ...f }) => ({
        ...f, options: f.type === 'dropdown' ? options.split('\n').map((o) => o.trim()).filter(Boolean) : [],
      })),
    };
    try { show(await api('PUT', `/inboxes/${inboxId}/prechat-form`, body)); setError(''); toast('Form saved'); }
    catch (e) { setError(e.message); }
  }

  if (!fields) return error ? <p className="error" role="alert">{error}</p> : <Loading />;
  return (
    <form className="stack" onSubmit={save}>
      <Card title="Questions before the chat" note="Changes show in the widget as soon as you save.">
        <Switch label="Ask visitors to fill in this form first" hint="When off, the first message starts the chat."
          checked={enabled} onChange={(e) => setEnabled(e.target.checked)} />
        {fields.length === 0 && <Empty icon="edit" title="No fields yet">Add the first question for your visitors.</Empty>}
        {fields.map((f, i) => (
          <fieldset key={f.key} className="form-field">
            <legend className="hidden">Field {i + 1}</legend>
            <div className="form-field-row">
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
            <div className="form-field-row">
              <label className="choice"><input type="checkbox" checked={f.required} onChange={(e) => edit(i, { required: e.target.checked })} />Required</label>
              <span className="spacer" />
              <IconButton icon="up" label="Move up" disabled={i === 0} onClick={() => move(i, -1)} />
              <IconButton icon="down" label="Move down" disabled={i === fields.length - 1} onClick={() => move(i, 1)} />
              <IconButton icon="trash" label="Remove" onClick={() => setFields(fields.filter((_, n) => n !== i))} />
            </div>
          </fieldset>
        ))}
        <div>
          <button type="button" className="tonal" onClick={() => setFields([...fields, { key: newId(), label: '', type: 'text', required: false, options: '' }])}>
            <Icon name="plus" />Add field
          </button>
        </div>
      </Card>
      {error && <p className="error" role="alert">{error}</p>}
      <div className="actions start"><button className="primary">Save form</button></div>
    </form>
  );
}
