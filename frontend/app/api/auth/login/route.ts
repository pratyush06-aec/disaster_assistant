import { NextRequest, NextResponse } from 'next/server';
import { applySessionCookie, clearSessionCookie, getBackendApiUrl } from '@/lib/server-session';

export async function POST(req: NextRequest) {
  try {
    const rawBody = await req.json();
    const acceptCookie = rawBody?.accept_cookie !== false;
    const { accept_cookie: _ignored, ...credentials } = rawBody ?? {};
    void _ignored;

    const backendRes = await fetch(`${getBackendApiUrl()}/api/auth/login`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(credentials),
      cache: 'no-store',
    });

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
      // Client holds only the opaque session-id in an HttpOnly 8-hour cookie.
      applySessionCookie(res, sessionId, req);
      return res;
    }

    // Cookie rejected: never persist any browser cookie; clear any prior one and use tab-only memory.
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
