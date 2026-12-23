import { capital } from './format.js';

// HTTP client. The token lives in sessionStorage, so closing the tab signs out.
const TOKEN_KEY = 'livechat-token';

export const getToken = () => sessionStorage.getItem(TOKEN_KEY);
export const setToken = (token) =>
  token ? sessionStorage.setItem(TOKEN_KEY, token) : sessionStorage.removeItem(TOKEN_KEY);

/* Shows the sign-in page. `reason` is empty when the person signed out themselves. */
export const signedOut = (reason = '') => window.dispatchEvent(new CustomEvent('signed-out', { detail: reason }));

function describe(detail) {
  if (typeof detail === 'string') return detail;
  if (Array.isArray(detail)) {
    // FastAPI validation errors: name the field and the reason, each only once.
    const lines = detail.map((e) => {
      const field = e.loc.slice(1).filter((part) => typeof part === 'string').join(' ').replaceAll('_', ' ');
      return capital(`${field}: ${e.msg.replace('Value error, ', '')}`);
    });
    return [...new Set(lines)].join('. ');
  }
  return 'Something went wrong, please try again';
}

export async function api(method, path, body) {
  const headers = {};
  if (body) headers['Content-Type'] = 'application/json';
  if (getToken()) headers.Authorization = `Bearer ${getToken()}`;
  let response;
  try {
    response = await fetch(`/api${path}`, { method, headers, body: body && JSON.stringify(body) });
  } catch {
    throw new Error('Cannot reach the server');
  }
  if (response.status === 401 && getToken()) signedOut('Your session has ended. Please sign in again.');
  const data = response.status === 204 ? null : await response.json().catch(() => ({}));
  if (!response.ok) throw Object.assign(new Error(describe(data?.detail)), { status: response.status });
  return data;
}

export function newId() {
  if (crypto.randomUUID) return crypto.randomUUID(); // only available on https and localhost
  return '10000000-1000-4000-8000-100000000000'.replace(/[018]/g, (c) =>
    (+c ^ (crypto.getRandomValues(new Uint8Array(1))[0] & (15 >> (+c / 4)))).toString(16));
}
