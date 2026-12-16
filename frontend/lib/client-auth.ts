'use client';

// Held strictly in tab memory when the user/admin rejects browser cookies.
let _ephemeralSessionId: string | null = null;

export function setEphemeralSessionId(sessionId: string | null): void {
  _ephemeralSessionId = sessionId;
}

export function getEphemeralSessionId(): string | null {
  return _ephemeralSessionId;
}

export function authFetch(input: RequestInfo | URL, init?: RequestInit): Promise<Response> {
  if (!_ephemeralSessionId) {
    return fetch(input, init);
  }
  const headers = new Headers(init?.headers);
  if (!headers.has('X-Session-Id')) {
    headers.set('X-Session-Id', _ephemeralSessionId);
  }
  return fetch(input, { ...init, headers });
}
