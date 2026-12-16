'use client';

import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { TokenSource } from 'livekit-client';
import { FileText, Loader2, MapPin, Mic, PhoneCall, Send, ShieldAlert, X } from 'lucide-react';
import { toast } from 'sonner';
import { useSession } from '@livekit/components-react';
import type { AppConfig } from '@/app-config';
import { AgentSessionProvider } from '@/components/agents-ui/agent-session-provider';
import { AgentSessionView_01 } from '@/components/agents-ui/blocks/agent-session-view-01';
import { StartAudioButton } from '@/components/agents-ui/start-audio-button';
import { LoginGate } from '@/components/auth/LoginGate';
import { AdminControlRoom } from '@/components/control-room/AdminControlRoom';
import { ControlRoomShell } from '@/components/control-room/ControlRoomShell';
import { TicketTrackerModal } from '@/components/user-portal/TicketTrackerModal';
import { Button } from '@/components/ui/button';
import { useAgentErrors } from '@/hooks/useAgentErrors';
import { authFetch, getEphemeralSessionId, setEphemeralSessionId } from '@/lib/client-auth';
import { useI18n } from '@/lib/i18n';
import { cn } from '@/lib/shadcn/utils';
import type { IncidentRecord, PublicSession } from '@/types/incident';

function LiveVoiceSessionSetup() {
  useAgentErrors();
  return null;
}

interface UserDashboardProps {
  appConfig: AppConfig;
}

type ActiveHotspot = 'voice' | 'typing' | 'tickets' | null;

