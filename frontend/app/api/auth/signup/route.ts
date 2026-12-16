import { NextRequest, NextResponse } from 'next/server';
import {
  applyAccountBackupCookie,
  applySessionCookie,
  applySignedSessionToken,
  clearSessionCookie,
  getBackendApiUrl,
} from '@/lib/server-session';

export async function POST(req: NextRequest) {
  try {
    const rawBody = await req.json();
    const acceptCookie = rawBody?.accept_cookie !== false;
    const { accept_cookie: _ignored, ...payload } = rawBody ?? {};
    void _ignored;

    const backendRes = await fetch(`${getBackendApiUrl()}/api/auth/signup`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
      cache: 'no-store',
    });

    if (!backendRes.ok) {
      const text = await backendRes.text();
      let errorMsg = text || 'Sign up failed';
      try {
        const parsed = JSON.parse(text) as { detail?: string };
        if (parsed.detail) errorMsg = parsed.detail;
      } catch {
        // keep raw text
      }
      return NextResponse.json({ error: errorMsg }, { status: backendRes.status });
    }

    const session = await backendRes.json();
    const { session_id: sessionId, ...publicSession } = session;

    if (acceptCookie) {
      const res = NextResponse.json(
        { session: publicSession, cookie_accepted: true },
        { status: 201 }
      );
      applySessionCookie(res, sessionId, req);
      await applySignedSessionToken(res, publicSession, req);
      if (typeof payload.identifier === 'string' && typeof payload.passcode === 'string') {
        await applyAccountBackupCookie(
          res,
          {
            username: payload.identifier,
            display_name: payload.display_name,
            phone_number: payload.phone_number,
            passcode: payload.passcode,
          },
          req
        );
      }
      return res;
    }

    const res = NextResponse.json(
      { session: publicSession, ephemeral_session_id: sessionId, cookie_accepted: false },
      { status: 201 }
    );
    clearSessionCookie(res, req);
    return res;
  } catch {
    return NextResponse.json({ error: 'Authentication service unavailable' }, { status: 502 });
  }
}
