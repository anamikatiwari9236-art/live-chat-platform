import { useEffect, useState } from 'react';
import { api } from '../api.js';

/* Assigns an unowned conversation, or transfers it to someone else with an optional note. */
export default function TransferForm({ conversation, user, onTransfer }) {
  const [staff, setStaff] = useState([]);
  const [target, setTarget] = useState('');
  const [note, setNote] = useState('');
  const owner = conversation.assignee;

  const load = () => api('GET', `/conversations/${conversation.id}/transfer-targets`).then(setStaff, () => {});
  useEffect(() => { load(); }, []);

  async function submit(event) {
    event.preventDefault();
    if (await onTransfer(target, note)) { setTarget(''); setNote(''); }
  }

  return (
    <form className="stack" onSubmit={submit}>
      {owner?.id !== user.id && (
        <button type="button" onClick={() => onTransfer(user.id, '')}>Assign to me</button>
      )}
      <label>
        {owner ? 'Transfer to' : 'Assign to'}
        <select value={target} onChange={(e) => setTarget(e.target.value)} onFocus={load} required>
          <option value="">Choose…</option>
          {staff.filter((s) => s.id !== owner?.id).map((s) => (
            <option key={s.id} value={s.id}>{s.name} ({s.role}, {s.availability})</option>
          ))}
        </select>
      </label>
      <label>Internal note (optional)
        <textarea rows={2} maxLength={1000} value={note} onChange={(e) => setNote(e.target.value)} />
      </label>
      <button disabled={!target}>{owner ? 'Transfer' : 'Assign'}</button>
    </form>
  );
}
