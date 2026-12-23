import { useState } from 'react';
import { api } from '../api.js';
import { Brand, Field, validate } from '../components/ui.jsx';

export default function Login({ onLogin }) {
  const [errors, setErrors] = useState({});
  const [busy, setBusy] = useState(false);

  async function submit(event) {
    event.preventDefault();
    const found = validate(event.target);
    setErrors(found);
    if (Object.keys(found).length) return;
    setBusy(true);
    try {
      onLogin(await api('POST', '/auth/login', Object.fromEntries(new FormData(event.target))));
    } catch (e) {
      setErrors({ form: e.message });
      setBusy(false);
    }
  }

  return (
    <main className="login">
      <section>
        <Brand />
        <p>Every conversation from your websites, answered in one place.</p>
        <div className="login-shapes" aria-hidden="true"><i /><i /><i /></div>
      </section>
      <form className="stack" onSubmit={submit} noValidate>
        <div><h1>Sign in</h1><p className="muted">Use your admin or agent account.</p></div>
        <Field label="Email" error={errors.email}><input name="email" type="email" autoComplete="username" required autoFocus /></Field>
        <Field label="Password" error={errors.password}><input name="password" type="password" autoComplete="current-password" required /></Field>
        {errors.form && <p className="error" role="alert">{errors.form}</p>}
        <button className="primary" disabled={busy}>{busy ? 'Signing in…' : 'Sign in'}</button>
      </form>
    </main>
  );
}
