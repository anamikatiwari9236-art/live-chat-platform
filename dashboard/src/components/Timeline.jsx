import { Fragment, useLayoutEffect, useRef, useState } from 'react';
import { clock, day, fullTime } from '../format.js';
import { Avatar, Icon } from './ui.jsx';

const GROUP_MS = 5 * 60 * 1000; // messages by one person within 5 minutes share one heading

/* The messages in order. It follows the newest message only while the reader is at the end, so
 * somebody reading older messages is not pulled away; a button takes them back down. */
export default function Timeline({ rows, visitorName, firstNew, typing }) {
  const box = useRef(null);
  const atEnd = useRef(true);
  const opened = useRef(false);
  const [below, setBelow] = useState(false); // there are messages under the visible part
  const timeline = [...rows.values()].sort((a, b) => a.seq - b.seq);
  const last = timeline.at(-1);

  const toEnd = () => { box.current.scrollTop = box.current.scrollHeight; };
  function onScroll(event) {
    const { scrollHeight, scrollTop, clientHeight } = event.currentTarget;
    atEnd.current = scrollHeight - scrollTop - clientHeight < 80;
    if (atEnd.current) setBelow(false);
  }

  useLayoutEffect(() => {
    if (!last) return;
    const newLine = box.current.querySelector('.new-line');
    if (!opened.current && newLine) box.current.scrollTop = newLine.offsetTop - 40; // open at the first unread message
    else if (!opened.current || atEnd.current || last.sender_type === 'staff') toEnd();
    else if (last.sender_type === 'visitor') setBelow(true);
    opened.current = true;
  }, [last?.seq]);

  // The writing box grows with the text, which must not hide the newest message.
  useLayoutEffect(() => { // a layout effect, so it stops before the box is gone
    const observer = new ResizeObserver(() => { if (atEnd.current) toEnd(); });
    observer.observe(box.current);
    return () => observer.disconnect();
  }, []);

  return (
    <div className="timeline-area">
      <div ref={box} className="timeline" role="log" aria-label="Messages" tabIndex={0} onScroll={onScroll}>
        {timeline.map((row, i) => (
          <Fragment key={row.seq}>
            {row.seq === firstNew && <div className="new-line">New messages</div>}
            <Row row={row} previous={row.seq === firstNew ? undefined : timeline[i - 1]} isFirst={i === 0 || day(timeline[i - 1].created_at) !== day(row.created_at)} />
          </Fragment>
        ))}
        {timeline.length > 0 && !timeline.some((row) => row.kind === 'message') && (
          <p className="timeline-empty">{visitorName} has not written anything yet.</p>
        )}
      </div>
      {below && <button className="to-end" onClick={toEnd}><Icon name="down" size={18} />New messages</button>}
      <div className="typing" aria-live="polite">{typing && `${typing} is typing…`}</div>
    </div>
  );
}

// React escapes text, so markup in a message is shown literally.
function Row({ row, previous, isFirst }) {
  const heading = isFirst && <div className="day">{day(row.created_at)}</div>;
  if (row.kind === 'event') {
    return <>{heading}<div className="event" title={fullTime(row.created_at)}>{row.body} · {clock(row.created_at)}</div></>;
  }
  const isNote = row.kind === 'note';
  const isVisitor = row.sender_type === 'visitor';
  const grouped = !isFirst && previous && previous.kind === row.kind && previous.sender_id === row.sender_id
    && previous.sender_type === row.sender_type && new Date(row.created_at) - new Date(previous.created_at) < GROUP_MS;
  return (
    <>
      {heading}
      <div className={`message ${isNote ? 'note' : row.sender_type} ${grouped ? 'grouped' : ''}`}>
        {isVisitor && !grouped && <Avatar name={row.sender_name} size="small" />}
        {!grouped && (
          <small>{isNote && <Icon name="lock" size={14} />}<b>{row.sender_name}</b> {clock(row.created_at)}{isNote && ' · Internal note'}</small>
        )}
        <p title={fullTime(row.created_at)}>{row.body}</p>
      </div>
    </>
  );
}
