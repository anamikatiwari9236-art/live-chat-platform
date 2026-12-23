import { browserName, capital, fullTime } from '../format.js';
import { Avatar, Icon, IconButton, StatusPill } from './ui.jsx';

const Fact = ({ label, title, children }) => <div><dt>{label}</dt><dd title={title}>{children}</dd></div>;

/* Who the visitor is and who answers them. `children` are the assignment buttons. */
export default function VisitorDetails({ conversation, shown, onClose, children }) {
  const { assignee, visitor, status, visitor_name: name, visitor_email: email, prechat_answers: answers } = conversation;
  const page = visitor.page_url;
  // The plain "Name" and "Email" answers are already at the top. Every other answer is listed.
  const atTheTop = { name, email };
  const otherAnswers = answers.filter((a) => atTheTop[a.label.trim().toLowerCase()] !== a.value);
  return (
    <aside className={shown ? 'details shown' : 'details'} aria-label="Visitor details">
      <div className="details-head">
        <h2>Visitor details</h2>
        <IconButton icon="close" label="Close details" className="only-narrow" onClick={onClose} />
      </div>
      <section>
        <div className="person">
          <Avatar name={name} size="big" />
          <div><h3>{name}</h3>{email ? <a href={`mailto:${email}`}>{email}</a> : <small>No email address</small>}</div>
        </div>
        <dl className="facts">
          <Fact label="Status"><StatusPill status={status} /></Fact>
          <Fact label="Inbox">{conversation.inbox.name}</Fact>
          <Fact label="Started">{fullTime(conversation.created_at)}</Fact>
        </dl>
      </section>
      <section>
        <h3>Assigned to</h3>
        {assignee
          ? <div className="person"><Avatar name={assignee.name} /><div><strong>{assignee.name}</strong><small>{capital(assignee.role)}</small></div></div>
          : <div className="person muted"><span className="avatar nobody"><Icon name="people" /></span>Nobody yet</div>}
        {children}
      </section>
      {otherAnswers.length > 0 && (
        <section>
          <h3>Pre-chat answers</h3>
          <dl className="answers">{otherAnswers.map((a, i) => <Fact key={i} label={a.label}>{a.value}</Fact>)}</dl>
        </section>
      )}
      <section>
        <h3>About this visit</h3>
        <dl className="facts">
          <Fact label="Page" title={page}>
            {/^https?:\/\//.test(page)
              ? <a href={page} target="_blank" rel="noopener noreferrer">{page.replace(/^https?:\/\//, '').replace(/\/$/, '')}</a>
              : page || 'Unknown'}
          </Fact>
          <Fact label="Browser" title={visitor.user_agent}>{browserName(visitor.user_agent)}</Fact>
          <Fact label="IP address">{visitor.ip}</Fact>
        </dl>
      </section>
    </aside>
  );
}
