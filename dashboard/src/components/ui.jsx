/* The shared building blocks. Pages use these, so every screen looks and behaves the same. */
import { cloneElement, useId, useState } from 'react';
import { capital } from '../format.js';

// Line icons on a 24 x 24 grid, drawn in the current text colour.
const ICONS = {
  back: 'M14.5 5.5L8 12l6.5 6.5',
  bolt: 'M13 3L5 13.5h6L10 21l9-11.5h-6.5L13 3Z',
  chart: 'M5.5 20v-7M12 20V4M18.5 20v-11',
  chat: 'M4 5h16v11H10l-6 4V5ZM8.5 9.5h7M8.5 12.5h4',
  check: 'M5 12.5l4.5 4.5L19 7.5',
  chevron: 'M7 10l5 5 5-5',
  close: 'M6 6l12 12M18 6L6 18',
  copy: 'M9 9h11v11H9V9ZM15 9V4H4v11h5',
  down: 'M12 5v13.5M6 13l6 6 6-6',
  edit: 'M4 20l1-4L16 5l3 3L8 19l-4 1Z',
  clock: 'M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18ZM12 7.5V12l3 2',
  code: 'M8.5 7L3.5 12l5 5M15.5 7l5 5-5 5',
  exit: 'M10 4H5v16h5M15.5 16l4-4-4-4M19 12H9.5',
  eye: 'M2.5 12S6 5.5 12 5.5 21.5 12 21.5 12 18 18.5 12 18.5 2.5 12 2.5 12ZM12 15a3 3 0 1 0 0-6 3 3 0 0 0 0 6Z',
  globe: 'M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18ZM3.5 12h17M12 3c5 5.5 5 12.5 0 18-5-5.5-5-12.5 0-18Z',
  home: 'M4 11l8-7 8 7v9h-5.5v-6h-5v6H4v-9Z',
  inbox: 'M3 13h5l1.5 3h5l1.5-3h5M6 5h12l3 8v6H3v-6l3-8Z',
  info: 'M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18ZM12 11v5.5M12 7.5v.5',
  lock: 'M6 11h12v9H6v-9ZM8.5 11V8a3.5 3.5 0 0 1 7 0v3',
  mail: 'M3.5 6h17v12h-17V6ZM4 6.5l8 6.5 8-6.5',
  more: 'M5 12a.7 .7 0 1 0 1.4 0 .7 .7 0 1 0-1.4 0M11.3 12a.7 .7 0 1 0 1.4 0 .7 .7 0 1 0-1.4 0M17.6 12a.7 .7 0 1 0 1.4 0 .7 .7 0 1 0-1.4 0',
  people: 'M2.5 20a6.5 6.5 0 0 1 13 0M9 11a3.5 3.5 0 1 0 0-7 3.5 3.5 0 0 0 0 7ZM16 4.3a3.5 3.5 0 0 1 0 6.4M18 14.5a6.5 6.5 0 0 1 3.5 5.5',
  plus: 'M12 5v14M5 12h14',
  power: 'M12 3.5V12M7 6.5a8 8 0 1 0 10 0',
  screen: 'M3.5 5h17v11h-17V5ZM9 20h6M12 16v4',
  search: 'M11 18a7 7 0 1 0 0-14 7 7 0 0 0 0 14ZM16 16l4.5 4.5',
  send: 'M4 12L20.5 4 15 20l-3.5-6.5L4 12ZM11.5 13.5L20.5 4',
  transfer: 'M4 8.5h15M15 4.5l4 4-4 4M20 16H5M9 12l-4 4 4 4',
  trash: 'M4.5 7h15M9.5 7V4.5h5V7M6.5 7l1 13h9l1-13',
  up: 'M12 19V5.5M6 11l6-6 6 6',
};

export const Icon = ({ name, size = 20 }) => (
  <svg className="icon" width={size} height={size} viewBox="0 0 24 24" aria-hidden="true"><path d={ICONS[name]} /></svg>
);

/* An icon-only button. The label is read by screen readers and shown as a tooltip. */
export const IconButton = ({ icon, label, className = '', ...props }) => (
  <button type="button" className={`icon-button ${className}`} aria-label={label} data-tip={label} {...props}>
    <Icon name={icon} />
  </button>
);

export const Brand = () => <div className="brand"><i aria-hidden="true" /><span>Live Chat</span></div>;

const TONES = ['mint', 'coral', 'violet', 'amber', 'sky', 'green'];

/* Initials on one of six tones. The same name always gets the same tone. `size`: small, big or nothing. */
export function Avatar({ name, size = '' }) {
  const initials = name.split(/\s+/).filter(Boolean).slice(0, 2).map((word) => [...word][0].toUpperCase()).join('');
  const sum = [...name].reduce((total, char) => total + char.codePointAt(0), 0);
  return <span className={`avatar ${size} ${TONES[sum % TONES.length]}`} aria-hidden="true">{initials || '?'}</span>;
}

