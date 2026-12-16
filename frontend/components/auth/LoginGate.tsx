'use client';

import React, { useEffect, useRef, useState } from 'react';
import { SignIn, SignUp, useUser } from '@clerk/nextjs';
import { Cookie, KeyRound, Loader2, ShieldOff, UserCheck } from 'lucide-react';
import { toast } from 'sonner';
import { Button } from '@/components/ui/button';
import { setEphemeralSessionId } from '@/lib/client-auth';
import { type UiLanguage, useI18n } from '@/lib/i18n';
import { cn } from '@/lib/shadcn/utils';
import type { PublicSession } from '@/types/incident';

interface LoginGateProps {
  role?: 'user' | 'admin' | 'auto';
  onAuthenticated: (session: PublicSession) => void;
}

const LANG_OPTIONS: Array<{ value: UiLanguage; label: string }> = [
  { value: 'en', label: 'English' },
  { value: 'hi', label: 'हिन्दी' },
  { value: 'bn', label: 'বাংলা' },
];

const CLERK_ENABLED = Boolean(process.env.NEXT_PUBLIC_CLERK_PUBLISHABLE_KEY);

const CLERK_APPEARANCE = {
  variables: {
    colorPrimary: '#bc0b0b',
    colorBackground: 'rgba(20, 6, 6, 0.72)',
    colorText: '#f6efee',
    colorTextSecondary: '#b89c9a',
    colorInputBackground: 'rgba(5, 0, 0, 0.65)',
    colorInputText: '#f6efee',
    borderRadius: '0.75rem',
  },
  elements: {
    card: 'border border-[#ff4d4d]/25 backdrop-blur-md shadow-2xl',
    formButtonPrimary: 'bg-[#bc0b0b] hover:bg-[#ff3300] text-[#fff6f6]',
    footerActionLink: 'text-[#ff4d4d] hover:text-[#ff3300]',
  },
};

function ClerkCitizenAuth({
  acceptCookie,
  onAuthenticated,
  onSwitchToOperator,
}: {
  acceptCookie: boolean;
  onAuthenticated: (session: PublicSession) => void;
  onSwitchToOperator: () => void;
}) {
  const { isLoaded, isSignedIn, user } = useUser();
  const [mode, setMode] = useState<'signin' | 'signup'>('signin');
  const [syncing, setSyncing] = useState(false);
  const syncedRef = useRef(false);

  useEffect(() => {
    if (!isLoaded || !isSignedIn || !user || syncedRef.current) return;
    syncedRef.current = true;
    setSyncing(true);
    fetch('/api/auth/clerk-session', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ accept_cookie: acceptCookie }),
    })
      .then(async (res) => {
        if (!res.ok) throw new Error('Sync failed');
        const data = await res.json();
        setEphemeralSessionId(
          data.cookie_accepted === false && data.ephemeral_session_id
            ? String(data.ephemeral_session_id)
            : null
        );
        onAuthenticated(data.session);
      })
      .catch(() => {
        syncedRef.current = false;
        setSyncing(false);
      });
  }, [isLoaded, isSignedIn, user, acceptCookie, onAuthenticated]);

  if (syncing || (isLoaded && isSignedIn)) {
    return (
      <div className="bg-card/55 border-border/80 pointer-events-auto flex w-full flex-col items-center justify-center gap-3 rounded-2xl border p-8 shadow-2xl backdrop-blur-md">
        <Loader2 className="size-6 animate-spin text-[#ff4d4d]" />
        <p className="text-sm text-[#ffd8d4]">Preparing your dashboard...</p>
      </div>
    );
  }

  return (
    <div className="pointer-events-auto flex w-full flex-col items-center gap-3">
      <div className="border-border/80 bg-card/65 grid w-full max-w-sm grid-cols-2 rounded-xl border p-1 text-xs backdrop-blur-md">
        <button
          type="button"
          onClick={() => setMode('signin')}
          className={cn(
            'rounded-lg py-2 font-medium transition-colors',
            mode === 'signin'
              ? 'bg-[#bc0b0b] text-[#fff6f6]'
              : 'text-[#b89c9a] hover:text-[#f6efee]'
          )}
        >
          Sign In
        </button>
        <button
          type="button"
          onClick={() => setMode('signup')}
          className={cn(
            'rounded-lg py-2 font-medium transition-colors',
            mode === 'signup'
              ? 'bg-[#bc0b0b] text-[#fff6f6]'
              : 'text-[#b89c9a] hover:text-[#f6efee]'
          )}
        >
          Sign Up
        </button>
      </div>

      {mode === 'signin' ? (
        <SignIn routing="hash" appearance={CLERK_APPEARANCE} />
      ) : (
        <SignUp routing="hash" appearance={CLERK_APPEARANCE} />
      )}

      <button
        type="button"
        onClick={onSwitchToOperator}
        className="text-xs text-[#b89c9a] underline-offset-4 hover:text-[#ffd8d4] hover:underline"
      >
        Control Room Operator Sign In →
      </button>
    </div>
  );
}

