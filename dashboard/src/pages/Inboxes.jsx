import { useEffect, useState } from 'react';
import { Link, useLocation, useNavigate, useParams } from 'react-router-dom';
import { api } from '../api.js';
import PrechatEditor from '../components/PrechatEditor.jsx';
import { Empty, Field, Icon, Loading, PageHeader, SearchBar, Switch, Tabs, usePages, useToast, validate } from '../components/ui.jsx';
import WidgetPreview from '../components/WidgetPreview.jsx';

const EMPTY = {
  name: '', website_url: 'https://', allowed_origins: [], greeting: 'Hi! How can we help?',
  theme_color: '#0a6473', auto_assign: true, is_enabled: true,
};
const TABS = { settings: 'Settings', install: 'Install', form: 'Pre-chat form' };

export default function Inboxes() {
  const { id } = useParams(); // an inbox id, "new", or nothing for the list
  const navigate = useNavigate();
  const [inboxes, setInboxes] = useState(null);
  const [error, setError] = useState('');

  const load = () => api('GET', '/inboxes').then(setInboxes, (e) => setError(e.message));
  useEffect(() => { load(); }, []);

  if (!inboxes) return <main className="page">{error ? <p className="error" role="alert">{error}</p> : <Loading />}</main>;
  if (!id) return <InboxList inboxes={inboxes} />;

  const inbox = id === 'new' ? EMPTY : inboxes.find((i) => i.id === id);
  if (!inbox) return <main className="page"><Empty icon="inbox" title="Inbox not found"><Link to="/inboxes">Back to all inboxes</Link></Empty></main>;
  async function saved(result) {
    await load();
    if (!inbox.id) navigate(`/inboxes/${result.id}`, { replace: true, state: { tab: 'install' } });
  }
  return <InboxEditor key={id} inbox={inbox} onSaved={saved} />;
}

