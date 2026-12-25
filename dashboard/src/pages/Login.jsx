/* The pages for people who are not signed in: sign in, ask for a new password, choose it. */
import { useEffect, useState } from 'react';
import { Link, useLocation, useNavigate } from 'react-router-dom';
import { api, signedOut } from '../api.js';
import Illustration from '../components/Illustration.jsx';
import { Brand, Field, PasswordInput, validate } from '../components/ui.jsx';
import { useAction } from '../hooks.js';

/* The picture on one side, a form on the other. `fields` gets the errors by field name and returns
 * the inputs. `send` gets what was typed once everything is valid. `tab` is the title of the browser tab. */
function Page({ title, tab = title, text, notice, fields, button, busyButton, send, link }) {
  const [errors, setErrors] = useState({});
  const { busy, error, run } = useAction();
  useEffect(() => { document.title = `${tab} · Live Chat`; }, [tab]);

  function submit(event) {
    event.preventDefault();
    const found = validate(event.target);
    setErrors(found);
    if (Object.keys(found).length) return;
    const typed = Object.fromEntries(new FormData(event.target));
    run(() => send(typed));
  }

  return (
    <main className="login">
      <section>
        <Brand />
        <Illustration className="login-picture" />
        <p>Every conversation from your websites, answered in one place.</p>
      </section>
      <form className="stack" onSubmit={submit} noValidate>
        <div aria-live="polite"><h1>{title}</h1><p className="muted">{text}</p></div>
        {notice && !error && <p className="hint" role="status">{notice}</p>}
        {error && <p className="error boxed" role="alert">{error}</p>}
        {fields?.(errors)}
        {button && <button className="primary large" disabled={busy}>{busy ? busyButton : button}</button>}
        {link}
      </form>
    </main>
  );
}

const EmailField = ({ error }) => (
  <Field label="Email" error={error}><input name="email" type="email" autoComplete="username" required autoFocus /></Field>
);
const toSignIn = <Link to="/">Back to sign in</Link>;
const toNewLink = <Link to="/forgot-password">Ask for a new link</Link>;

/* `notice` says why someone who was signed in is back here. */
export function Login({ notice, onLogin }) {
  return (
    <Page title="Welcome back" tab="Sign in" text="Sign in with your admin or agent account." notice={notice}
      button="Sign in" busyButton="Signing in…" link={<Link to="/forgot-password">Forgot password?</Link>}
      send={async (typed) => onLogin(await api('POST', '/auth/login', typed))}
      fields={(errors) => (
        <>
          <EmailField error={errors.email} />
          <Field label="Password" error={errors.password}><PasswordInput name="password" autoComplete="current-password" required /></Field>
        </>
      )} />
  );
}

export function ForgotPassword() {
  const [sentTo, setSentTo] = useState('');
  async function send({ email }) {
    await api('POST', '/auth/forgot-password', { email });
    setSentTo(email);
  }
  // The server does not say whether there is an account, so this page cannot either.
  if (sentTo) {
    return (
      <Page title="Check your email" text={`If ${sentTo} has an account, a link to choose a new password is on its way.`}
        notice="No email? Look in the spam folder, or ask an admin to set a new password for you." link={toSignIn} />
    );
  }
  return (
    <Page title="Forgot your password?" text="Tell us your email address and we send you a link to choose a new one."
      button="Send link" busyButton="Sending…" link={toSignIn} send={send}
      fields={(errors) => <EmailField error={errors.email} />} />
  );
}

export function ResetPassword() {
  const navigate = useNavigate();
  const token = useLocation().hash.slice(1); // the part behind the # is never sent to a server on its own
  async function save({ password }) {
    await api('POST', '/auth/reset-password', { token, password });
    signedOut('Your password is changed. Please sign in with the new one.');
    navigate('/', { replace: true });
  }
  if (!token) {
    return <Page title="This link is not complete" text="Please open it again from the email, or ask for a new one." link={toNewLink} />;
  }
  return (
    <Page title="Choose a new password" text="After this, sign in with the new password on all your devices."
      button="Save password" busyButton="Saving…" link={toNewLink} send={save}
      fields={(errors) => (
        <Field label="New password" error={errors.password} hint="At least 10 characters.">
          <PasswordInput name="password" minLength={10} autoComplete="new-password" required autoFocus />
        </Field>
      )} />
  );
}