export function LoginGate({ role = 'auto', onAuthenticated }: LoginGateProps) {
  const { lang, setLang, t } = useI18n();
  const [forceOperatorForm, setForceOperatorForm] = useState(role === 'admin');
  const [authMode, setAuthMode] = useState<'signin' | 'signup'>('signin');
  const [identifier, setIdentifier] = useState('');
  const [phoneNumber, setPhoneNumber] = useState('');
  const [passcode, setPasscode] = useState('');
  const [acceptCookie, setAcceptCookie] = useState(true);
  const [cookiePopupOpen, setCookiePopupOpen] = useState(true);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    if (!identifier.trim()) {
      setError('Identifier is required.');
      return;
    }
    if (!passcode.trim()) {
      setError('Passcode is required.');
      return;
    }
    if (authMode === 'signup' && passcode.length < 4) {
      setError('Passcode must be at least 4 characters.');
      return;
    }
    setSubmitting(true);
    try {
      const endpoint = authMode === 'signup' ? '/api/auth/signup' : '/api/auth/login';
      const bodyPayload =
        authMode === 'signup'
          ? {
              identifier: identifier.trim(),
              display_name: identifier.trim(),
              phone_number: phoneNumber.trim() || null,
              passcode,
              accept_cookie: acceptCookie,
            }
          : {
              role,
              identifier: identifier.trim(),
              display_name: identifier.trim(),
              passcode,
              accept_cookie: acceptCookie,
            };
      const res = await fetch(endpoint, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(bodyPayload),
      });
      if (!res.ok) {
        const body = await res.json().catch(() => ({}));
        if (body.code === 'USER_NOT_FOUND' && authMode === 'signin' && role !== 'admin') {
          setAuthMode('signup');
          setError(null);
          return;
        }
        setError(body.error || 'Authentication failed. Check credentials.');
        return;
      }
      const data = await res.json();
      setEphemeralSessionId(
        data.cookie_accepted === false && data.ephemeral_session_id
          ? String(data.ephemeral_session_id)
          : null
      );
      toast.success(
        data.cookie_accepted === false ? 'Signed in (tab-only, no cookie stored)' : 'Signed in'
      );
      onAuthenticated(data.session);
    } catch {
      setError('Unable to reach authentication service.');
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <>
      {/* Existing Cloned Three.js Disaster Earth Background */}
      <iframe
        src="/disaster.html"
        title="Disaster Globe Background"
        className="pointer-events-auto fixed inset-0 z-0 h-full w-full border-0 opacity-90"
      />

      {/* Auth Card centered cleanly over the interactive background globe */}
      <div className="pointer-events-none relative z-10 mx-auto flex w-full max-w-lg flex-1 items-center justify-center px-3 py-4 pb-40 sm:px-4 sm:py-6 sm:pb-24">
        {CLERK_ENABLED && !forceOperatorForm && role !== 'admin' ? (
          <ClerkCitizenAuth
            acceptCookie={acceptCookie}
            onAuthenticated={onAuthenticated}
            onSwitchToOperator={() => setForceOperatorForm(true)}
          />
        ) : (
        <div className="bg-card/55 border-border/80 pointer-events-auto w-full rounded-2xl border p-5 shadow-2xl backdrop-blur-md sm:p-8">
          <div className="mb-6 flex items-center justify-between gap-3">
            <div className="flex items-center gap-3.5">
              <div className="flex size-11 shrink-0 items-center justify-center rounded-xl border border-red-500/30 bg-red-500/15 text-red-400">
                <UserCheck className="size-5.5" strokeWidth={1.75} />
              </div>
              <h1 className="text-xl font-semibold text-balance">
                {authMode === 'signup' ? 'Create Account' : t.signInBtn}
              </h1>
            </div>

            {role !== 'admin' && (
              <div className="border-border bg-background/55 grid grid-cols-2 rounded-lg border p-0.5 text-xs">
                <button
                  type="button"
                  onClick={() => {
                    setAuthMode('signin');
                    setError(null);
                  }}
                  className={cn(
                    'rounded-md px-2.5 py-1.5 font-medium transition-colors',
                    authMode === 'signin'
                      ? 'bg-primary text-primary-foreground'
                      : 'text-muted-foreground hover:text-foreground'
                  )}
                >
                  Sign In
                </button>
                <button
                  type="button"
                  onClick={() => {
                    setAuthMode('signup');
                    setError(null);
                  }}
                  className={cn(
                    'rounded-md px-2.5 py-1.5 font-medium transition-colors',
                    authMode === 'signup'
                      ? 'bg-primary text-primary-foreground'
                      : 'text-muted-foreground hover:text-foreground'
                  )}
                >
                  Sign Up
                </button>
              </div>
            )}
          </div>

          <form onSubmit={handleSubmit} className="space-y-5">
            {/* Language choice inside auth */}
            <div>
              <span className="mb-1.5 block text-xs font-medium tracking-wide uppercase">
                {t.languageLabel}
              </span>
              <div role="group" aria-label={t.languageLabel} className="grid grid-cols-3 gap-2">
                {LANG_OPTIONS.map((opt) => (
                  <button
                    key={opt.value}
                    type="button"
                    aria-pressed={lang === opt.value}
                    onClick={() => setLang(opt.value)}
                    className={cn(
                      'min-h-10 rounded-lg border px-2 text-xs font-medium transition-colors',
                      lang === opt.value
                        ? 'border-primary bg-primary text-primary-foreground'
                        : 'border-border bg-background/55 text-muted-foreground hover:text-foreground'
                    )}
                  >
                    {opt.label}
                  </button>
                ))}
              </div>
            </div>

            <div>
              <label
                htmlFor={`login-id-${role}`}
                className="mb-1.5 block text-xs font-medium tracking-wide uppercase"
              >
                {t.identifierLabel}
              </label>
              <input
                id={`login-id-${role}`}
                type="text"
                required
                value={identifier}
                onChange={(e) => setIdentifier(e.target.value)}
                placeholder="e.g. Asha Devi / user-id"
                className="border-input bg-background/55 focus-visible:ring-ring min-h-12 w-full rounded-lg border px-3.5 text-sm outline-none focus-visible:ring-2"
              />
            </div>

            {authMode === 'signup' && (
              <div>
                <label
                  htmlFor={`login-phone-${role}`}
                  className="mb-1.5 block text-xs font-medium tracking-wide uppercase"
                >
                  Phone Number (Optional)
                </label>
                <input
                  id={`login-phone-${role}`}
                  type="tel"
                  value={phoneNumber}
                  onChange={(e) => setPhoneNumber(e.target.value)}
                  placeholder="+91 98765 43210"
                  className="border-input bg-background/55 focus-visible:ring-ring min-h-12 w-full rounded-lg border px-3.5 font-mono text-sm outline-none focus-visible:ring-2"
                />
              </div>
            )}

            <div>
              <label
                htmlFor={`login-pass-${role}`}
                className="mb-1.5 block text-xs font-medium tracking-wide uppercase"
              >
                {t.userPasscodeLabel}
              </label>
              <input
                id={`login-pass-${role}`}
                type="password"
                required
                value={passcode}
                onChange={(e) => setPasscode(e.target.value)}
                placeholder={t.userPasscodePlaceholder}
                className="border-input bg-background/85 focus-visible:ring-ring min-h-11 w-full rounded-lg border px-3 text-sm outline-none focus-visible:ring-2"
              />
            </div>

            {error && (
              <p role="alert" className="text-sm font-medium text-red-400">
                {error}
              </p>
            )}

            <Button
              type="submit"
              disabled={submitting}
              className="min-h-11 w-full gap-2 transition-transform active:scale-[0.96]"
            >
              {submitting ? (
                <Loader2 className="size-4 animate-spin" />
              ) : (
                <KeyRound className="size-4 shrink-0" strokeWidth={1.75} />
              )}
              {authMode === 'signup' ? 'Create Account' : t.signInBtn}
            </Button>

            {CLERK_ENABLED && forceOperatorForm && role !== 'admin' && (
              <button
                type="button"
                onClick={() => setForceOperatorForm(false)}
                className="block w-full text-center text-xs text-[#b89c9a] underline-offset-4 hover:text-[#ffd8d4] hover:underline"
              >
                ← Back to Citizen Sign In / Sign Up
              </button>
            )}
          </form>
        </div>
        )}
      </div>

      {/* Footer Cookie Consent Popup — completely disappears once accepted or rejected */}
      {cookiePopupOpen && (
        <aside
          role="region"
          aria-label={t.cookiePreferenceTitle}
          className="fixed inset-x-4 bottom-4 z-50 mx-auto max-w-3xl pb-[env(safe-area-inset-bottom)]"
        >
          <div className="border-border bg-card/95 flex flex-col justify-between gap-3 rounded-2xl border p-4 shadow-xl backdrop-blur-md sm:flex-row sm:items-center">
            <div className="flex items-start gap-2.5">
              <Cookie className="text-primary mt-0.5 size-5 shrink-0" strokeWidth={1.75} />
              <div className="space-y-0.5">
                <p className="text-xs font-semibold">{t.cookiePreferenceTitle}</p>
                <p className="text-muted-foreground text-xs leading-snug text-pretty">
                  {t.cookieBannerMsg}
                </p>
              </div>
            </div>
            <div className="flex shrink-0 flex-wrap items-center gap-2">
              <button
                type="button"
                aria-pressed={acceptCookie}
                onClick={() => {
                  setAcceptCookie(true);
                  setCookiePopupOpen(false);
                }}
                className="inline-flex min-h-10 items-center gap-1.5 rounded-xl border border-emerald-500/50 bg-emerald-500/15 px-3 text-xs font-medium text-emerald-300 transition-colors hover:bg-emerald-500/25"
              >
                <Cookie className="size-3.5 shrink-0" />
                {t.acceptCookieLabel}
              </button>
              <button
                type="button"
                aria-pressed={!acceptCookie}
                onClick={() => {
                  setAcceptCookie(false);
                  setCookiePopupOpen(false);
                }}
                className="inline-flex min-h-10 items-center gap-1.5 rounded-xl border border-amber-500/50 bg-amber-500/15 px-3 text-xs font-medium text-amber-300 transition-colors hover:bg-amber-500/25"
              >
                <ShieldOff className="size-3.5 shrink-0" />
                {t.rejectCookieLabel}
              </button>
            </div>
          </div>
        </aside>
      )}
    </>
  );
}
