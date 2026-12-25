import { useEffect, useState } from 'react';
import { api } from '../api.js';
import { Confirm, Dialog, Menu, useToast } from '../components/overlays.jsx';
import { Card, Empty, Field, Icon, Loading, PageHeader, SearchBar, usePages, validate } from '../components/ui.jsx';
import { useAction } from '../hooks.js';

const EMPTY = { title: '', body: '' };

export default function CannedReplies({ limit }) {
  const toast = useToast();
  const [replies, setReplies] = useState(null);
  const [search, setSearch] = useState('');
  const [selected, setSelected] = useState(null); // a reply, EMPTY for a new one, or null
  const [deleting, setDeleting] = useState(null);
  const [error, setError] = useState('');

  const load = () => api('GET', '/canned-replies').then((list) => { setReplies(list); setError(''); }, (e) => setError(e.message));
  useEffect(() => { load(); }, []);

  const text = search.trim().toLowerCase();
  const found = (replies || []).filter((r) => `${r.title} ${r.body}`.toLowerCase().includes(text));
  const { rows, pagination, goTo } = usePages(found, 10);
  const newButton = <button className="primary" disabled={!replies} onClick={() => setSelected(EMPTY)}><Icon name="plus" />New reply</button>;

  async function saved(reply) {
    await load();
    setSelected(null);
    toast(`${reply.title} saved`);
  }
  async function remove() {
    await api('DELETE', `/canned-replies/${deleting.id}`);
    await load();
    setDeleting(null);
    toast(`${deleting.title} deleted`);
  }

  return (
    <main className="page">
      <PageHeader title="Canned replies" action={newButton}>
        Ready-made answers for your team. Agents find them next to the reply box.
      </PageHeader>
      <Card>
        <div className="toolbar"><SearchBar label="Search title or text" value={search} onChange={(value) => { setSearch(value); goTo(0); }} /></div>
        {error && <p className="error" role="alert">{error}. <button className="text" onClick={load}>Try again</button></p>}
        {!replies && !error && <Loading />}
        {replies && found.length === 0 && (replies.length
          ? <Empty icon="search" title="No replies found"><button className="tonal" onClick={() => setSearch('')}>Show all replies</button></Empty>
          : <Empty icon="bolt" title="Write your first canned reply">For questions that come again and again, such as your opening hours.</Empty>
        )}
        {rows.length > 0 && (
          <table className="reply-table">
            <thead><tr><th>Title</th><th>Text</th><th><span className="hidden">Actions</span></th></tr></thead>
            <tbody>
              {rows.map((r) => (
                <tr key={r.id}>
                  <td><strong>{r.title}</strong></td>
                  <td><p>{r.body}</p></td>
                  <td className="end">
                    <button className="tonal" onClick={() => setSelected(r)} aria-label={`Edit ${r.title}`}><Icon name="edit" size={18} />Edit</button>
                    <Menu label={`More actions for ${r.title}`} items={[
                      { label: 'Delete', icon: 'trash', danger: true, onSelect: () => setDeleting(r) },
                    ]}><Icon name="more" /></Menu>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
        {pagination}
      </Card>
      {selected && (
        <Dialog title={selected.id ? 'Edit canned reply' : 'New canned reply'} icon="bolt" tone="amber" onClose={() => setSelected(null)}>
          <ReplyForm reply={selected} limit={limit} onClose={() => setSelected(null)} onSaved={saved} />
        </Dialog>
      )}
      {deleting && (
        <Confirm title={`Delete ${deleting.title}?`} action="Delete reply" onClose={() => setDeleting(null)} onConfirm={remove}>
          Messages that were sent with it stay as they are. This cannot be undone.
        </Confirm>
      )}
    </main>
  );
}

function ReplyForm({ reply, limit, onSaved, onClose }) {
  const [errors, setErrors] = useState({});
  const { busy, error, run } = useAction();

  function submit(event) {
    event.preventDefault();
    const found = validate(event.target);
    setErrors(found);
    if (Object.keys(found).length) return;
    const body = Object.fromEntries(new FormData(event.target));
    run(async () => onSaved(await (reply.id ? api('PUT', `/canned-replies/${reply.id}`, body) : api('POST', '/canned-replies', body))));
  }

  return (
    <form className="stack" onSubmit={submit} noValidate>
      <Field label="Title" hint="Only your team sees it, for example: Opening hours" error={errors.title}>
        <input name="title" defaultValue={reply.title} required maxLength={100} autoFocus />
      </Field>
      <Field label="Text" hint="Agents can still change it before they send it." error={errors.body}>
        <textarea name="body" rows={6} defaultValue={reply.body} required maxLength={limit} />
      </Field>
      {error && <p className="error boxed" role="alert">{error}</p>}
      <div className="actions">
        <button type="button" className="text" onClick={onClose}>Cancel</button>
        <button className="primary" disabled={busy}>{busy ? 'Saving…' : 'Save reply'}</button>
      </div>
    </form>
  );
}