export const Tile = ({ icon, tone }) => <span className={`tile ${tone}`}><Icon name={icon} size={22} /></span>;

export const Card = ({ title, note, action, className = '', children }) => (
  <section className={`card ${className}`}>
    {title && <div className="card-head"><div><h2>{title}</h2>{note && <small>{note}</small>}</div>{action}</div>}
    {children}
  </section>
);

export const StatusPill = ({ status }) => <span className={`pill ${status}`}>{capital(status)}</span>;

export const Availability = ({ value }) => (
  <span className="availability"><i className={`dot ${value}`} aria-hidden="true" />{capital(value)}</span>
);

export const PageHeader = ({ title, children, action }) => (
  <div className="page-header"><div><h1>{title}</h1><p>{children}</p></div>{action}</div>
);

// ---------- forms ----------

/* Label, control, then a hint or an error. `children` is the one control. */
export function Field({ label, hint, error, children }) {
  const id = useId();
  const note = error || hint;
  return (
    <div className={error ? 'field invalid' : 'field'}>
      <label htmlFor={id}>{label}</label>
      {cloneElement(children, { id, 'aria-invalid': Boolean(error), 'aria-describedby': note ? `${id}-note` : undefined })}
      {note && <small id={`${id}-note`}>{note}</small>}
    </div>
  );
}

export const Switch = ({ label, hint, ...props }) => (
  <label className="switch">
    <span>{label}{hint && <small>{hint}</small>}</span>
    <input type="checkbox" role="switch" {...props} />
  </label>
);

/* Browser validation messages by field name, for showing under the fields. Empty when all is valid. */
export function validate(form) {
  const invalid = [...form.elements].filter((control) => control.name && !control.validity.valid);
  invalid[0]?.focus();
  return Object.fromEntries(invalid.map((control) => [control.name, control.validationMessage]));
}

/* A password box whose text can be shown while typing. */
export function PasswordInput(props) {
  const [shown, setShown] = useState(false);
  return (
    <div className="with-button">
      <input {...props} type={shown ? 'text' : 'password'} />
      <IconButton icon="eye" label={shown ? 'Hide password' : 'Show password'} aria-pressed={shown} onClick={() => setShown(!shown)} />
    </div>
  );
}

export const SearchBar = ({ label, value, onChange }) => (
  <div className="search">
    <Icon name="search" />
    <input type="search" aria-label={label} placeholder={label} value={value} onChange={(e) => onChange(e.target.value)} />
  </div>
);

/* `items` maps a key to its text. Used for views of one page, so these are toggle buttons.
 * `marked` lists the keys that get a dot, for example tabs with unsaved changes. */
export const Tabs = ({ items, value, onChange, marked = [] }) => (
  <div className="tabs">
    {Object.entries(items).map(([key, text]) => (
      <button key={key} type="button" aria-pressed={value === key} onClick={() => onChange(key)}>
        {text}{marked.includes(key) && <i className="dot" title="Not saved yet" />}
      </button>
    ))}
  </div>
);

// ---------- lists ----------

/* Cuts a list into pages. `goTo` opens the page with the item at that position. */
export function usePages(items, size) {
  const [page, setPage] = useState(0);
  const last = Math.max(0, Math.ceil(items.length / size) - 1);
  const current = Math.min(page, last); // the list can get shorter, for example while searching
  const start = current * size;
  return {
    rows: items.slice(start, start + size),
    goTo: (index) => setPage(Math.floor(Math.max(0, index) / size)),
    pagination: last > 0 && (
      <nav className="pagination" aria-label="Pages">
        <span>{start + 1} to {Math.min(start + size, items.length)} of {items.length}</span>
        <button disabled={current === 0} onClick={() => setPage(current - 1)}><Icon name="back" size={18} />Previous</button>
        <button disabled={current === last} onClick={() => setPage(current + 1)}>Next</button>
      </nav>
    ),
  };
}

export const Empty = ({ icon, title, children }) => (
  <div className="empty"><Tile icon={icon} tone="mint" /><strong>{title}</strong><div>{children}</div></div>
);

/* A number of unread messages. `quiet` is for chats that belong to someone else. */
export const Unread = ({ count, quiet }) => (
  <span className={quiet ? 'badge quiet' : 'badge'}>{count > 99 ? '99+' : count}<span className="hidden"> unread</span></span>
);

export const Loading = ({ rows = 4 }) => (
  <div className="skeleton" role="status" aria-label="Loading">
    {Array.from({ length: rows }, (_, i) => <div key={i}><i /><span><i /><i /></span></div>)}
  </div>
);
