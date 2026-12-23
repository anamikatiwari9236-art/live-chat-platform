import { useState } from 'react';
import { api } from '../api.js';

export default function Login({ onLogin }) {
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);

  async function submit(event) {
    event.preventDefault();
    const form = new FormData(event.target);
    setBusy(true);
    try {
      onLogin(await api('POST', '/auth/login', Object.fromEntries(form)));
    } catch (e) {
      setError(e.message);
      setBusy(false);
    }
  }

  return (
    <form className="login stack" onSubmit={submit}>
      <h1>Sign in</h1>
      <label>Email<input name="email" type="email" autoComplete="username" required autoFocus /></label>
      <label>Password<input name="password" type="password" autoComplete="current-password" required /></label>
      {error && <p className="error" role="alert">{error}</p>}
      <button className="primary" disabled={busy}>Sign in</button>
    </form>
  );
}
