import { useEffect, useState } from 'react';
import { Link, useLocation, useNavigate, useParams } from 'react-router-dom';
import { api } from '../api.js';
import LeaveGuard from '../components/LeaveGuard.jsx';
import { Menu, useToast } from '../components/overlays.jsx';
import PrechatEditor from '../components/PrechatEditor.jsx';
import { Card, Empty, Field, Icon, Loading, PageHeader, SearchBar, Switch, Tabs, usePages, validate } from '../components/ui.jsx';
import WidgetPreview from '../components/WidgetPreview.jsx';
import { textColorFor } from '../format.js';
import { useAction } from '../hooks.js';

const EMPTY = {
  name: '', website_url: 'https://', allowed_origins: [], greeting: 'Hi! How can we help?',
  theme_color: '#007a70', auto_assign: true, is_enabled: true,
};
const TABS = { settings: 'Settings', form: 'Pre-chat form', install: 'Install' };
const COLOURS = ['#007a70', '#1f6feb', '#6d4aff', '#c2185b', '#d9480f', '#1f2937'];

export default function Inboxes() {
  const { id } = useParams(); // an inbox id, "new", or nothing for the list
  const navigate = useNavigate();
  const [inboxes, setInboxes] = useState(null);
  const [error, setError] = useState('');

  const load = () => api('GET', '/inboxes').then((list) => { setInboxes(list); setError(''); }, (e) => setError(e.message));
  useEffect(() => { load(); }, [id]);

  if (!inboxes) {
    return <main className="page">{error ? <p className="error" role="alert">{error}. <button className="text" onClick={load}>Try again</button></p> : <Loading />}</main>;
  }
  if (!id) return <InboxList inboxes={inboxes} />;

  const inbox = id === 'new' ? EMPTY : inboxes.find((i) => i.id === id);
  if (!inbox) return <main className="page"><Empty icon="inbox" title="Inbox not found"><Link className="button tonal" to="/inboxes">Back to all inboxes</Link></Empty></main>;
  async function saved(result) {
    await load();
    if (!inbox.id) navigate(`/inboxes/${result.id}`, { replace: true, state: { tab: 'install' } });
  }
  return <InboxEditor key={id} inbox={inbox} onSaved={saved} />;
}

async function copySnippet(inbox, toast) {
  try { await navigator.clipboard.writeText(inbox.snippet); toast(`Snippet for ${inbox.name} copied`); }
  catch { toast('Open the inbox and copy the snippet by hand', { error: true }); }
}

