import { NextRequest, NextResponse } from 'next/server';
import {
  applySessionCookie,
  clearSessionCookie,
  getBackendApiUrl,
  readSessionId,
  readSignedSessionToken,
} from '@/lib/server-session';

export async function GET(req: NextRequest) {
  const sessionId = readSessionId(req);
  const signedToken = await readSignedSessionToken(req);

  if (!sessionId && !signedToken) {
    return NextResponse.json({ authenticated: false }, { status: 401 });
  }

  try {
    if (sessionId) {
      const backendRes = await fetch(`${getBackendApiUrl()}/api/auth/session`, {
        method: 'GET',
        headers: { 'X-Session-Id': sessionId },
        cache: 'no-store',
      });

      if (backendRes.ok) {
        const session = await backendRes.json();
        const publicSession = { ...session };
        delete publicSession.session_id;
        return NextResponse.json({ authenticated: true, session: publicSession }, { status: 200 });
      }
    }

    // Re-hydrate backend session from the valid 8-hour signed HttpOnly cookie if SQLite restarted
    if (signedToken && signedToken.role === 'user') {
      const rehydrateRes = await fetch(`${getBackendApiUrl()}/api/auth/login`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          role: 'user',
          identifier: signedToken.subject_id,
          display_name: signedToken.display_name || signedToken.subject_id,
          phone_number: signedToken.phone_number ?? null,
          passcode: '',
        }),
        cache: 'no-store',
      });

      if (rehydrateRes.ok) {
        const session = await rehydrateRes.json();
        const { session_id: newSessionId, ...publicSession } = session;
        const res = NextResponse.json(
          { authenticated: true, session: publicSession },
          { status: 200 }
        );
        applySessionCookie(res, newSessionId, req);
        return res;
      }
    }

    const res = NextResponse.json({ authenticated: false }, { status: 401 });
    clearSessionCookie(res, req);
    return res;
  } catch {
    return NextResponse.json({ error: 'Session verification unavailable' }, { status: 502 });
  }
}
