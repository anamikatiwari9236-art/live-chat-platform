import { useEffect, useState } from 'react';
import { Navigate, NavLink, Route, Routes } from 'react-router-dom';
import { api, getToken, setToken } from './api.js';
import Agents from './pages/Agents.jsx';
import Conversations from './pages/Conversations.jsx';
import Inboxes from './pages/Inboxes.jsx';
import Login from './pages/Login.jsx';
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

  if (loading) return <p className="notice">Loading…</p>;
  if (!user) return <Login onLogin={(result) => { setToken(result.access_token); setUser(result.user); }} />;
  return (
    <SocketProvider>
      <Layout user={user} setUser={setUser} />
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
      <header>
        <strong>Live Chat</strong>
        <nav>
          <NavLink to="/conversations">Conversations</NavLink>
          {isAdmin && <NavLink to="/inboxes">Inboxes</NavLink>}
          {isAdmin && <NavLink to="/agents">Agents</NavLink>}
        </nav>
        <span className="spacer" />
        {error && <span className="error">{error}</span>}
        <label className="inline">
          My status
          <select className={user.availability} value={user.availability} onChange={(e) => setAvailability(e.target.value)}>
            <option value="online">Online</option>
            <option value="busy">Busy</option>
            <option value="offline">Offline</option>
          </select>
        </label>
        <span>{user.name} ({user.role})</span>
        <button onClick={signOut}>Sign out</button>
      </header>
      {!connected && <div className="warning" role="status">Connecting to live updates…</div>}
      <Routes>
        <Route path="/conversations/:id?" element={<Conversations user={user} />} />
        {isAdmin && <Route path="/inboxes" element={<Inboxes />} />}
        {isAdmin && <Route path="/agents" element={<Agents me={user} />} />}
        <Route path="*" element={<Navigate to="/conversations" replace />} />
      </Routes>
    </div>
  );
}
