// Dates and browser names in the short form people read at a glance.
export const clock = (value) => new Date(value).toLocaleTimeString([], { hour: 'numeric', minute: '2-digit' });
export const fullTime = (value) => new Date(value).toLocaleString([], { dateStyle: 'medium', timeStyle: 'short' });

export function day(value) {
  const date = new Date(value);
  const yesterday = new Date();
  yesterday.setDate(yesterday.getDate() - 1);
  if (date.toDateString() === new Date().toDateString()) return 'Today';
  if (date.toDateString() === yesterday.toDateString()) return 'Yesterday';
  return date.toLocaleDateString([], { dateStyle: 'medium' });
}

export function ago(value) {
  const minutes = Math.floor((Date.now() - new Date(value)) / 60000);
  if (minutes < 1) return 'now';
  if (minutes < 60) return `${minutes}m`;
  if (minutes < 24 * 60) return `${Math.floor(minutes / 60)}h`;
  if (minutes < 7 * 24 * 60) return `${Math.floor(minutes / 60 / 24)}d`;
  return new Date(value).toLocaleDateString([], { day: 'numeric', month: 'short' });
}

// A length of time in its two biggest units: <1s, 45s, 3m 20s, 2h 5m, 1d 4h.
export function duration(seconds) {
  const total = Math.round(seconds);
  if (total < 1) return '<1s';
  const [big, small, names] = total < 3600 ? [60, 1, 'ms'] : total < 86400 ? [3600, 60, 'hm'] : [86400, 3600, 'dh'];
  const rest = `${Math.floor((total % big) / small)}${names[1]}`;
  return total < big ? rest : `${Math.floor(total / big)}${names[0]} ${rest}`;
}

export function browserName(userAgent) {
  if (!userAgent) return 'Unknown';
  const find = (names) => names.find(([pattern]) => pattern.test(userAgent))?.[1];
  const browser = find([[/Edg/, 'Edge'], [/OPR/, 'Opera'], [/Firefox/, 'Firefox'], [/Chrome/, 'Chrome'], [/Safari/, 'Safari']]);
  const system = find([[/Windows/, 'Windows'], [/Android/, 'Android'], [/iPhone|iPad/, 'iOS'], [/Mac OS/, 'macOS'], [/Linux/, 'Linux']]);
  return browser && system ? `${browser} on ${system}` : userAgent;
}

export const capital = (text) => text.charAt(0).toUpperCase() + text.slice(1);

// The same rule as in widget.js: dark text on light theme colours.
export function textColorFor(hex) {
  const n = parseInt(hex.slice(1), 16);
  return ((n >> 16) * 299 + ((n >> 8) & 255) * 587 + (n & 255) * 114) / 1000 > 150 ? '#10201f' : '#ffffff';
}
