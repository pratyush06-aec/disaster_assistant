'use client';

import React, { useState } from 'react';
import { AlertTriangle, LogOut, User, X } from 'lucide-react';
import { DropdownMenu } from 'radix-ui';
import { cn } from '@/lib/shadcn/utils';
import { useI18n } from '@/lib/i18n';
import type { PublicSession } from '@/types/incident';

interface ControlRoomShellProps {
  session?: PublicSession | null;
  onLogout?: () => void;
  hideDefaultBackground?: boolean;
  fullBleedMain?: boolean;
  children: React.ReactNode;
}

export function ControlRoomShell({
  session,
  onLogout,
  hideDefaultBackground = false,
  fullBleedMain = false,
  children,
}: ControlRoomShellProps) {
  const { t } = useI18n();
  const [showDisclaimer, setShowDisclaimer] = useState(true);
  const displayName = session?.display_name || session?.subject_id || 'User';

  return (
    <div className="relative flex min-h-dvh flex-col overflow-x-hidden bg-[#050000] text-[#f6efee]">

      {/* Top Prototype Disclaimer with dismiss control (Section 7.8) */}
      {showDisclaimer && (
        <div
          role="status"
          className="relative z-30 border-b border-[#ff4d4d]/30 bg-[#1a0606]/85 px-4 py-2 text-xs text-[#ffd8d4] backdrop-blur-sm"
        >
          <div className="mx-auto flex max-w-7xl items-center justify-between gap-3">
            <div className="flex items-center gap-2">
              <AlertTriangle className="size-4 shrink-0 text-[#ff4d4d]" strokeWidth={1.75} />
              <p className="leading-snug text-pretty">{t.disclaimer}</p>
            </div>
            <button
              type="button"
              aria-label={t.dismissWarning}
              onClick={() => setShowDisclaimer(false)}
              className="inline-flex size-8 shrink-0 items-center justify-center rounded-md text-[#ffd8d4]/80 transition-colors hover:bg-[#ff4d4d]/20 hover:text-white active:scale-[0.96]"
            >
              <X className="size-4" strokeWidth={1.75} />
            </button>
          </div>
        </div>
      )}

      {/* Navbar hidden before auth; shown after signing in with right-side circular profile dropdown */}
      {session && (
        <header className="relative z-20 mx-auto w-full max-w-7xl px-3 pt-[max(0.75rem,env(safe-area-inset-top))] pb-2 sm:px-6 sm:py-3">
          <div className="border-border/80 bg-card/90 flex items-center justify-between gap-3 rounded-full border px-4 py-2 shadow-md backdrop-blur-md sm:px-5 sm:py-2.5">
            <div className="flex items-center gap-3">
              <div className="flex size-10 shrink-0 items-center justify-center rounded-full border border-red-500/30 bg-red-500/15 text-red-400">
                <span className="text-base font-bold tracking-tight">P</span>
              </div>
              <span className="text-sm font-semibold tracking-tight text-balance">{t.appName}</span>
            </div>

            <DropdownMenu.Root>
              <DropdownMenu.Trigger asChild>
                <button
                  type="button"
                  aria-label="User profile menu"
                  className="border-border bg-background hover:bg-accent inline-flex size-10 shrink-0 items-center justify-center rounded-full border text-sm font-semibold transition-colors outline-none focus-visible:ring-2 active:scale-[0.96]"
                >
                  <User className="size-4.5 shrink-0" strokeWidth={1.75} />
                </button>
              </DropdownMenu.Trigger>
              <DropdownMenu.Portal>
                <DropdownMenu.Content
                  align="end"
                  sideOffset={8}
                  className="border-border bg-card text-foreground z-50 min-w-44 rounded-xl border p-1.5 shadow-lg"
                >
                  <DropdownMenu.Label className="px-2.5 py-1.5 text-xs font-semibold">
                    {displayName}
                  </DropdownMenu.Label>
                  <DropdownMenu.Separator className="bg-border my-1 h-px" />
                  {onLogout && (
                    <DropdownMenu.Item
                      onSelect={onLogout}
                      className="focus:bg-accent flex min-h-9 cursor-pointer items-center gap-2 rounded-lg px-2.5 text-xs font-medium text-red-400 outline-none"
                    >
                      <LogOut className="size-3.5 shrink-0" strokeWidth={1.75} />
                      {t.signOut}
                    </DropdownMenu.Item>
                  )}
                </DropdownMenu.Content>
              </DropdownMenu.Portal>
            </DropdownMenu.Root>
          </div>
        </header>
      )}

      <div className="relative flex flex-1 flex-col overflow-hidden">
        {/* Disaster-graded war destruction background starting below the navbar */}
        {session && !hideDefaultBackground && (
          <div className="pointer-events-none absolute inset-0 z-0 overflow-hidden">
            <img
              src="/images/war-destruction-bg.jpg"
              alt=""
              aria-hidden="true"
              className="h-full w-full object-cover opacity-55 brightness-75 contrast-115 saturate-75"
            />
            <div className="absolute inset-0 bg-[#9c0000]/35 mix-blend-color" />
            <div
              className="absolute inset-0"
              style={{
                background:
                  'radial-gradient(circle at 50% 42%, rgba(255,51,0,0.08) 0%, rgba(20,6,6,0.68) 60%, rgba(5,0,0,0.94) 100%)',
              }}
            />
          </div>
        )}

        <main
          className={cn(
            'relative z-10 flex w-full flex-1 flex-col',
            !fullBleedMain && 'mx-auto max-w-7xl px-4 py-6 sm:px-6'
          )}
        >
          {children}
        </main>
      </div>
    </div>
  );
}
