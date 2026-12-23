import { useEffect, useState } from 'react';
import { Navigate, NavLink, Route, Routes } from 'react-router-dom';
import { api, getToken, setToken } from './api.js';
import { Avatar, Brand, Icon, Loading, ToastProvider } from './components/ui.jsx';
import { capital } from './format.js';
import Agents from './pages/Agents.jsx';
import Conversations from './pages/Conversations.jsx';
import Inboxes from './pages/Inboxes.jsx';
import Login from './pages/Login.jsx';
import Overview from './pages/Overview.jsx';
import { SocketProvider, useSocket } from './socket.jsx';

export default function App() {
  const [user, setUser] = useState(null);
  const [loading, setLoading] = useState(Boolean(getToken()));

  useEffect(() => {
    const signOut = () => { setToken(null); setUser(null); };
    window.addEventListener('signed-out', signOut);
    if (getToken()) api('GET', '/me').then(setUser, () => {}).finally(() => setLoading(false));
    return () => window.removeEventListener('signed-out', signOut);
  }, []);

  if (loading) return <Loading />;
  if (!user) return <Login onLogin={(result) => { setToken(result.access_token); setUser(result.user); }} />;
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
  const [error, setError] = useState('');
  const isAdmin = user.role === 'admin';

  // The server may change our status or access, for example after a long disconnection.
  useEffect(() => { if (epoch) api('GET', '/me').then(setUser, () => {}); }, [epoch]);

  async function setAvailability(availability) {
    try { setUser(await api('PUT', '/me/availability', { availability })); setError(''); }
    catch (e) { setError(e.message); }
  }
  async function signOut() {
    await api('PUT', '/me/availability', { availability: 'offline' }).catch(() => {});
    window.dispatchEvent(new Event('signed-out'));
  }

  return (
    <div className="app">
      <header className="sidebar">
        <Brand />
        <nav>
          {isAdmin && <NavLink to="/overview"><Icon name="home" />Overview</NavLink>}
          <NavLink to="/conversations"><Icon name="chat" />Conversations</NavLink>
          {isAdmin && <NavLink to="/inboxes"><Icon name="inbox" />Inboxes</NavLink>}
          {isAdmin && <NavLink to="/agents"><Icon name="people" />Agents</NavLink>}
        </nav>
        <span className="spacer" />
        <div className="account">
          <div className="me">
            <Avatar name={user.name} />
            <span><strong>{user.name}</strong><small>{capital(user.role)}</small></span>
          </div>
          <div className="my-status">
            <i className={`dot ${user.availability}`} aria-hidden="true" />
            <select aria-label="My status" value={user.availability} onChange={(e) => setAvailability(e.target.value)}>
              <option value="online">Online</option>
              <option value="busy">Busy</option>
              <option value="offline">Offline</option>
            </select>
          </div>
          <button className="sign-out" onClick={signOut}><Icon name="exit" />Sign out</button>
        </div>
      </header>
      <div className="content">
        {!connected && <div className="banner late" role="status">Connecting to live updates…</div>}
        {error && <div className="banner error" role="alert">{error}</div>}
        {!isAdmin && user.availability !== 'online' && (
          <div className="banner">
            <span>You are {user.availability}, so new chats are not assigned to you.</span>
            <button className="tonal" onClick={() => setAvailability('online')}>Go online</button>
          </div>
        )}
        <Routes>
          <Route path="/conversations/:id?" element={<Conversations user={user} />} />
          {isAdmin && <Route path="/overview" element={<Overview user={user} />} />}
          {isAdmin && <Route path="/inboxes/:id?" element={<Inboxes />} />}
          {isAdmin && <Route path="/agents" element={<Agents me={user} />} />}
          <Route path="*" element={<Navigate to={isAdmin ? '/overview' : '/conversations'} replace />} />
        </Routes>
      </div>
    </div>
  );
}
