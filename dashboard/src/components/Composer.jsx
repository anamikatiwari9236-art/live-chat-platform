import { useEffect, useRef, useState } from 'react';
import { api, newId } from '../api.js';
import { useSocket } from '../socket.jsx';
import ReplyPicker from './ReplyPicker.jsx';
import { Icon, Tabs } from './ui.jsx';

const drafts = new Map(); // conversation id -> { text, kind }, so switching chats does not lose it

export default function Composer({ id, limit, resolved, onSent }) {
  const { send } = useSocket();
  const [draft, setDraft] = useState(drafts.get(id) || { text: '', kind: 'message' });
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const box = useRef(null);
  const attempt = useRef(null); // keeps the client_id, so sending the same text again is safe
  const typingAt = useRef(0);
  const { text, kind } = draft;
  const isNote = kind === 'note';
  const blocked = resolved && !isNote;
  const left = limit - text.length; // below 0 only after a canned reply, typing stops at the limit

  useEffect(() => { drafts.set(id, draft); }, [draft]);
  // Ready to write at once. Not on a phone, where the keyboard would cover the messages.
  useEffect(() => { if (window.matchMedia('(min-width: 721px)').matches) box.current.focus(); }, [kind]);

  function onChange(event) {
    setDraft({ kind, text: event.target.value });
    if (!isNote && Date.now() - typingAt.current > 3000) {
      typingAt.current = Date.now();
      send('typing', { conversation_id: id, is_typing: true });
    }
  }

  /* A canned reply goes behind what is already in the box. It is not sent yet, so it can be changed. */
  function insert(reply) {
    setDraft({ kind, text: text.trim() ? `${text.trimEnd()} ${reply}` : reply });
    box.current.focus();
  }

  async function submit(event) {
    event?.preventDefault();
    const body = text.trim();
    if (!body || busy || blocked || left < 0) return;
    if (attempt.current?.body !== body || attempt.current?.kind !== kind) {
      attempt.current = { client_id: newId(), body, kind };
    }
    setBusy(true);
    try {
      onSent(await api('POST', `/conversations/${id}/messages`, attempt.current));
      attempt.current = null;
      // Keep what was typed while the request was on its way.
      setDraft((now) => ({ ...now, text: now.text.trim() === body ? '' : now.text }));
      setError('');
      if (typingAt.current) send('typing', { conversation_id: id, is_typing: false });
      typingAt.current = 0;
    } catch (e) {
      setError(`Not sent: ${e.message}. Your text is still here, press ${isNote ? 'Add note' : 'Send'} to try again.`);
    }
    setBusy(false);
  }

  return (
    <form className={isNote ? 'composer internal' : 'composer'} onSubmit={submit}>
      {error && <p className="error" role="alert">{error}</p>}
      <textarea ref={box}
        aria-label={isNote ? 'Internal note' : 'Reply'} rows={1} maxLength={limit} value={text} onChange={onChange} disabled={blocked}
        placeholder={blocked ? 'This chat is resolved. Reopen it to reply.' : isNote ? 'Write a note. Only your team can see it.' : 'Write a reply'}
        onKeyDown={(e) => { if (e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing) { e.preventDefault(); submit(); } }}
      />
      {left < 0 && <small className="left error" role="alert">{-left} characters too long</small>}
      {left >= 0 && left < 300 && <small className="left">{left} characters left</small>}
      <div className="composer-row">
        <Tabs items={{ message: 'Reply', note: 'Internal note' }} value={kind} onChange={(value) => setDraft({ text, kind: value })} />
        <ReplyPicker disabled={blocked} onPick={insert} />
        <small className="keys">Shift + Enter for a new line</small>
        <button className="primary" disabled={blocked || busy || left < 0 || !text.trim()}>
          <Icon name={isNote ? 'lock' : 'send'} />{isNote ? 'Add note' : 'Send'}
        </button>
      </div>
    </form>
  );
}
