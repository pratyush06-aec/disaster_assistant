import { NextRequest, NextResponse } from 'next/server';
import { clearSessionCookie, getBackendApiUrl, readSessionId } from '@/lib/server-session';

export async function GET(req: NextRequest) {
  const sessionId = readSessionId(req);
  if (!sessionId) {
    return NextResponse.json({ authenticated: false }, { status: 401 });
  }

  try {
    const backendRes = await fetch(`${getBackendApiUrl()}/api/auth/session`, {
      method: 'GET',
      headers: { 'X-Session-Id': sessionId },
      cache: 'no-store',
    });

    if (!backendRes.ok) {
      const res = NextResponse.json({ authenticated: false }, { status: 401 });
      clearSessionCookie(res);
      return res;
    }

    const session = await backendRes.json();
    const publicSession = { ...session };
    delete publicSession.session_id;
    return NextResponse.json({ authenticated: true, session: publicSession }, { status: 200 });
  } catch {
    return NextResponse.json({ error: 'Session verification unavailable' }, { status: 502 });
  }
}
