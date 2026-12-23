import { useEffect, useState } from 'react';
import { api } from '../api.js';
import { capital } from '../format.js';
import { useAction } from '../hooks.js';
import { Dialog, useToast } from './overlays.jsx';
import { Availability, Avatar, Empty, Field, Loading, SearchBar } from './ui.jsx';

const ORDER = { online: 0, busy: 1, offline: 2 };

/* Pick a person, add a note if you like, done. With no owner yet it is an assignment. */
export default function TransferDialog({ conversation, user, onDone, onClose }) {
  const toast = useToast();
  const { busy, error, run } = useAction();
  const [people, setPeople] = useState(null);
  const [failed, setFailed] = useState('');
  const [search, setSearch] = useState('');
  const [target, setTarget] = useState(null);
  const [note, setNote] = useState('');
  const owner = conversation.assignee;
  const verb = owner ? 'Transfer' : 'Assign';

  useEffect(() => {
    api('GET', `/conversations/${conversation.id}/transfer-targets`).then((all) => setPeople(
      all.filter((p) => p.id !== owner?.id).sort((a, b) => ORDER[a.availability] - ORDER[b.availability]),
    ), (e) => setFailed(e.message));
  }, []);

  function submit(event) {
    event.preventDefault();
    run(async () => {
      onDone(await api('POST', `/conversations/${conversation.id}/transfer`, { target_id: target.id, note: note.trim() }));
      toast(`${owner ? 'Transferred' : 'Assigned'} to ${target.id === user.id ? 'you' : target.name}`);
    });
  }

  const shown = people?.filter((p) => p.name.toLowerCase().includes(search.trim().toLowerCase()));
  return (
    <Dialog title={`${verb} this chat`} icon="transfer" onClose={onClose}>
      <form className="stack" onSubmit={submit}>
        {people?.length > 6 && <SearchBar label="Search by name" value={search} onChange={setSearch} />}
        {failed && <p className="error" role="alert">{failed}</p>}
        {!people && !failed && <Loading rows={3} />}
        {people?.length === 0 && <Empty icon="people" title="Nobody else can take this chat">Give another agent access to this inbox first.</Empty>}
        {people?.length > 0 && shown.length === 0 && <p className="muted">No one with that name.</p>}
        <div className="people" role="radiogroup" aria-label="Person">
          {shown?.map((p) => (
            <label key={p.id}>
              <input type="radio" name="target" checked={target?.id === p.id} onChange={() => setTarget(p)} />
              <Avatar name={p.name} />
              <span><strong>{p.name}{p.id === user.id && ' (you)'}</strong><small>{capital(p.role)}</small></span>
              <Availability value={p.availability} />
            </label>
          ))}
        </div>
        {target?.availability === 'offline' && target.id !== user.id && (
          <p className="hint">{target.name} is offline and will see the chat after signing in.</p>
        )}
        {people?.length > 0 && (
          <Field label="Internal note (optional)" hint="Only your team can see this.">
            <textarea rows={2} maxLength={1000} value={note} onChange={(e) => setNote(e.target.value)} />
          </Field>
        )}
        {error && <p className="error" role="alert">{error}</p>}
        <div className="actions">
          <button type="button" className="text" onClick={onClose}>Cancel</button>
          <button className="primary" disabled={!target || busy}>{busy ? 'Please wait…' : target ? `${verb} to ${target.id === user.id ? 'me' : target.name}` : verb}</button>
        </div>
      </form>
    </Dialog>
  );
}
