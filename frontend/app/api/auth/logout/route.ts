import { NextRequest, NextResponse } from 'next/server';
import { clearSessionCookie, getBackendApiUrl, readSessionId } from '@/lib/server-session';

export async function POST(req: NextRequest) {
  const sessionId = readSessionId(req);
  if (sessionId) {
    await fetch(`${getBackendApiUrl()}/api/auth/logout`, {
      method: 'POST',
      headers: { 'X-Session-Id': sessionId },
      cache: 'no-store',
    }).catch(() => undefined);
  }

  const res = NextResponse.json({ ok: true }, { status: 200 });
  clearSessionCookie(res, req);
  return res;
}
