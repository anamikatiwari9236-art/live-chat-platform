import { useId, useRef, useState } from 'react';
import { api } from '../api.js';
import { IconButton, SearchBar } from './ui.jsx';

/* A button that opens the canned replies of the team. `onPick` gets the text of the chosen one. */
export default function ReplyPicker({ disabled, onPick }) {
  const panelId = useId();
  const panel = useRef(null);
  const [replies, setReplies] = useState(null);
  const [error, setError] = useState('');
  const [search, setSearch] = useState('');
  const text = search.trim().toLowerCase();
  const found = (replies || []).filter((r) => `${r.title} ${r.body}`.toLowerCase().includes(text));

  function onToggle(event) {
    if (event.newState !== 'open') return;
    setSearch('');
    setError('');
    api('GET', '/canned-replies').then(setReplies, (e) => setError(e.message)); // each time, so new ones are there
    // Ready to search at once. Not on a phone, where the keyboard would cover the list.
    if (window.matchMedia('(min-width: 721px)').matches) panel.current.querySelector('input').focus();
  }
  function pick(reply) {
    panel.current.hidePopover();
    onPick(reply.body);
  }
  function onKeyDown(event) {
    const buttons = [...panel.current.querySelectorAll('.option')];
    const at = buttons.indexOf(document.activeElement); // -1 while the search box has the focus
    if (event.key === 'Enter' && at < 0) {
      event.preventDefault(); // or it would send the message
      if (found[0]) pick(found[0]);
    } else if (event.key === 'ArrowDown' || event.key === 'ArrowUp') {
      event.preventDefault();
      const next = at + (event.key === 'ArrowDown' ? 1 : -1);
      (buttons[next] || (next < 0 ? panel.current.querySelector('input') : buttons.at(-1)))?.focus();
    }
  }

  return (
    <>
      <IconButton icon="bolt" label="Canned replies" disabled={disabled} popoverTarget={panelId} style={{ anchorName: `--${panelId}` }} />
      <div ref={panel} id={panelId} popover="auto" className="popover replies" style={{ positionAnchor: `--${panelId}` }}
        onToggle={onToggle} onKeyDown={onKeyDown}>
        <SearchBar label="Search canned replies" value={search} onChange={setSearch} />
        {found.map((r) => (
          <button key={r.id} type="button" className="option" onClick={() => pick(r)}>
            <span><strong>{r.title}</strong><small>{r.body}</small></span>
          </button>
        ))}
        {error && <p className="error" role="alert">{error}</p>}
        {replies && !error && found.length === 0 && (
          <p className="muted">{replies.length ? 'Nothing found' : 'No canned replies yet. An admin can add them.'}</p>
        )}
      </div>
    </>
  );
}
