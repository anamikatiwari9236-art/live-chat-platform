/* Small charts in plain HTML. Every mark has a tooltip on hover and focus, and the numbers are also
 * in the page as text for screen readers. */
import { capital } from '../format.js';

// The next clean number for the top of an axis: 4, 8, 10, 20, 40, 80, 100, 200, …
function niceMax(value) {
  for (let base = 1; ; base *= 10) {
    const step = [4, 8, 10].find((n) => n * base >= value);
    if (step) return step * base;
  }
}

/* `data`: [{ label, tick, value }], one column each. */
export function Columns({ data, unit }) {
  const max = niceMax(Math.max(...data.map((d) => d.value)));
  return (
    <figure className="columns-chart">
      <div className="plot">
        {[max, max / 2, 0].map((n) => <span key={n} className="gridline" style={{ bottom: `${(n / max) * 100}%` }}><b>{n}</b></span>)}
        <div className="marks">
          {data.map((d) => (
            <span key={d.label} className="mark" role="img" tabIndex={0} aria-label={`${d.label}: ${d.value} ${unit}`} data-tip={`${d.label}: ${d.value} ${unit}`}>
              <i style={{ height: `${(d.value / max) * 100}%` }} />
            </span>
          ))}
        </div>
      </div>
      <div className="ticks">{data.map((d) => <span key={d.label}>{d.tick}</span>)}</div>
    </figure>
  );
}

/* One bar with its value next to it. */
export const Bar = ({ value, max, text = value }) => (
  <div className="bar">{value > 0 && <i style={{ width: `${(value / max) * 100}%` }} />}<b>{text}</b></div>
);

/* `data`: [{ label, value }], longest first. */
export function Bars({ data }) {
  const max = Math.max(...data.map((d) => d.value), 1);
  return (
    <ul className="bars">
      {data.map((d) => (
        <li key={d.label}><span title={d.label}>{d.label}</span><Bar value={d.value} max={max} /></li>
      ))}
    </ul>
  );
}

/* How a team splits into online, busy and offline. */
export function StatusBar({ counts }) {
  const parts = Object.entries(counts);
  return (
    <div className="status-bar">
      <div>{parts.filter(([, n]) => n > 0).map(([status, n]) => <i key={status} className={status} style={{ flexGrow: n }} title={`${capital(status)}: ${n}`} />)}</div>
      <ul>{parts.map(([status, n]) => <li key={status}><i className={`dot ${status}`} /><b>{n}</b> {capital(status)}</li>)}</ul>
    </div>
  );
}
