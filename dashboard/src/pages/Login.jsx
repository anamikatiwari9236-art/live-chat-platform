import { useState } from 'react';
import { api } from '../api.js';
import Illustration from '../components/Illustration.jsx';
import { Brand, Field, PasswordInput, validate } from '../components/ui.jsx';
import { useAction } from '../hooks.js';

/* `notice` says why someone who was signed in is back here. */
export default function Login({ notice, onLogin }) {
  const [errors, setErrors] = useState({});
  const { busy, error, run } = useAction();

  function submit(event) {
    event.preventDefault();
    const found = validate(event.target);
    setErrors(found);
    if (Object.keys(found).length) return;
    const body = Object.fromEntries(new FormData(event.target));
    run(async () => onLogin(await api('POST', '/auth/login', body)));
  }

  return (
    <main className="login">
      <section>
        <Brand />
        <Illustration className="login-picture" />
        <p>Every conversation from your websites, answered in one place.</p>
      </section>
      <form className="stack" onSubmit={submit} noValidate>
        <div><h1>Welcome back</h1><p className="muted">Sign in with your admin or agent account.</p></div>
        {notice && !error && <p className="hint" role="status">{notice}</p>}
        {error && <p className="error boxed" role="alert">{error}</p>}
        <Field label="Email" error={errors.email}><input name="email" type="email" autoComplete="username" required autoFocus /></Field>
        <Field label="Password" error={errors.password}><PasswordInput name="password" autoComplete="current-password" required /></Field>
        <button className="primary large" disabled={busy}>{busy ? 'Signing in…' : 'Sign in'}</button>
      </form>
    </main>
  );
}