function InboxList({ inboxes }) {
  const navigate = useNavigate();
  const toast = useToast();
  const [search, setSearch] = useState('');
  const text = search.trim().toLowerCase();
  const found = inboxes.filter((i) => `${i.name} ${i.website_url}`.toLowerCase().includes(text));
  const { rows, pagination, goTo } = usePages(found, 12);

  return (
    <main className="page">
      <PageHeader title="Inboxes" action={<Link className="button primary" to="/inboxes/new"><Icon name="plus" />New inbox</Link>}>
        One inbox for each website, with its own chat widget.
      </PageHeader>
      <Card>
        <div className="toolbar"><SearchBar label="Search name or website" value={search} onChange={(value) => { setSearch(value); goTo(0); }} /></div>
        {found.length === 0 && (inboxes.length
          ? <Empty icon="search" title="No inboxes found"><button className="tonal" onClick={() => setSearch('')}>Show all inboxes</button></Empty>
          : <Empty icon="inbox" title="Create your first inbox">It gives you a chat widget for your website.</Empty>
        )}
        {rows.length > 0 && (
          <table>
            <thead><tr><th>Website</th><th>Chat</th><th>New chats</th><th>Before the chat</th><th><span className="hidden">Actions</span></th></tr></thead>
            <tbody>
              {rows.map((i) => (
                <tr key={i.id}>
                  <td>
                    <span className="person">
                      <span className="tile" style={{ background: i.theme_color, color: textColorFor(i.theme_color) }}><Icon name="chat" size={22} /></span>
                      <span><strong>{i.name}</strong><small>{i.website_url}</small></span>
                    </span>
                  </td>
                  <td data-label="Chat"><span className={i.is_enabled ? 'pill enabled' : 'pill deactivated'}>{i.is_enabled ? 'Enabled' : 'Disabled'}</span></td>
                  <td data-label="New chats">{i.auto_assign ? 'Assigned automatically' : 'Wait in the queue'}</td>
                  <td data-label="Before the chat">{i.prechat_enabled ? 'Pre-chat form' : 'No questions'}</td>
                  <td className="end">
                    <Link className="button tonal" to={`/inboxes/${i.id}`} aria-label={`Edit ${i.name}`}><Icon name="edit" size={18} />Edit</Link>
                    <Menu label={`More actions for ${i.name}`} items={[
                      { label: 'Copy snippet', icon: 'copy', onSelect: () => copySnippet(i, toast) },
                      { label: 'Pre-chat form', icon: 'edit', onSelect: () => navigate(`/inboxes/${i.id}`, { state: { tab: 'form' } }) },
                      { label: 'Open website', icon: 'globe', onSelect: () => window.open(i.website_url, '_blank', 'noopener') },
                    ]}><Icon name="more" /></Menu>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
        {pagination}
      </Card>
      {inboxes.length < 4 && (
        <ol className="card guide" aria-label="How to connect a website">
          <li><strong>Create an inbox</strong><p>One for each website. Choose its name, colour and greeting.</p></li>
          <li><strong>Add the snippet</strong><p>Copy one line of code into the pages that should show the chat.</p></li>
          <li><strong>Give agents access</strong><p>On the Agents page, choose who answers the chats of this inbox.</p></li>
        </ol>
      )}
    </main>
  );
}

/* A colour as text, as a picker and as ready choices, always the same value. */
function ColourField({ id, value, onChange, ...props }) {
  return (
    <div className="colour-field">
      <input {...props} id={id} name="theme_color" value={value} maxLength={7} required pattern="#[0-9a-fA-F]{6}" title="Six digits after #, for example #007a70"
        onChange={(e) => onChange(e.target.value)} />
      <input type="color" aria-label="Pick a colour" value={/^#[0-9a-f]{6}$/i.test(value) ? value : '#000000'} onChange={(e) => onChange(e.target.value)} />
      <span>
        {COLOURS.map((c) => <button key={c} type="button" aria-label={`Use ${c}`} aria-pressed={c === value.toLowerCase()} style={{ background: c }} onClick={() => onChange(c)} />)}
      </span>
    </div>
  );
}

function InboxEditor({ inbox, onSaved }) {
  const toast = useToast();
  const [tab, setTab] = useState(useLocation().state?.tab || 'settings');
  const [version, setVersion] = useState(0); // a new number throws the typed values away
  const [errors, setErrors] = useState({});
  const [draft, setDraft] = useState(inbox); // what the preview shows, also before saving
  const [colour, setColour] = useState(inbox.theme_color);
  const [form, setForm] = useState(inbox.id ? null : { enabled: false, fields: [] }); // null until it is loaded
  const [dirty, setDirty] = useState([]); // tabs with unsaved changes
  const { busy, error, run } = useAction();
  const mark = (name, on) => setDirty((old) => (old.includes(name) === on ? old : on ? [...old, name] : old.filter((n) => n !== name)));

  function submit(event) {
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
    run(async () => {
      const result = await (inbox.id ? api('PUT', `/inboxes/${inbox.id}`, body) : api('POST', '/inboxes', body));
      mark('settings', false);
      toast(inbox.id ? 'Inbox saved' : 'Inbox created. Next, add the snippet to the website');
      await onSaved(result);
    });
  }
  function discard() {
    setVersion(version + 1);
    setDraft(inbox);
    setColour(inbox.theme_color);
    setErrors({});
    mark('settings', false);
  }

  return (
    <main className="page">
      <Link className="back" to="/inboxes"><Icon name="back" size={18} />All inboxes</Link>
      <PageHeader title={inbox.id ? inbox.name : 'New inbox'}
        action={inbox.id && <button onClick={() => copySnippet(inbox, toast)}><Icon name="copy" />Copy snippet</button>}>
        {inbox.id ? inbox.website_url : 'Save the settings to get the snippet for your website.'}
      </PageHeader>
      {inbox.id && <Tabs items={TABS} value={tab} onChange={setTab} marked={dirty} />}
      <div className="editor">
        {/* All tabs stay in the page, so switching never loses unsaved changes. */}
        <form key={version} className="stack" hidden={tab !== 'settings'} onSubmit={submit} noValidate
          onChange={(e) => { setDraft({ ...draft, ...Object.fromEntries(new FormData(e.currentTarget)) }); mark('settings', true); }}>
          <Card title="Look" note="What visitors see.">
            <div className="form-grid">
              <Field label="Name" hint="Shown at the top of the chat." error={errors.name}><input name="name" defaultValue={inbox.name} required maxLength={100} /></Field>
              <Field label="Theme colour" hint="Header, button and message bubbles." error={errors.theme_color}>
                <ColourField value={colour} onChange={(value) => { setColour(value); mark('settings', true); }} />
              </Field>
            </div>
            <Field label="Greeting" hint="The first thing visitors read."><textarea name="greeting" rows={2} maxLength={500} defaultValue={inbox.greeting} /></Field>
          </Card>
          <Card title="Website" note="The chat works only where you allow it.">
            <Field label="Website URL" error={errors.website_url}><input name="website_url" type="url" defaultValue={inbox.website_url} required /></Field>
            <Field label="Allowed origins" hint="Every address that may show the chat, one per line. Include https://" error={errors.allowed_origins}>
              <textarea name="allowed_origins" rows={3} defaultValue={inbox.allowed_origins.join('\n')} placeholder="https://www.example.com" required />
            </Field>
          </Card>
          <Card title="Behaviour">
            <Switch name="auto_assign" label="Assign new chats automatically" hint="Online agents take turns." defaultChecked={inbox.auto_assign} />
            <Switch name="is_enabled" label="Chat is enabled" hint="When off, visitors cannot start new chats." defaultChecked={inbox.is_enabled} />
          </Card>
          <div className="save-bar">
            {error ? <p className="error" role="alert">{error}</p> : <p className="muted">{dirty.includes('settings') ? 'You have unsaved changes.' : inbox.id ? 'All changes are saved.' : ''}</p>}
            {inbox.id && dirty.includes('settings') && <button type="button" className="text" onClick={discard}>Discard</button>}
            <button className="primary" disabled={busy || (inbox.id && !dirty.includes('settings'))}>{busy ? 'Saving…' : inbox.id ? 'Save inbox' : 'Create inbox'}</button>
          </div>
        </form>
        {inbox.id && (
          <>
            <div hidden={tab !== 'form'}><PrechatEditor inboxId={inbox.id} onChange={setForm} onDirty={(on) => mark('form', on)} /></div>
            <div className="stack" hidden={tab !== 'install'}>
              <Card title="Add the chat to your website" note="It takes one line of code.">
                <ol className="steps">
                  <li>Copy this snippet.<pre>{inbox.snippet}</pre><button className="primary" onClick={() => copySnippet(inbox, toast)}><Icon name="copy" />Copy snippet</button></li>
                  <li>Paste it into the <code>&lt;head&gt;</code> of every page that should show the chat.</li>
                  <li>Open your website. The chat button appears in the corner. It works only on {inbox.allowed_origins.join(', ')}</li>
                </ol>
              </Card>
            </div>
          </>
        )}
        <WidgetPreview name={draft.name} greeting={draft.greeting} color={colour} form={form} />
      </div>
      <LeaveGuard dirty={dirty.length > 0} />
    </main>
  );
}
