import { useEffect, useState } from 'react';
import { api, newId } from '../api.js';
import { useAction } from '../hooks.js';
import { Select, useToast } from './overlays.jsx';
import { Card, Empty, Icon, IconButton, Loading, Switch } from './ui.jsx';

const TYPES = Object.entries({ text: 'Text', email: 'Email', phone: 'Phone', dropdown: 'Dropdown', textarea: 'Long text' })
  .map(([value, label]) => ({ value, label }));

/* Edits a local copy of the form and saves it whole. `key` identifies rows that have no id yet.
 * `onChange` reports every edit, for the preview. */
export default function PrechatEditor({ inboxId, onChange, onDirty }) {
  const toast = useToast();
  const [saved, setSaved] = useState(null); // the form as the server has it
  const [enabled, setEnabled] = useState(false);
  const [fields, setFields] = useState(null);
  const [failed, setFailed] = useState('');
  const { busy, error, run } = useAction();

  function show(form) {
    const loaded = form.fields.map((f) => ({ ...f, key: f.id, options: f.options.join('\n') }));
    setSaved({ enabled: form.enabled, fields: loaded });
    setEnabled(form.enabled);
    setFields(loaded);
  }
  useEffect(() => {
    api('GET', `/inboxes/${inboxId}/prechat-form`).then(show, (e) => setFailed(e.message));
  }, [inboxId]);
  const dirty = Boolean(fields) && JSON.stringify({ enabled, fields }) !== JSON.stringify(saved);
  useEffect(() => { if (fields) onChange({ enabled, fields }); }, [enabled, fields]);
  useEffect(() => { onDirty(dirty); }, [dirty]);

  const edit = (index, change) => setFields(fields.map((f, i) => (i === index ? { ...f, ...change } : f)));
  function move(index, by) {
    const next = [...fields];
    [next[index], next[index + by]] = [next[index + by], next[index]];
    setFields(next);
  }

  function save(event) {
    event.preventDefault();
    const body = {
      enabled,
      fields: fields.map(({ key, options, ...f }) => ({
        ...f, options: f.type === 'dropdown' ? options.split('\n').map((o) => o.trim()).filter(Boolean) : [],
      })),
    };
    run(async () => {
      show(await api('PUT', `/inboxes/${inboxId}/prechat-form`, body));
      toast('Form saved. Visitors see it from now on');
    });
  }

  if (!fields) return failed ? <p className="error" role="alert">{failed}</p> : <Loading />;
  return (
    <form className="stack" onSubmit={save}>
      <Card title="Questions before the chat" note="Visitors answer these, then the chat starts.">
        <Switch label="Ask visitors to fill in this form first" hint="When off, the first message starts the chat."
          checked={enabled} onChange={(e) => setEnabled(e.target.checked)} />
        {fields.length === 0 && <Empty icon="edit" title="No questions yet">Add the first question for your visitors.</Empty>}
        {fields.map((f, i) => (
          <fieldset key={f.key} className="form-field">
            <legend className="hidden">Question {i + 1}</legend>
            <div className="form-field-row">
              <span className="number" aria-hidden="true">{i + 1}</span>
              <input aria-label="Label" placeholder="Question, for example: Name" value={f.label} required maxLength={100}
                onChange={(e) => edit(i, { label: e.target.value })} />
              <Select label="Type" value={f.type} options={TYPES} onChange={(type) => edit(i, { type })} />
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
            <Icon name="plus" />Add question
          </button>
        </div>
      </Card>
      <div className="save-bar">
        {error ? <p className="error" role="alert">{error}</p> : <p className="muted">{dirty ? 'You have unsaved changes.' : 'All changes are saved.'}</p>}
        {dirty && <button type="button" className="text" onClick={() => { setEnabled(saved.enabled); setFields(saved.fields); }}>Discard</button>}
        <button className="primary" disabled={busy || !dirty}>{busy ? 'Saving…' : 'Save form'}</button>
      </div>
    </form>
  );
}
