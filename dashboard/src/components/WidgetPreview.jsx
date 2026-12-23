import { Avatar, Icon } from './ui.jsx';

// The same rule as in widget.js: dark text on light theme colours.
function textColorFor(hex) {
  const n = parseInt(hex.slice(1), 16);
  return ((n >> 16) * 299 + ((n >> 8) & 255) * 587 + (n & 255) * 114) / 1000 > 150 ? '#10201f' : '#ffffff';
}

/* A picture of the widget with the values being edited. It is not interactive. */
export default function WidgetPreview({ name, greeting, color, form }) {
  const theme = { background: color, color: textColorFor(color) };
  return (
    <aside className="preview-pane">
      <h2>Live preview</h2>
      <div className="browser" aria-hidden="true">
        <div className="browser-bar"><i /><i /><i /><span /></div>
        <div className="browser-page"><i /><i /><i /><i /></div>
        <div className="widget-preview">
          <div className="widget-head" style={theme}>
            <div><Avatar name={name || 'C'} /><span><strong>{name || 'Inbox name'}</strong><small>Chat with our team</small></span></div>
            {greeting && <p>{greeting}</p>}
          </div>
          <div className="widget-body">
            {form.enabled && form.fields.map((f) => (
              <div key={f.key}><span>{f.label || 'Label'}{f.required && ' *'}</span><i className={f.type === 'textarea' ? 'tall' : ''} /></div>
            ))}
            {form.enabled ? <b style={theme}>Start chat</b> : 'Write your message below to start the chat.'}
          </div>
          {!form.enabled && <div className="widget-input">Type a message<b style={theme}><Icon name="send" size={18} /></b></div>}
        </div>
        <span className="widget-launcher" style={theme}><Icon name="chat" size={24} /></span>
      </div>
    </aside>
  );
}
