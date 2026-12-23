import { browserName, capital, fullTime } from '../format.js';
import { Avatar, Icon, IconButton, StatusPill } from './ui.jsx';

const Fact = ({ icon, label, children, title }) => (
  <div className="fact"><Icon name={icon} size={18} /><dt>{label}</dt><dd title={title}>{children}</dd></div>
);

/* Who the visitor is and who answers them. `children` are the assignment buttons. */
export default function VisitorDetails({ conversation, shown, onClose, children }) {
  const { assignee, visitor, status, visitor_name: name, visitor_email: email, prechat_answers: answers } = conversation;
  const isLink = /^https?:\/\//.test(visitor.page_url);
  return (
    <aside className={shown ? 'details shown' : 'details'} aria-label="Visitor details">
      <IconButton icon="close" label="Close details" className="only-narrow close-details" onClick={onClose} />
      <div className="visitor-card">
        <Avatar name={name} size="large" />
        <h2>{name}</h2>
        {email && <a href={`mailto:${email}`}>{email}</a>}
        <div className="pills"><StatusPill status={status} /><span className="pill">{conversation.inbox.name}</span></div>
      </div>
      <section>
        <h3>Assigned to</h3>
        {assignee
          ? <p className="person"><Avatar name={assignee.name} /><span><strong>{assignee.name}</strong><small>{capital(assignee.role)}</small></span></p>
          : <p className="muted">Nobody yet. The next free agent gets this chat.</p>}
        {children}
      </section>
      <section>
        <h3>Pre-chat answers</h3>
        {answers.length === 0 && <p className="muted">The visitor was not asked anything.</p>}
        <dl>{answers.map((a, i) => <div key={i}><dt>{a.label}</dt><dd>{a.value}</dd></div>)}</dl>
      </section>
      <section>
        <h3>About this visit</h3>
        <dl>
          <Fact icon="clock" label="Started">{fullTime(conversation.created_at)}</Fact>
          <Fact icon="globe" label="Page">
            {isLink ? <a href={visitor.page_url} target="_blank" rel="noopener noreferrer">{visitor.page_url}</a> : visitor.page_url || 'Unknown'}
          </Fact>
          <Fact icon="screen" label="Browser" title={visitor.user_agent}>{browserName(visitor.user_agent)}</Fact>
          <Fact icon="info" label="IP address">{visitor.ip}</Fact>
        </dl>
      </section>
    </aside>
  );
}