export function UserDashboard({ appConfig }: UserDashboardProps) {
  const { t } = useI18n();
  const [session, setSession] = useState<PublicSession | null>(null);
  const [checkingAuth, setCheckingAuth] = useState(true);
  const [messageText, setMessageText] = useState('');
  const [submittingText, setSubmittingText] = useState(false);
  const [callbackPhone, setCallbackPhone] = useState('');
  const [callingPhone, setCallingPhone] = useState(false);
  const [myIncidents, setMyIncidents] = useState<IncidentRecord[]>([]);
  const [selectedTicket, setSelectedTicket] = useState<IncidentRecord | null>(null);
  const [userCoords, setUserCoords] = useState<{ latitude: number; longitude: number } | null>(
    null
  );
  const [showLocationPrompt, setShowLocationPrompt] = useState(false);
  const [requestingLocation, setRequestingLocation] = useState(false);
  const [hoveredHotspot, setHoveredHotspot] = useState<ActiveHotspot>(null);
  const [pinnedHotspot, setPinnedHotspot] = useState<ActiveHotspot>(null);
  const closeTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);

  const activeCard = pinnedHotspot ?? hoveredHotspot;

  const openHover = useCallback((target: Exclude<ActiveHotspot, null>) => {
    if (closeTimerRef.current) {
      clearTimeout(closeTimerRef.current);
      closeTimerRef.current = null;
    }
    setHoveredHotspot(target);
  }, []);

  const scheduleHoverClose = useCallback(() => {
    if (closeTimerRef.current) clearTimeout(closeTimerRef.current);
    closeTimerRef.current = setTimeout(() => {
      setHoveredHotspot(null);
    }, 220);
  }, []);

  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === 'Escape') {
        setPinnedHotspot(null);
        setHoveredHotspot(null);
      }
    };
    window.addEventListener('keydown', onKeyDown);
    return () => {
      window.removeEventListener('keydown', onKeyDown);
      if (closeTimerRef.current) clearTimeout(closeTimerRef.current);
    };
  }, []);

  const ephemeralId = session ? getEphemeralSessionId() : null;
  const tokenSource = useMemo(
    () =>
      TokenSource.endpoint(
        '/api/token',
        ephemeralId ? { headers: { 'X-Session-Id': ephemeralId } } : undefined
      ),
    [ephemeralId]
  );
  const sessionOptions = useMemo(
    () => (appConfig.agentName ? { agentName: appConfig.agentName } : undefined),
    [appConfig.agentName]
  );
  const liveSession = useSession(tokenSource, sessionOptions);

  const loadSession = useCallback(async () => {
    setCheckingAuth(true);
    try {
      const res = await fetch('/api/auth/session', { cache: 'no-store' });
      if (res.ok) {
        const data = await res.json();
        setSession(data.session);
      } else {
        setSession(null);
      }
    } catch {
      setSession(null);
    } finally {
      setCheckingAuth(false);
    }
  }, []);

  const loadMyIncidents = useCallback(async (subjectId: string) => {
    try {
      const res = await authFetch('/api/control-room/incidents?include_simulated=false&limit=100', {
        cache: 'no-store',
      });
      if (!res.ok) return;
      const data = await res.json();
      const all: IncidentRecord[] = data.incidents || [];
      setMyIncidents(
        all.filter(
          (inc) =>
            inc.source_reports?.some((sr) => sr.user_id === subjectId) ||
            inc.audit_logs?.some((a) => a.actor_id === subjectId)
        )
      );
    } catch {
      // keep existing list
    }
  }, []);

  useEffect(() => {
    loadSession();
  }, [loadSession]);

  useEffect(() => {
    if (session?.subject_id && !liveSession.isConnected) {
      loadMyIncidents(session.subject_id);
    }
    if (session?.phone_number && !callbackPhone) {
      setCallbackPhone(session.phone_number);
    }
  }, [
    session?.subject_id,
    session?.phone_number,
    callbackPhone,
    liveSession.isConnected,
    loadMyIncidents,
  ]);

  useEffect(() => {
    if (!session || session.role === 'admin') return;
    try {
      const savedCoords = sessionStorage.getItem('user_geo_coords');
      if (savedCoords) {
        const parsed = JSON.parse(savedCoords) as { latitude?: number; longitude?: number };
        if (typeof parsed.latitude === 'number' && typeof parsed.longitude === 'number') {
          setUserCoords({ latitude: parsed.latitude, longitude: parsed.longitude });
          return;
        }
      }
      const seenKey = `geo_prompt_seen_${session.subject_id}`;
      if (!sessionStorage.getItem(seenKey)) {
        setShowLocationPrompt(true);
      }
    } catch {
      setShowLocationPrompt(true);
    }
  }, [session]);

  const handleEnableLocation = useCallback(() => {
    if (!session) return;
    try {
      sessionStorage.setItem(`geo_prompt_seen_${session.subject_id}`, '1');
    } catch {
      // ignore storage errors
    }
    if (typeof navigator === 'undefined' || !navigator.geolocation) {
      toast.error('Geolocation is not supported by your browser.');
      setShowLocationPrompt(false);
      return;
    }
    setRequestingLocation(true);
    navigator.geolocation.getCurrentPosition(
      (pos) => {
        const coords = {
          latitude: Number(pos.coords.latitude.toFixed(6)),
          longitude: Number(pos.coords.longitude.toFixed(6)),
        };
        setUserCoords(coords);
        try {
          sessionStorage.setItem('user_geo_coords', JSON.stringify(coords));
        } catch {
          // ignore storage errors
        }
        setRequestingLocation(false);
        setShowLocationPrompt(false);
        toast.success('Location enabled and will be attached to your incident tickets.');
      },
      () => {
        setRequestingLocation(false);
        setShowLocationPrompt(false);
        toast.info(
          'Location not enabled. You can still mention a place name or let AI extract coordinates.'
        );
      },
      { enableHighAccuracy: true, timeout: 10000, maximumAge: 60000 }
    );
  }, [session]);

  const handleDismissLocationPrompt = useCallback(() => {
    if (session) {
      try {
        sessionStorage.setItem(`geo_prompt_seen_${session.subject_id}`, '1');
      } catch {
        // ignore storage errors
      }
    }
    setShowLocationPrompt(false);
  }, [session]);

  const handleLogout = async () => {
    if (liveSession.isConnected) {
      liveSession.end();
    }
    await authFetch('/api/auth/logout', { method: 'POST' });
    if (typeof window !== 'undefined') {
      const clerkGlobal = (window as { Clerk?: { signOut?: () => Promise<void> } }).Clerk;
      if (clerkGlobal?.signOut) {
        await clerkGlobal.signOut().catch(() => {});
      }
    }
    setEphemeralSessionId(null);
    setSession(null);
    setMyIncidents([]);
  };

  const handleSubmitTextReport = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!messageText.trim() || !session) return;
    setSubmittingText(true);
    try {
      const res = await authFetch('/api/control-room/reports', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          original_message: messageText.trim(),
          source_channel: 'web_text',
          user_id: session.subject_id,
          phone_number: session.phone_number,
          user_latitude: userCoords?.latitude ?? null,
          user_longitude: userCoords?.longitude ?? null,
        }),
      });
      const body = await res.json();
      if (!res.ok) {
        toast.error(body.detail || 'Failed to submit incident report.');
        return;
      }

      if (body.dedupe_outcome === 'SAME_USER_DUPLICATE_BLOCKED') {
        toast.warning(body.message || 'Active report already exists for this location.');
      } else if (body.is_duplicate_location_update) {
        toast.info(
          `Linked to existing incident ${body.incident.ticket_reference} at this location.`
        );
      } else {
        toast.success(`Report submitted: ${body.incident.ticket_reference}`);
      }
      setMessageText('');
      await loadMyIncidents(session.subject_id);
    } catch {
      toast.error('Network error submitting report.');
    } finally {
      setSubmittingText(false);
    }
  };

  const handleRequestOutboundCall = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!callbackPhone.trim() || !session) return;
    setCallingPhone(true);
    try {
      const res = await authFetch('/api/control-room/outbound-call', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ phone_number: callbackPhone.trim() }),
      });
      const body = await res.json();
      if (!res.ok) {
        toast.error(body.detail || 'Could not start Twilio callback.');
        return;
      }
      toast.success(`Calling ${body.masked_phone} (Pooja will greet you shortly).`);
    } catch {
      toast.error('Network error starting Twilio callback.');
    } finally {
      setCallingPhone(false);
    }
  };

  if (checkingAuth) {
    return (
      <ControlRoomShell>
        <div className="flex min-h-[40dvh] items-center justify-center">
          <Loader2 className="text-muted-foreground size-6 animate-spin" />
        </div>
        {/* Ticket Tracking Modal (status + map + incoming help) */}
      {selectedTicket && (
        <TicketTrackerModal
          incident={selectedTicket}
          onClose={() => setSelectedTicket(null)}
        />
      )}
    </ControlRoomShell>
    );
  }

  if (!session) {
    return (
      <ControlRoomShell>
        <LoginGate role="auto" onAuthenticated={(s) => setSession(s)} />
        {/* Ticket Tracking Modal (status + map + incoming help) */}
      {selectedTicket && (
        <TicketTrackerModal
          incident={selectedTicket}
          onClose={() => setSelectedTicket(null)}
        />
      )}
    </ControlRoomShell>
    );
  }

  if (session.role === 'admin') {
    return <AdminControlRoom initialSession={session} onExternalLogout={handleLogout} />;
  }

  if (liveSession.isConnected) {
    return (
      <AgentSessionProvider session={liveSession}>
        <LiveVoiceSessionSetup />
        <main className="relative h-dvh w-full overflow-hidden bg-neutral-950">
          <AgentSessionView_01
            supportsChatInput={appConfig.supportsChatInput}
            supportsVideoInput={false}
            supportsScreenShare={false}
            isPreConnectBufferEnabled={appConfig.isPreConnectBufferEnabled}
            audioVisualizerType="wave"
            audioVisualizerColor="#ef4444"
            audioVisualizerWaveLineWidth={3}
            preConnectMessage="Pooja is listening — speak in English, Hindi, or Bengali"
            className="fixed inset-0"
          />
        </main>
        <StartAudioButton label="Start Audio" />
      </AgentSessionProvider>
    );
  }

  return (
    <ControlRoomShell session={session} onLogout={handleLogout} hideDefaultBackground fullBleedMain>
      {/* Full-bleed war-destruction background starting below the navbar with exact 3:2 hotspot alignment */}
      <div className="absolute inset-0 z-0 flex items-center justify-center overflow-hidden bg-[#050000]">
        <div className="relative aspect-[3/2] min-h-full min-w-full shrink-0">
          <img
            src="/images/war-destruction-bg.jpg"
            alt="War-devastated cityscape forming a child's face"
            className="h-full w-full object-cover brightness-80 contrast-115 saturate-80 select-none"
          />

          {/* Disaster Earth (/disaster.html) color grading overlay */}
          <div className="pointer-events-none absolute inset-0 bg-[#9c0000]/38 mix-blend-color" />
          <div
            className="pointer-events-none absolute inset-0"
            style={{
              background:
                'radial-gradient(circle at 50% 46%, rgba(255,51,0,0.10) 0%, rgba(20,6,6,0.45) 62%, rgba(5,0,0,0.88) 100%)',
            }}
          />

          {/* LEFT EYE HOTSPOT -> Voice Assistant */}
          <button
            type="button"
            aria-label={t.startVoiceTitle}
            aria-expanded={activeCard === 'voice'}
            onMouseEnter={() => openHover('voice')}
            onMouseLeave={scheduleHoverClose}
            onFocus={() => openHover('voice')}
            onClick={() => setPinnedHotspot((prev) => (prev === 'voice' ? null : 'voice'))}
            style={{ left: '37.5%', top: '43%' }}
            className="absolute z-20 h-[9%] w-[11%] -translate-x-1/2 -translate-y-1/2 border-0 bg-transparent outline-none"
          />

          {/* RIGHT EYE HOTSPOT -> Typed Incident Report */}
          <button
            type="button"
            aria-label={t.textReportTitle}
            aria-expanded={activeCard === 'typing'}
            onMouseEnter={() => openHover('typing')}
            onMouseLeave={scheduleHoverClose}
            onFocus={() => openHover('typing')}
            onClick={() => setPinnedHotspot((prev) => (prev === 'typing' ? null : 'typing'))}
            style={{ left: '58.5%', top: '42%' }}
            className="absolute z-20 h-[9%] w-[11%] -translate-x-1/2 -translate-y-1/2 border-0 bg-transparent outline-none"
          />

          {/* MOUTH HOTSPOT -> Report Tickets (dark rectangular opening at lower-center building) */}
          <button
            type="button"
            aria-label={t.myReportsTitle}
            aria-expanded={activeCard === 'tickets'}
            onMouseEnter={() => openHover('tickets')}
            onMouseLeave={scheduleHoverClose}
            onFocus={() => openHover('tickets')}
            onClick={() => setPinnedHotspot((prev) => (prev === 'tickets' ? null : 'tickets'))}
            style={{ left: '48.5%', top: '70.5%' }}
            className="absolute z-20 h-[8%] w-[21%] -translate-x-1/2 -translate-y-1/2 border-0 bg-transparent outline-none"
          />
        </div>
      </div>

      {/* Viewport-anchored popup cards */}
      <div className="pointer-events-none relative z-20 flex flex-1 flex-col justify-end">
        {/* POPUP CARD: Voice Assistant (Left Eye) */}
        <section
          aria-label={t.startVoiceTitle}
          onMouseEnter={() => openHover('voice')}
          onMouseLeave={scheduleHoverClose}
          className={cn(
            'absolute inset-x-3 bottom-20 z-30 max-h-[calc(100dvh-11rem)] overflow-y-auto rounded-2xl border border-[#ff4d4d]/35 bg-[#140606]/95 p-4 text-[#f6efee] shadow-[0_20px_50px_rgba(5,0,0,0.92),0_0_32px_rgba(188,11,11,0.32)] backdrop-blur-md transition-[opacity,transform] duration-200 ease-[cubic-bezier(0.23,1,0.32,1)] sm:inset-x-auto sm:top-4 sm:bottom-auto sm:left-6 sm:w-full sm:max-w-sm sm:p-5',
            activeCard === 'voice'
              ? 'pointer-events-auto translate-y-0 scale-100 opacity-100'
              : 'pointer-events-none -translate-y-1 scale-95 opacity-0'
          )}
        >
          <div className="mb-3 flex items-start justify-between gap-2">
            <div className="flex items-center gap-3">
              <div className="flex size-10 shrink-0 items-center justify-center rounded-xl border border-[#ff4d4d]/40 bg-[#bc0b0b]/25 text-[#ff4d4d]">
                <Mic className="size-5" strokeWidth={1.75} />
              </div>
              <div>
                <h1 className="text-base font-semibold text-balance text-[#f6efee]">
                  {t.startVoiceTitle}
                </h1>
                <p className="font-mono text-xs text-[#b89c9a]">
                  {session.phone_number || session.subject_id}
                </p>
              </div>
            </div>
            <button
              type="button"
              aria-label="Close voice assistant card"
              onClick={() => {
                setPinnedHotspot(null);
                setHoveredHotspot(null);
              }}
              className="inline-flex size-8 shrink-0 items-center justify-center rounded-lg text-[#b89c9a] transition-colors hover:bg-[#2a0d0d] hover:text-[#ffd8d4]"
            >
              <X className="size-4" strokeWidth={1.75} />
            </button>
          </div>

          <p className="mb-4 text-xs leading-relaxed text-pretty text-[#b89c9a]">
            {t.startVoiceDesc}
          </p>

          <div className="space-y-2.5">
            <Button
              type="button"
              size="lg"
              onClick={() => liveSession.start()}
              className="min-h-11 w-full gap-2 bg-[#bc0b0b] text-[#fff6f6] transition-transform hover:bg-[#ff3300] active:scale-[0.97]"
            >
              <Mic className="size-4 shrink-0" strokeWidth={2} />
              {t.startVoiceBtn}
            </Button>

            <form onSubmit={handleRequestOutboundCall} className="flex flex-col gap-2 sm:flex-row">
              <input
                type="tel"
                value={callbackPhone}
                onChange={(e) => setCallbackPhone(e.target.value)}
                placeholder={t.callPhonePlaceholder}
                aria-label={t.callPhoneBtn}
                className="min-h-10 flex-1 rounded-lg border border-[#ff4d4d]/30 bg-[#1b0808]/90 px-3 font-mono text-xs text-[#f6efee] placeholder:text-[#b89c9a] outline-none focus-visible:ring-2 focus-visible:ring-[#ff4d4d]"
              />
              <Button
                type="submit"
                variant="outline"
                disabled={callingPhone || !callbackPhone.trim()}
                className="min-h-10 gap-1.5 border-[#ff4d4d]/35 bg-[#1e0a0a]/90 text-[#ffd8d4] hover:bg-[#2a0d0d] hover:text-white"
              >
                {callingPhone ? (
                  <Loader2 className="size-4 shrink-0 animate-spin" />
                ) : (
                  <PhoneCall className="size-4 shrink-0" strokeWidth={1.75} />
                )}
                {t.callPhoneBtn}
              </Button>
            </form>
          </div>
        </section>

        {/* POPUP CARD: Typed Incident Report (Right Eye) */}
        <section
          aria-label={t.textReportTitle}
          onMouseEnter={() => openHover('typing')}
          onMouseLeave={scheduleHoverClose}
          className={cn(
            'absolute inset-x-3 bottom-20 z-30 max-h-[calc(100dvh-11rem)] overflow-y-auto rounded-2xl border border-[#88ccff]/35 bg-[#140606]/95 p-4 text-[#f6efee] shadow-[0_20px_50px_rgba(5,0,0,0.92),0_0_32px_rgba(136,204,255,0.18)] backdrop-blur-md transition-[opacity,transform] duration-200 ease-[cubic-bezier(0.23,1,0.32,1)] sm:inset-x-auto sm:top-4 sm:right-6 sm:bottom-auto sm:w-full sm:max-w-sm sm:p-5',
            activeCard === 'typing'
              ? 'pointer-events-auto translate-y-0 scale-100 opacity-100'
              : 'pointer-events-none -translate-y-1 scale-95 opacity-0'
          )}
        >
          <div className="mb-3 flex items-start justify-between gap-2">
            <div className="flex items-center gap-3">
              <div className="flex size-10 shrink-0 items-center justify-center rounded-xl border border-[#88ccff]/35 bg-[#1b0808] text-[#88ccff]">
                <ShieldAlert className="size-5" strokeWidth={1.75} />
              </div>
              <div>
                <h2 className="text-base font-semibold text-balance text-[#f6efee]">
                  {t.textReportTitle}
                </h2>
                <p className="text-xs text-pretty text-[#b89c9a]">{t.textReportDesc}</p>
              </div>
            </div>
            <button
              type="button"
              aria-label="Close typed report card"
              onClick={() => {
                setPinnedHotspot(null);
                setHoveredHotspot(null);
              }}
              className="inline-flex size-8 shrink-0 items-center justify-center rounded-lg text-[#b89c9a] transition-colors hover:bg-[#2a0d0d] hover:text-[#ffd8d4]"
            >
              <X className="size-4" strokeWidth={1.75} />
            </button>
          </div>

          <form onSubmit={handleSubmitTextReport} className="space-y-3">
            <textarea
              rows={4}
              value={messageText}
              onChange={(e) => setMessageText(e.target.value)}
              placeholder={t.textReportPlaceholder}
              aria-label={t.textReportTitle}
              className="w-full rounded-xl border border-[#ff4d4d]/30 bg-[#1b0808]/90 p-3 text-sm text-[#f6efee] placeholder:text-[#b89c9a] outline-none focus-visible:ring-2 focus-visible:ring-[#88ccff]"
            />
            <div className="flex items-center justify-between gap-2 text-[11px]">
              {userCoords ? (
                <span className="inline-flex items-center gap-1.5 font-mono text-[#88ccff] tabular-nums">
                  <MapPin className="size-3.5 shrink-0" strokeWidth={1.75} />
                  Location attached ({userCoords.latitude.toFixed(4)},{' '}
                  {userCoords.longitude.toFixed(4)})
                </span>
              ) : (
                <button
                  type="button"
                  onClick={handleEnableLocation}
                  disabled={requestingLocation}
                  className="inline-flex items-center gap-1.5 font-medium text-[#ffd8d4] underline-offset-2 hover:text-white hover:underline"
                >
                  <MapPin className="size-3.5 shrink-0 text-[#ff4d4d]" strokeWidth={1.75} />
                  {requestingLocation ? 'Getting location...' : 'Enable your location'}
                </button>
              )}
            </div>

            <Button
              type="submit"
              disabled={submittingText || !messageText.trim()}
              className="min-h-11 w-full gap-2 bg-[#bc0b0b] text-[#fff6f6] transition-transform hover:bg-[#ff3300] active:scale-[0.97]"
            >
              {submittingText ? (
                <Loader2 className="size-4 animate-spin" />
              ) : (
                <Send className="size-4 shrink-0" strokeWidth={1.75} />
              )}
              {t.submitReportBtn}
            </Button>
          </form>
        </section>

        {/* POPUP CARD: Citizen Report Tickets (Mouth) */}
        <section
          aria-label={t.myReportsTitle}
          onMouseEnter={() => openHover('tickets')}
          onMouseLeave={scheduleHoverClose}
          className={cn(
            'absolute inset-x-3 bottom-20 z-30 max-h-[calc(100dvh-11rem)] overflow-y-auto rounded-2xl border border-[#ff4d4d]/35 bg-[#140606]/95 p-4 text-[#f6efee] shadow-[0_20px_50px_rgba(5,0,0,0.92),0_0_32px_rgba(188,11,11,0.3)] backdrop-blur-md transition-[opacity,transform] duration-200 ease-[cubic-bezier(0.23,1,0.32,1)] sm:inset-x-auto sm:bottom-4 sm:left-1/2 sm:w-[calc(100%-2rem)] sm:max-w-2xl sm:-translate-x-1/2 sm:p-5',
            activeCard === 'tickets'
              ? 'pointer-events-auto translate-y-0 scale-100 opacity-100'
              : 'pointer-events-none translate-y-2 scale-95 opacity-0'
          )}
        >
          <div className="mb-3 flex items-center justify-between gap-2">
            <div className="flex items-center gap-2.5">
              <FileText className="size-4.5 shrink-0 text-[#ff4d4d]" strokeWidth={1.75} />
              <h2 className="text-base font-semibold text-balance text-[#f6efee]">
                {t.myReportsTitle}
              </h2>
            </div>
            <div className="flex items-center gap-2">
              <Button
                type="button"
                variant="outline"
                size="sm"
                onClick={() => loadMyIncidents(session.subject_id)}
                className="min-h-9 border-[#ff4d4d]/35 bg-[#1e0a0a]/90 text-[#ffd8d4] hover:bg-[#2a0d0d] hover:text-white"
              >
                Refresh
              </Button>
              <button
                type="button"
                aria-label="Close report tickets card"
                onClick={() => {
                  setPinnedHotspot(null);
                  setHoveredHotspot(null);
                }}
                className="inline-flex size-8 shrink-0 items-center justify-center rounded-lg text-[#b89c9a] transition-colors hover:bg-[#2a0d0d] hover:text-[#ffd8d4]"
              >
                <X className="size-4" strokeWidth={1.75} />
              </button>
            </div>
          </div>

          {myIncidents.length === 0 ? (
            <p className="text-sm text-[#b89c9a]">{t.noReportsYet}</p>
          ) : (
            <div className="grid max-h-56 gap-3 overflow-y-auto pr-1 md:grid-cols-2">
              {myIncidents.map((inc) => (
                <button
                  key={inc.id}
                  type="button"
                  onClick={() => setSelectedTicket(inc)}
                  className="w-full cursor-pointer rounded-xl border border-[#ff4d4d]/25 bg-[#1b0808]/90 p-3.5 text-left transition-colors hover:border-[#88ccff]/50 hover:bg-[#2a0d0d]/85 active:scale-[0.99]"
                >
                  <div className="mb-1.5 flex items-center justify-between gap-2">
                    <span className="font-mono text-xs font-bold text-[#ffd8d4]">
                      {inc.ticket_reference}
                    </span>
                    <span className="text-[11px] font-medium text-[#88ccff]">Track →</span>
                  </div>
                  <p className="mb-1.5 line-clamp-2 text-xs leading-relaxed text-pretty text-[#f6efee]">
                    {inc.original_message}
                  </p>
                  <div className="flex flex-wrap gap-3 font-mono text-[11px] text-[#88ccff]/90 tabular-nums">
                    <span>Location: {inc.location_text || 'Unknown'}</span>
                  </div>
                </button>
              ))}
            </div>
          )}
        </section>

        {/* Mobile-friendly bottom action bar for touch devices */}
        <div className="pointer-events-auto fixed inset-x-0 bottom-0 z-20 grid grid-cols-3 gap-2 bg-gradient-to-t from-[#050000] via-[#050000]/90 to-transparent px-3 pt-3 pb-[max(0.75rem,env(safe-area-inset-bottom))] sm:hidden">
          <Button
            type="button"
            size="sm"
            onClick={() => setPinnedHotspot((prev) => (prev === 'voice' ? null : 'voice'))}
            className="min-h-11 gap-1.5 bg-[#bc0b0b] px-2 text-xs text-[#fff6f6] hover:bg-[#ff3300]"
          >
            <Mic className="size-4 shrink-0" />
            <span className="truncate">Voice</span>
          </Button>
          <Button
            type="button"
            size="sm"
            variant="outline"
            onClick={() => setPinnedHotspot((prev) => (prev === 'typing' ? null : 'typing'))}
            className="min-h-11 gap-1.5 border-[#88ccff]/40 bg-[#140606]/95 px-2 text-xs text-[#88ccff]"
          >
            <ShieldAlert className="size-4 shrink-0" />
            <span className="truncate">Report</span>
          </Button>
          <Button
            type="button"
            size="sm"
            variant="outline"
            onClick={() => setPinnedHotspot((prev) => (prev === 'tickets' ? null : 'tickets'))}
            className="min-h-11 gap-1.5 border-[#ff4d4d]/35 bg-[#140606]/95 px-2 text-xs text-[#ffd8d4]"
          >
            <FileText className="size-4 shrink-0" />
            <span className="truncate">Tickets ({myIncidents.length})</span>
          </Button>
        </div>
      </div>

      {/* System "Enable your location" popup on user dashboard landing */}
      {showLocationPrompt && (
        <div
          role="dialog"
          aria-modal="true"
          aria-labelledby="enable-location-title"
          className="fixed inset-0 z-50 flex items-center justify-center bg-[#050000]/75 p-4 backdrop-blur-sm"
        >
          <div className="w-full max-w-md rounded-2xl border border-[#ff4d4d]/35 bg-[#140606]/95 p-6 text-[#f6efee] shadow-[0_24px_64px_rgba(5,0,0,0.95),0_0_36px_rgba(188,11,11,0.35)]">
            <div className="mb-4 flex items-start gap-3">
              <div className="flex size-11 shrink-0 items-center justify-center rounded-xl border border-[#88ccff]/35 bg-[#1b0808] text-[#88ccff]">
                <MapPin className="size-5" strokeWidth={1.75} />
              </div>
              <div>
                <h2 id="enable-location-title" className="text-base font-semibold text-balance">
                  Enable your location
                </h2>
                <p className="mt-1 text-xs leading-relaxed text-pretty text-[#b89c9a]">
                  Allow location access so your coordinates are attached to your incident tickets for
                  admin verification. If skipped, admins can still use your typed place name or
                  AI-extracted location.
                </p>
              </div>
            </div>

            <div className="flex flex-col-reverse gap-2 sm:flex-row sm:justify-end">
              <Button
                type="button"
                variant="outline"
                onClick={handleDismissLocationPrompt}
                disabled={requestingLocation}
                className="min-h-10 border-[#ff4d4d]/35 bg-[#1e0a0a]/90 text-[#ffd8d4] hover:bg-[#2a0d0d] hover:text-white"
              >
                Not now
              </Button>
              <Button
                type="button"
                onClick={handleEnableLocation}
                disabled={requestingLocation}
                className="min-h-10 gap-2 bg-[#bc0b0b] text-[#fff6f6] hover:bg-[#ff3300]"
              >
                {requestingLocation ? (
                  <Loader2 className="size-4 animate-spin" />
                ) : (
                  <MapPin className="size-4 shrink-0" strokeWidth={1.75} />
                )}
                Enable location
              </Button>
            </div>
          </div>
        </div>
      )}
      {/* Ticket Tracking Modal (status + map + incoming help) */}
      {selectedTicket && (
        <TicketTrackerModal
          incident={selectedTicket}
          onClose={() => setSelectedTicket(null)}
        />
      )}
    </ControlRoomShell>
  );
}
