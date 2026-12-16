import { NextRequest, NextResponse } from 'next/server';

export const SESSION_COOKIE_NAME = 'session-id';
export const SESSION_MAX_AGE_SECONDS = 8 * 60 * 60; // 8 hours

export function getBackendApiUrl(): string {
  return (process.env.BACKEND_API_URL || 'http://127.0.0.1:8089').replace(/\/+$/, '');
}

export function isHttpsRequest(req?: NextRequest): boolean {
  if (!req) return false;
  const proto = req.headers.get('x-forwarded-proto')?.split(',')[0]?.trim().toLowerCase();
  if (proto) return proto === 'https';
  return req.nextUrl.protocol === 'https:';
}

export function applySessionCookie(res: NextResponse, sessionId: string, req?: NextRequest): void {
  res.cookies.set(SESSION_COOKIE_NAME, sessionId, {
    httpOnly: true,
    sameSite: 'lax',
    secure: isHttpsRequest(req),
    path: '/',
    maxAge: SESSION_MAX_AGE_SECONDS,
  });
}

export function clearSessionCookie(res: NextResponse, req?: NextRequest): void {
  res.cookies.set(SESSION_COOKIE_NAME, '', {
    httpOnly: true,
    sameSite: 'lax',
    secure: isHttpsRequest(req),
    path: '/',
    maxAge: 0,
  });
}

export function readSessionId(req: NextRequest): string | undefined {
  return (
    req.cookies.get(SESSION_COOKIE_NAME)?.value || req.headers.get('x-session-id') || undefined
  );
}
