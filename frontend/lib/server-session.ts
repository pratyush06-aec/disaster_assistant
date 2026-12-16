import { createHash, timingSafeEqual } from 'node:crypto';
import { SignJWT, jwtVerify } from 'jose';
import { NextRequest, NextResponse } from 'next/server';

export const SESSION_COOKIE_NAME = 'session-id';
export const SESSION_TOKEN_COOKIE = 'disaster-session-token';
export const ACCOUNT_BACKUP_COOKIE = 'disaster-account-backup';
export const SESSION_MAX_AGE_SECONDS = 8 * 60 * 60; // 8 hours
const ACCOUNT_BACKUP_MAX_AGE_SECONDS = 30 * 24 * 60 * 60; // 30 days

export interface SignedSessionPayload {
  role: 'user' | 'admin';
  subject_id: string;
  display_name?: string | null;
  phone_number?: string | null;
}

interface AccountBackupPayload {
  username: string;
  display_name?: string | null;
  phone_number?: string | null;
  passcode_digest: string;
}

function getSigningSecret(): Uint8Array {
  const raw =
    process.env.SESSION_SECRET ||
    process.env.LIVEKIT_API_SECRET ||
    process.env.CLERK_SECRET_KEY ||
    'disaster-response-session-fallback-key';
  return new TextEncoder().encode(raw);
}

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

export async function applySignedSessionToken(
  res: NextResponse,
  payload: SignedSessionPayload,
  req?: NextRequest
): Promise<void> {
  const token = await new SignJWT({
    role: payload.role,
    subject_id: payload.subject_id,
    display_name: payload.display_name ?? null,
    phone_number: payload.phone_number ?? null,
  })
    .setProtectedHeader({ alg: 'HS256' })
    .setIssuedAt()
    .setExpirationTime(`${SESSION_MAX_AGE_SECONDS}s`)
    .sign(getSigningSecret());

  res.cookies.set(SESSION_TOKEN_COOKIE, token, {
    httpOnly: true,
    sameSite: 'lax',
    secure: isHttpsRequest(req),
    path: '/',
    maxAge: SESSION_MAX_AGE_SECONDS,
  });
}

export async function readSignedSessionToken(
  req: NextRequest
): Promise<SignedSessionPayload | null> {
  const token = req.cookies.get(SESSION_TOKEN_COOKIE)?.value;
  if (!token) return null;
  try {
    const { payload } = await jwtVerify(token, getSigningSecret());
    if (
      (payload.role !== 'user' && payload.role !== 'admin') ||
      typeof payload.subject_id !== 'string'
    ) {
      return null;
    }
    return {
      role: payload.role,
      subject_id: payload.subject_id,
      display_name: typeof payload.display_name === 'string' ? payload.display_name : null,
      phone_number: typeof payload.phone_number === 'string' ? payload.phone_number : null,
    };
  } catch {
    return null;
  }
}

function hashPasscodeForCookie(username: string, passcode: string): string {
  return createHash('sha256')
    .update(`${username.trim().toLowerCase()}:${passcode}`)
    .digest('hex');
}

export async function applyAccountBackupCookie(
  res: NextResponse,
  account: {
    username: string;
    display_name?: string | null;
    phone_number?: string | null;
    passcode: string;
  },
  req?: NextRequest
): Promise<void> {
  const token = await new SignJWT({
    username: account.username.trim(),
    display_name: account.display_name ?? account.username.trim(),
    phone_number: account.phone_number ?? null,
    passcode_digest: hashPasscodeForCookie(account.username, account.passcode),
  })
    .setProtectedHeader({ alg: 'HS256' })
    .setIssuedAt()
    .setExpirationTime(`${ACCOUNT_BACKUP_MAX_AGE_SECONDS}s`)
    .sign(getSigningSecret());

  res.cookies.set(ACCOUNT_BACKUP_COOKIE, token, {
    httpOnly: true,
    sameSite: 'lax',
    secure: isHttpsRequest(req),
    path: '/',
    maxAge: ACCOUNT_BACKUP_MAX_AGE_SECONDS,
  });
}

export async function verifyAccountBackupCookie(
  req: NextRequest,
  username: string,
  passcode: string
): Promise<{ display_name?: string | null; phone_number?: string | null } | null> {
  const token = req.cookies.get(ACCOUNT_BACKUP_COOKIE)?.value;
  if (!token) return null;
  try {
    const { payload } = await jwtVerify(token, getSigningSecret());
    const data = payload as unknown as AccountBackupPayload;
    if (
      typeof data.username !== 'string' ||
      typeof data.passcode_digest !== 'string' ||
      data.username.trim().toLowerCase() !== username.trim().toLowerCase()
    ) {
      return null;
    }
    const candidate = Buffer.from(hashPasscodeForCookie(username, passcode), 'hex');
    const stored = Buffer.from(data.passcode_digest, 'hex');
    if (candidate.length !== stored.length || !timingSafeEqual(candidate, stored)) {
      return null;
    }
    return {
      display_name: data.display_name ?? username.trim(),
      phone_number: data.phone_number ?? null,
    };
  } catch {
    return null;
  }
}

export function clearSessionCookie(res: NextResponse, req?: NextRequest): void {
  const opts = {
    httpOnly: true,
    sameSite: 'lax' as const,
    secure: isHttpsRequest(req),
    path: '/',
    maxAge: 0,
  };
  res.cookies.set(SESSION_COOKIE_NAME, '', opts);
  res.cookies.set(SESSION_TOKEN_COOKIE, '', opts);
}

export function readSessionId(req: NextRequest): string | undefined {
  return (
    req.cookies.get(SESSION_COOKIE_NAME)?.value || req.headers.get('x-session-id') || undefined
  );
}