function InboxList({ inboxes }) {
  const navigate = useNavigate();
  const [search, setSearch] = useState('');
  const text = search.trim().toLowerCase();
  const found = inboxes.filter((i) => `${i.name} ${i.website_url}`.toLowerCase().includes(text));
  const { rows, pagination } = usePages(found);

  return (
    <main className="page">
      <PageHeader title="Inboxes" action={<button className="primary" onClick={() => navigate('/inboxes/new')}><Icon name="plus" />New inbox</button>}>
        One inbox for each website, with its own chat widget.
      </PageHeader>
      <div className="toolbar"><SearchBar label="Search name or website" value={search} onChange={setSearch} /></div>
      {found.length === 0
        ? <Empty icon="inbox" title="No inboxes found">{inboxes.length ? 'Try another name or website.' : 'Create one to get a chat widget for your website.'}</Empty>
        : (
          <table>
            <thead><tr><th>Name</th><th>Status</th><th>New chats</th><th>Pre-chat form</th><th></th></tr></thead>
            <tbody>
              {rows.map((i) => (
                <tr key={i.id}>
                  <td>
                    <span className="person">
                      <i className="swatch" style={{ background: i.theme_color }} aria-hidden="true" />
                      <span><strong>{i.name}</strong><small>{i.website_url}</small></span>
                    </span>
                  </td>
                  <td data-label="Status"><span className={`pill ${i.is_enabled ? 'enabled' : 'disabled'}`}>{i.is_enabled ? 'Enabled' : 'Disabled'}</span></td>
                  <td data-label="New chats">{i.auto_assign ? 'Assigned automatically' : 'Wait in the queue'}</td>
                  <td data-label="Pre-chat form">{i.prechat_enabled ? 'On' : 'Off'}</td>
                  <td className="end"><button onClick={() => navigate(`/inboxes/${i.id}`)}><Icon name="edit" />Edit</button></td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      {pagination}
    </main>
  );
}

function InboxEditor({ inbox, onSaved }) {
  const toast = useToast();
  const [tab, setTab] = useState(useLocation().state?.tab || 'settings');
  const [errors, setErrors] = useState({});
  const [draft, setDraft] = useState(inbox); // what the preview shows, also before saving
  const [form, setForm] = useState({ enabled: false, fields: [] });

  async function submit(event) {
    event.preventDefault();
    const found = validate(event.target);
    setErrors(found);
    if (Object.keys(found).length) return;
    const data = new FormData(event.target);
    const body = {
      name: data.get('name'), website_url: data.get('website_url'), greeting: data.get('greeting'),
      theme_color: data.get('theme_color'),
      allowed_origins: data.get('allowed_origins').split(/[\s,]+/).filter(Boolean),
      auto_assign: data.has('auto_assign'), is_enabled: data.has('is_enabled'),
    };
    try {
      const result = await (inbox.id ? api('PUT', `/inboxes/${inbox.id}`, body) : api('POST', '/inboxes', body));
      toast(inbox.id ? 'Inbox saved' : 'Inbox created. Next, add the snippet to the website');
      await onSaved(result);
    } catch (e) { setErrors({ form: e.message }); }
  }

  async function copy() {
    try { await navigator.clipboard.writeText(inbox.snippet); toast('Snippet copied'); }
    catch { toast('Select the snippet and copy it by hand', 'error'); }
  }

  return (
    <main className="page">
      <Link className="back" to="/inboxes"><Icon name="back" size={18} />All inboxes</Link>
      <PageHeader title={inbox.id ? inbox.name : 'New inbox'}>{inbox.id ? inbox.website_url : 'Save the settings to get the snippet for your website.'}</PageHeader>
      {inbox.id && <Tabs items={TABS} value={tab} onChange={setTab} />}
      <div className="editor">
        {/* All tabs stay in the page, so switching never loses unsaved changes. */}
        <form className="stack" hidden={tab !== 'settings'} onSubmit={submit} noValidate
          onChange={(e) => setDraft({ ...draft, ...Object.fromEntries(new FormData(e.currentTarget)) })}>
          <Field label="Name" hint="Visitors see this at the top of the chat." error={errors.name}><input name="name" defaultValue={inbox.name} required maxLength={100} /></Field>
          <Field label="Website URL" error={errors.website_url}><input name="website_url" type="url" defaultValue={inbox.website_url} required /></Field>
          <Field label="Allowed origins" hint="One per line. The chat only works on these websites." error={errors.allowed_origins}>
            <textarea name="allowed_origins" rows={3} defaultValue={inbox.allowed_origins.join('\n')} placeholder="https://www.example.com" required />
          </Field>
          <Field label="Greeting"><textarea name="greeting" rows={2} maxLength={500} defaultValue={inbox.greeting} /></Field>
          <Field label="Theme colour"><input name="theme_color" type="color" defaultValue={inbox.theme_color} /></Field>
          <Switch name="auto_assign" label="Assign new chats automatically" hint="Online agents take turns." defaultChecked={inbox.auto_assign} />
          <Switch name="is_enabled" label="Enabled" hint="When off, visitors cannot start new chats." defaultChecked={inbox.is_enabled} />
          {errors.form && <p className="error" role="alert">{errors.form}</p>}
          <div className="actions start"><button className="primary">{inbox.id ? 'Save inbox' : 'Create inbox'}</button></div>
        </form>
        {inbox.id && (
          <>
            <section className="stack" hidden={tab !== 'install'}>
              <h2>Add the chat to your website</h2>
              <p>Paste this line into the <code>&lt;head&gt;</code> of every page that should show the chat.</p>
              <pre>{inbox.snippet}</pre>
              <div><button className="primary" onClick={copy}><Icon name="copy" />Copy snippet</button></div>
              <p className="muted">It works only on: {inbox.allowed_origins.join(', ')}</p>
            </section>
            <div hidden={tab !== 'form'}><PrechatEditor inboxId={inbox.id} onChange={setForm} /></div>
          </>
        )}
        <WidgetPreview name={draft.name} greeting={draft.greeting} color={draft.theme_color} form={form} />
      </div>
    </main>
  );
}
