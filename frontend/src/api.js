// Same-origin JSON API client. Errors carry the HTTP status and the machine code
// from the server; screens turn them into human words via text.js.

export class ApiError extends Error {
  constructor(status, code, data = {}) {
    super(code);
    this.status = status;
    this.code = code;
    this.data = data;
  }
}

async function request(method, path, body) {
  let response;
  try {
    response = await fetch(path, {
      method,
      credentials: 'same-origin',
      headers: { Accept: 'application/json', 'Content-Type': 'application/json' },
      body: method === 'GET' ? undefined : JSON.stringify(body ?? {}),
    });
  } catch {
    throw new ApiError(0, 'network');
  }
  let data = {};
  try {
    data = await response.json();
  } catch {
    // not JSON: keep the empty object
  }
  if (!response.ok) throw new ApiError(response.status, data.error || 'error', data);
  return data;
}

export const api = {
  get: (path) => request('GET', path),
  post: (path, body) => request('POST', path, body),
  put: (path, body) => request('PUT', path, body),
};

// Send the browser to the login page, asking it to bring the user back here.
// Only http(s) targets are followed (never javascript: or data: URLs).
export function goToLogin(loginUrl, here = window.location.href, assign = (u) => window.location.assign(u)) {
  let target;
  try {
    target = new URL(loginUrl);
  } catch {
    return false;
  }
  if (target.protocol !== 'https:' && target.protocol !== 'http:') return false;
  target.searchParams.set('next', here);
  assign(target.toString());
  return true;
}
