import { useEffect, useState } from 'react';
import { matchPath, Navigate, NavLink, Route, Routes, useLocation } from 'react-router-dom';
import { api, getToken, setToken, signedOut } from './api.js';
import { Menu, ToastProvider, useToast } from './components/overlays.jsx';
import { Avatar, Brand, Icon, Loading, Unread } from './components/ui.jsx';
import Agents from './pages/Agents.jsx';
import CannedReplies from './pages/CannedReplies.jsx';
import Conversations from './pages/Conversations.jsx';
import Inboxes from './pages/Inboxes.jsx';
import { ForgotPassword, Login, ResetPassword } from './pages/Login.jsx';
import Overview from './pages/Overview.jsx';
import Reports from './pages/Reports.jsx';
import { SocketProvider, useSocket } from './socket.jsx';
import useMyUnread from './useMyUnread.js';

const PAGES = [
  { path: '/overview', label: 'Overview', icon: 'home', admin: true },
  { path: '/conversations', label: 'Conversations', short: 'Chats', icon: 'chat' },
  { path: '/inboxes', label: 'Inboxes', icon: 'inbox', admin: true },
  { path: '/agents', label: 'Agents', icon: 'people', admin: true },
  { path: '/canned-replies', label: 'Canned replies', short: 'Replies', icon: 'bolt', admin: true },
  { path: '/reports', label: 'Reports', icon: 'chart', admin: true },
];
const STATUSES = { online: 'Online', busy: 'Busy', offline: 'Offline' };

export default function App() {
  const [user, setUser] = useState(null);
  const [loading, setLoading] = useState(Boolean(getToken()));
  const [notice, setNotice] = useState(''); // why the person is back at the sign-in page
  const { pathname } = useLocation();

  useEffect(() => {
    const signOut = (event) => { setToken(null); setUser(null); setNotice(event.detail); };
    window.addEventListener('signed-out', signOut);
    if (getToken()) api('GET', '/me').then(setUser, () => {}).finally(() => setLoading(false));
    return () => window.removeEventListener('signed-out', signOut);
  }, []);

  // Also for someone who is signed in: the link in the email may open in any browser.
  if (pathname === '/forgot-password') return <ForgotPassword />;
  if (pathname === '/reset-password') return <ResetPassword />;
  if (loading) return <div className="app"><header className="sidebar"><Brand /></header><div className="content"><Loading /></div></div>;
  if (!user) return <Login notice={notice} onLogin={(result) => { setToken(result.access_token); setUser(result.user); }} />;
  return (
    <SocketProvider>
      <ToastProvider>
        <Layout user={user} setUser={setUser} />
      </ToastProvider>
    </SocketProvider>
  );
}

function Layout({ user, setUser }) {
  const { connected, epoch } = useSocket();
  const { pathname } = useLocation();
  const toast = useToast();
  const isAdmin = user.role === 'admin';
  const pages = PAGES.filter((page) => isAdmin || !page.admin);
  const { unread, pending } = useMyUnread(user, matchPath('/conversations/:id', pathname)?.params.id);

  // The server may change our status or access, for example after a long disconnection.
  useEffect(() => { if (epoch) api('GET', '/me').then(setUser, () => {}); }, [epoch]);

  const title = PAGES.find((page) => pathname.startsWith(page.path))?.label;
  useEffect(() => {
    document.title = `${unread ? `(${unread}) ` : ''}${title ? `${title} · ` : ''}Live Chat`;
  }, [title, unread]);

  // The delay hides the short gap while the page opens or a server restarts.
  const [problem, setProblem] = useState('');
  useEffect(() => {
    if (connected) {
      if (problem) toast('Connected. Everything is up to date.');
      setProblem('');
      return undefined;
    }
    const timer = epoch
      ? setTimeout(() => setProblem('Connection lost. Reconnecting… What you see may be out of date.'), 1500)
      : setTimeout(() => setProblem('Still connecting… New messages do not arrive by themselves yet.'), 6000);
    return () => clearTimeout(timer);
  }, [connected]);

  async function setAvailability(availability) {
    try {
      setUser(await api('PUT', '/me/availability', { availability }));
      const effect = availability === 'online' ? ' and can get new chats' : '. New chats go to others';
      toast(`You are ${availability}${isAdmin ? '' : effect}`); // new chats are only assigned to agents
    } catch (e) { toast(e.message, { error: true }); }
  }
  async function signOut() {
    await api('PUT', '/me/availability', { availability: 'offline' }).catch(() => {});
    signedOut();
  }

  return (
    <div className="app">
      <header className="sidebar">
        <Brand />
        <nav>
          {pages.map((page) => (
            <NavLink key={page.path} to={page.path}>
              <Icon name={page.icon} />
              <span className="full">{page.label}</span><span className="short">{page.short || page.label}</span>
              {page.icon === 'chat' && unread > 0 && <Unread count={unread} />}
            </NavLink>
          ))}
        </nav>
        <Menu label="My account" className="account" items={[
          ...Object.entries(STATUSES).map(([key, label]) => (
            { label, dot: key, checked: user.availability === key, onSelect: () => setAvailability(key) }
          )),
          { label: 'Sign out', icon: 'exit', apart: true, onSelect: signOut },
        ]}>
          <span className="hidden">My account, {user.availability}</span>
          <span className="account-picture"><Avatar name={user.name} /><i className={`dot ${user.availability}`} aria-hidden="true" /></span>
          <span className="account-text"><strong>{user.name}</strong><small>{STATUSES[user.availability]}</small></span>
          <Icon name="chevron" size={18} />
        </Menu>
      </header>
      <div className="content">
        {problem && <div className="banner" role="status">{problem}</div>}
        {!isAdmin && user.availability !== 'online' && (
          <div className="banner">
            <span>You are {user.availability}, so new chats are not assigned to you.</span>
            <button className="primary" onClick={() => setAvailability('online')}>Go online</button>
          </div>
        )}
        <Routes>
          <Route path="/conversations/:id?" element={<Conversations user={user} pendingUnread={pending} />} />
          {isAdmin && <Route path="/overview" element={<Overview user={user} />} />}
          {isAdmin && <Route path="/inboxes/:id?" element={<Inboxes />} />}
          {isAdmin && <Route path="/agents" element={<Agents me={user} />} />}
          {isAdmin && <Route path="/canned-replies" element={<CannedReplies limit={user.max_message_length} />} />}
          {isAdmin && <Route path="/reports" element={<Reports />} />}
          <Route path="*" element={<Navigate to={isAdmin ? '/overview' : '/conversations'} replace />} />
        </Routes>
      </div>
    </div>
  );
}
