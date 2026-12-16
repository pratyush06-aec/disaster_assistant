import { NextRequest, NextResponse } from 'next/server';
import {
  applySessionCookie,
  applySignedSessionToken,
  clearSessionCookie,
  getBackendApiUrl,
  verifyAccountBackupCookie,
} from '@/lib/server-session';

export async function POST(req: NextRequest) {
  try {
    const rawBody = await req.json();
    const acceptCookie = rawBody?.accept_cookie !== false;
    const { accept_cookie: _ignored, ...credentials } = rawBody ?? {};
    void _ignored;

    let backendRes = await fetch(`${getBackendApiUrl()}/api/auth/login`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(credentials),
      cache: 'no-store',
    });

    // If backend SQLite restarted and lost the account, transparently restore from signed cookie
    if (
      !backendRes.ok &&
      backendRes.headers.get('x-auth-code') === 'USER_NOT_FOUND' &&
      typeof credentials.identifier === 'string' &&
      typeof credentials.passcode === 'string'
    ) {
      const backup = await verifyAccountBackupCookie(
        req,
        credentials.identifier,
        credentials.passcode
      );
      if (backup) {
        backendRes = await fetch(`${getBackendApiUrl()}/api/auth/signup`, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            identifier: credentials.identifier,
            display_name: backup.display_name || credentials.display_name || credentials.identifier,
            phone_number: backup.phone_number ?? null,
            passcode: credentials.passcode,
          }),
          cache: 'no-store',
        });
      }
    }

    if (!backendRes.ok) {
      const text = await backendRes.text();
      let errorMsg = text || 'Authentication failed';
      try {
        const parsed = JSON.parse(text) as { detail?: string };
        if (parsed.detail) errorMsg = parsed.detail;
      } catch {
        // keep raw text
      }
      const authCode = backendRes.headers.get('x-auth-code') || undefined;
      return NextResponse.json(
        { error: errorMsg, code: authCode },
        { status: backendRes.status === 404 ? 502 : backendRes.status }
      );
    }

    const session = await backendRes.json();
    const { session_id: sessionId, ...publicSession } = session;

    if (acceptCookie) {
      const res = NextResponse.json(
        { session: publicSession, cookie_accepted: true },
        { status: 200 }
      );
      applySessionCookie(res, sessionId, req);
      await applySignedSessionToken(res, publicSession, req);
      return res;
    }

    const res = NextResponse.json(
      { session: publicSession, ephemeral_session_id: sessionId, cookie_accepted: false },
      { status: 200 }
    );
    clearSessionCookie(res, req);
    return res;
  } catch {
    return NextResponse.json({ error: 'Authentication service unavailable' }, { status: 502 });
  }
}
