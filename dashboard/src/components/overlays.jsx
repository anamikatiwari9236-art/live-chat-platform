/* Everything that opens above the page: dropdowns, menus, dialogs and notices.
 *
 * Dropdowns and menus use the browser's popover. It is drawn above everything, also above dialogs,
 * so it is never cut off, and it closes on Escape and on a click outside. CSS places it next to its
 * button and moves it to the other side near the edge of the screen. */
import { createContext, useContext, useEffect, useId, useMemo, useRef, useState } from 'react';
import { useAction } from '../hooks.js';
import { Icon, IconButton, Tile } from './ui.jsx';

const SEARCH_FROM = 9; // a dropdown with this many options gets a search box

/* `options`: [{ value, label, dot }]. Works like a native select: arrow keys, Home, End, Enter,
 * and typing the first letters. Inside a Field the label comes from there, otherwise pass `label`. */
export function Select({ id, label, value, options, onChange, placeholder = 'Choose', className = '', ...aria }) {
  const panelId = useId();
  const panel = useRef(null);
  const typed = useRef({ text: '', at: 0 });
  const [open, setOpen] = useState(false);
  const [active, setActive] = useState(0);
  const [search, setSearch] = useState('');
  const searchable = options.length >= SEARCH_FROM;
  const selected = options.find((o) => o.value === value);
  const shown = options.filter((o) => o.label.toLowerCase().includes(search.trim().toLowerCase()));

  useEffect(() => {
    if (open) document.getElementById(`${panelId}-${active}`)?.scrollIntoView({ block: 'nearest' });
  }, [open, active]);

  function onToggle(event) {
    setOpen(event.newState === 'open');
    setSearch('');
    setActive(Math.max(0, options.indexOf(selected)));
  }
  function choose(option) {
    panel.current.hidePopover();
    if (option && option.value !== value) onChange(option.value);
  }
  function findTyped(key) {
    const now = Date.now();
    typed.current = { text: now - typed.current.at < 700 ? typed.current.text + key : key, at: now };
    const index = options.findIndex((o) => o.label.toLowerCase().startsWith(typed.current.text.toLowerCase()));
    if (index >= 0) setActive(index);
  }
  function onKeyDown(event) {
    const { key } = event;
    const target = {
      ArrowDown: Math.min(active + 1, shown.length - 1), ArrowUp: Math.max(active - 1, 0), Home: 0, End: shown.length - 1,
    }[key];
    if (!open) {
      if (key === 'ArrowDown' || key === 'ArrowUp') { event.preventDefault(); panel.current.showPopover(); }
    } else if (key === 'Tab') {
      panel.current.hidePopover();
    } else if (key === 'Enter' || (key === ' ' && !searchable)) {
      event.preventDefault();
      choose(shown[active]);
    } else if (target !== undefined && !(searchable && (key === 'Home' || key === 'End'))) {
      event.preventDefault();
      setActive(target);
    } else if (key.length === 1 && !searchable) findTyped(key);
  }

  const combobox = {
    role: 'combobox', 'aria-haspopup': 'listbox', 'aria-expanded': open, 'aria-controls': `${panelId}-list`,
    'aria-activedescendant': open && shown.length ? `${panelId}-${active}` : undefined, onKeyDown,
  };
  return (
    <>
      <button type="button" id={id} className={`select ${className}`} aria-label={label} popoverTarget={panelId}
        style={{ anchorName: `--${panelId}` }} {...aria} {...combobox}>
        {selected?.dot && <i className={`dot ${selected.dot}`} aria-hidden="true" />}
        <span className={selected ? '' : 'muted'}>{selected?.label ?? placeholder}</span>
        <Icon name="chevron" size={18} />
      </button>
      <div ref={panel} id={panelId} popover="auto" className="popover" style={{ positionAnchor: `--${panelId}` }} onToggle={onToggle}>
        {searchable && open && (
          <input type="search" autoFocus placeholder="Search" aria-label="Search the options" value={search}
            {...combobox} onChange={(e) => { setSearch(e.target.value); setActive(0); }} />
        )}
        <ul role="listbox" id={`${panelId}-list`} aria-label={label || 'Options'}>
          {shown.map((o, i) => (
            <li key={o.value} id={`${panelId}-${i}`} role="option" aria-selected={o.value === value}
              className={i === active ? 'option active' : 'option'} onPointerMove={() => setActive(i)} onClick={() => choose(o)}>
              {o.dot && <i className={`dot ${o.dot}`} aria-hidden="true" />}
              <span>{o.label}</span>
              {o.value === value && <Icon name="check" size={18} />}
            </li>
          ))}
        </ul>
        {shown.length === 0 && <p className="muted">Nothing found</p>}
      </div>
    </>
  );
}

