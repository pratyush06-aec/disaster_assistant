import { NextRequest, NextResponse } from 'next/server';
import { auth, currentUser } from '@clerk/nextjs/server';
import {
  applySessionCookie,
  applySignedSessionToken,
  clearSessionCookie,
  getBackendApiUrl,
} from '@/lib/server-session';

export async function POST(req: NextRequest) {
  try {
    const { userId } = await auth();
    if (!userId) {
      return NextResponse.json({ error: 'Not signed in with Clerk' }, { status: 401 });
    }

    const user = await currentUser();
    const rawBody = await req.json().catch(() => ({}));
    const acceptCookie = rawBody?.accept_cookie !== false;

    const displayName =
      user?.fullName ||
      user?.username ||
      user?.primaryEmailAddress?.emailAddress ||
      userId;
    const phoneNumber = user?.primaryPhoneNumber?.phoneNumber || null;

    const backendRes = await fetch(`${getBackendApiUrl()}/api/auth/login`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        role: 'user',
        identifier: userId,
        display_name: displayName,
        phone_number: phoneNumber,
        passcode: '',
      }),
      cache: 'no-store',
    });

    if (!backendRes.ok) {
      const detail = await backendRes.text();
      return NextResponse.json({ error: detail || 'Session sync failed' }, { status: 502 });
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
