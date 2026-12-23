import { useEffect, useRef, useState } from 'react';
import { useLocation, useNavigate } from 'react-router-dom';
import { api } from './api.js';
import { useToast } from './components/overlays.jsx';
import { useReload, useVisible } from './hooks.js';
import { useSocket, useSocketEvent } from './socket.jsx';

/* `unread` is the number of my chats with unread messages, for the navigation and the page title,
 * and `pending` how many of those are pending, which the usual list of open chats does not show.
 * It also shows a notice for a new chat, or for a new message while the list is not on the screen.
 * `viewing` is the id of the chat that is open. All numbers come from the server. */
export default function useMyUnread(user, viewing) {
  const { epoch } = useSocket();
  const { pathname } = useLocation();
  const navigate = useNavigate();
  const toast = useToast();
  const visible = useVisible();
  const [chats, setChats] = useState([]);
  const known = useRef(null); // id -> unread count at the last load

  async function load() {
    const list = (await api('GET', '/conversations?view=mine&limit=100').catch(() => null))?.filter((c) => c.status !== 'resolved');
    if (!list) return;
    const before = known.current;
    known.current = new Map(list.map((c) => [c.id, c.unread_staff]));
    setChats(list);
    if (!before) return; // the first load is not news
    const listShown = pathname.startsWith('/conversations');
    const open = (c) => ({ about: c.id, action: 'Open', onAction: () => navigate(`/conversations/${c.id}?view=mine`) });
    for (const c of list.filter((chat) => chat.id !== viewing)) {
      if (!before.has(c.id)) toast(`${c.visitor_name} is now assigned to you`, open(c));
      else if (c.unread_staff > before.get(c.id) && !listShown) toast(`${c.visitor_name}: ${c.last_message_preview}`, open(c));
    }
  }
  const reload = useReload(load, 1000);
  useEffect(() => { load(); }, [epoch]);
  useEffect(() => { if (viewing) toast.dismiss(viewing); }, [viewing]);
  useSocketEvent((type, data) => {
    const isMine = data?.assignee?.id === user.id || known.current?.has(data?.id);
    if (type === 'message.created' || type === 'conversation.read' || (type === 'conversation.updated' && isMine)) reload();
  });

  const waiting = chats.filter((c) => c.unread_staff > 0 && !(visible && c.id === viewing));
  return { unread: waiting.length, pending: waiting.filter((c) => c.status === 'pending').length };
}