/* A button that opens a list of actions. `items`: [{ label, icon, dot, checked, danger, apart, onSelect }];
 * falsy items are left out, `checked` turns an item into one choice of several, and `apart` draws a
 * line above it. An icon button takes its name from `label`, any other button from its text. */
export function Menu({ label, className = 'icon-button', items, children }) {
  const panelId = useId();
  const panel = useRef(null);

  const actions = () => [...panel.current.querySelectorAll('[role^=menuitem]')];
  function onKeyDown(event) {
    const all = actions();
    const at = all.indexOf(document.activeElement);
    const next = { ArrowDown: at + 1, ArrowUp: at - 1 + all.length, Home: 0, End: all.length - 1 }[event.key];
    if (event.key === 'Tab') panel.current.hidePopover();
    if (next === undefined) return;
    event.preventDefault();
    all[next % all.length].focus();
  }

  return (
    <>
      <button type="button" className={className} aria-label={className.includes('icon-button') ? label : undefined} aria-haspopup="menu" popoverTarget={panelId}
        style={{ anchorName: `--${panelId}` }}>{children}</button>
      <div ref={panel} id={panelId} role="menu" aria-label={label} popover="auto" className="popover" onKeyDown={onKeyDown}
        style={{ positionAnchor: `--${panelId}` }} onToggle={(e) => { if (e.newState === 'open') actions()[0]?.focus(); }}>
        {items.filter(Boolean).map((item) => (
          <button key={item.label} type="button" role={item.checked === undefined ? 'menuitem' : 'menuitemradio'} aria-checked={item.checked}
            className={`option ${item.danger ? 'danger' : ''} ${item.apart ? 'apart' : ''}`} onClick={() => { panel.current.hidePopover(); item.onSelect(); }}>
            {item.dot ? <i className={`dot ${item.dot}`} aria-hidden="true" /> : item.icon && <Icon name={item.icon} />}
            <span>{item.label}</span>
            {item.checked && <Icon name="check" size={18} />}
          </button>
        ))}
      </div>
    </>
  );
}

// ---------- dialogs ----------

/* The browser's own modal dialog: it keeps the focus inside and closes on Escape. */
export function Dialog({ title, icon, tone = 'mint', onClose, children }) {
  const ref = useRef(null);
  const titleId = useId();
  useEffect(() => { ref.current.showModal(); }, []);
  return (
    <dialog ref={ref} aria-labelledby={titleId} onClose={onClose}>
      <div className="dialog-head">
        {icon && <Tile icon={icon} tone={tone} />}
        <h2 id={titleId}>{title}</h2>
        <IconButton icon="close" label="Close" onClick={() => ref.current.close()} />
      </div>
      {children}
    </dialog>
  );
}

/* Stays open while `onConfirm` runs, and shows the reason if it fails. The caller closes it. */
export function Confirm({ title, action, icon = 'trash', onConfirm, onClose, children }) {
  const { busy, error, run } = useAction();
  return (
    <Dialog title={title} icon={icon} tone="coral" onClose={onClose}>
      <p>{children}</p>
      {error && <p className="error" role="alert">{error}</p>}
      <div className="actions">
        <button type="button" className="text" autoFocus onClick={onClose}>Cancel</button>
        <button type="button" className="danger" disabled={busy} onClick={() => run(onConfirm)}>{busy ? 'Please wait…' : action}</button>
      </div>
    </Dialog>
  );
}

// ---------- notices ----------

const ToastContext = createContext(() => {});
export const useToast = () => useContext(ToastContext);

/* `toast('Saved')`, `toast('Not saved', { error: true })` or, with a button,
 * `toast('New chat', { action: 'Open', onAction, about: id })`. One at a time; the newest replaces the
 * last. `toast.dismiss(id)` takes a notice away when the person has already seen what it is about. */
export function ToastProvider({ children }) {
  const [current, setCurrent] = useState(null);
  const show = useMemo(() => Object.assign(
    (text, options = {}) => setCurrent({ text, ...options, id: Date.now() }),
    { dismiss: (about) => setCurrent((old) => (old?.about === about ? null : old)) },
  ), []);
  const close = () => setCurrent(null);
  useEffect(() => {
    if (!current) return undefined;
    const timer = setTimeout(close, current.error || current.action ? 8000 : 4000);
    return () => clearTimeout(timer);
  }, [current]);
  return (
    <ToastContext.Provider value={show}>
      {children}
      <div className="toasts" role="status">
        {current && (
          <div className={current.error ? 'toast failed' : 'toast'} key={current.id}>
            <Icon name={current.error ? 'info' : current.action ? 'chat' : 'check'} />
            <span>{current.text}</span>
            {current.action && <button type="button" onClick={() => { close(); current.onAction(); }}>{current.action}</button>}
            <button type="button" className="icon-button" aria-label="Dismiss" onClick={close}><Icon name="close" size={18} /></button>
          </div>
        )}
      </div>
    </ToastContext.Provider>
  );
}
