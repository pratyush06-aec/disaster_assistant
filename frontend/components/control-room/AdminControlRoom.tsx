'use client';

import React, { useCallback, useEffect, useMemo, useState } from 'react';
import {
  Activity,
  BarChart3,
  Loader2,
  MapPin,
  Play,
  RefreshCw,
  Search,
  ShieldCheck,
} from 'lucide-react';
import { LoginGate } from '@/components/auth/LoginGate';
import { ControlRoomShell } from '@/components/control-room/ControlRoomShell';
import { IncidentDetailPanel } from '@/components/control-room/IncidentDetailPanel';
import { SimulateNightPanel } from '@/components/control-room/SimulateNightPanel';
import { TrustPanel } from '@/components/control-room/TrustPanel';
import { VerifiedMap } from '@/components/control-room/VerifiedMap';
import { Button } from '@/components/ui/button';
import { authFetch, setEphemeralSessionId } from '@/lib/client-auth';
import { useI18n } from '@/lib/i18n';
import { cn } from '@/lib/shadcn/utils';
import type { CallStats, IncidentRecord, PriorityCategory, PublicSession } from '@/types/incident';

type ControlRoomTab = 'queue' | 'map' | 'simulate' | 'trust';

interface AdminControlRoomProps {
  initialSession?: PublicSession | null;
  onExternalLogout?: () => void;
}

export function AdminControlRoom({
  initialSession = null,
  onExternalLogout,
}: AdminControlRoomProps = {}) {
  const { t } = useI18n();
  const [session, setSession] = useState<PublicSession | null>(initialSession);
  const [checkingAuth, setCheckingAuth] = useState(!initialSession);

  const [incidents, setIncidents] = useState<IncidentRecord[]>([]);
  const [stats, setStats] = useState<CallStats | null>(null);
  const [selectedIncident, setSelectedIncident] = useState<IncidentRecord | null>(null);

  const [tab, setTab] = useState<ControlRoomTab>('queue');
  const [priorityFilter, setPriorityFilter] = useState<'ALL' | PriorityCategory>('ALL');
  const [includeSimulated, setIncludeSimulated] = useState(true);
  const [searchQuery, setSearchQuery] = useState('');
  const [loadingData, setLoadingData] = useState(false);

  const checkSession = useCallback(async () => {
    setCheckingAuth(true);
    try {
      const res = await fetch('/api/auth/session', { cache: 'no-store' });
      if (res.ok) {
        const data = await res.json();
        setSession(data.session?.role === 'admin' ? data.session : null);
      } else {
        setSession(null);
      }
    } catch {
      setSession(null);
    } finally {
      setCheckingAuth(false);
    }
  }, []);

  const fetchControlRoomData = useCallback(async () => {
    setLoadingData(true);
    try {
      const [incRes, statsRes] = await Promise.all([
        authFetch(
          `/api/control-room/incidents?include_simulated=${includeSimulated ? 'true' : 'false'}&limit=200`,
          { cache: 'no-store' }
        ),
        authFetch('/api/control-room/stats', { cache: 'no-store' }),
      ]);
      if (incRes.ok) {
        const body = await incRes.json();
        setIncidents(body.incidents || []);
      }
      if (statsRes.ok) {
        setStats(await statsRes.json());
      }
    } finally {
      setLoadingData(false);
    }
  }, [includeSimulated]);

  useEffect(() => {
    if (!initialSession) {
      checkSession();
    }
  }, [initialSession, checkSession]);

  useEffect(() => {
    if (!session) return;
    fetchControlRoomData();
    const timer = setInterval(fetchControlRoomData, 5000);
    return () => clearInterval(timer);
  }, [session, fetchControlRoomData]);

  const handleLogout = async () => {
    if (onExternalLogout) {
      onExternalLogout();
      return;
    }
    await authFetch('/api/auth/logout', { method: 'POST' });
    setEphemeralSessionId(null);
    setSession(null);
    setIncidents([]);
    setSelectedIncident(null);
  };

  const overview = useMemo(() => {
    const total = incidents.length;
    const critical = incidents.filter((i) => i.priority_category === 'CRITICAL').length;
    const high = incidents.filter((i) => i.priority_category === 'HIGH').length;
    const pending = incidents.filter(
      (i) =>
        i.verification_status === 'PENDING' || i.verification_status === 'NEEDS_HUMAN_VERIFICATION'
    ).length;
    const confirmed = incidents.filter((i) => i.verification_status === 'CONFIRMED').length;
    const rejected = incidents.filter((i) => i.verification_status === 'REJECTED').length;
    return { total, critical, high, pending, confirmed, rejected };
  }, [incidents]);

  const filteredQueue = useMemo(() => {
    const q = searchQuery.trim().toLowerCase();
    return incidents.filter((inc) => {
      if (priorityFilter !== 'ALL' && inc.priority_category !== priorityFilter) return false;
      if (!q) return true;
      return (
        inc.ticket_reference.toLowerCase().includes(q) ||
        (inc.location_text || '').toLowerCase().includes(q) ||
        (inc.incident_type || '').toLowerCase().includes(q) ||
        inc.original_message.toLowerCase().includes(q)
      );
    });
  }, [incidents, priorityFilter, searchQuery]);

  if (checkingAuth) {
    return (
      <ControlRoomShell>
        <div className="flex min-h-[40dvh] items-center justify-center">
          <Loader2 className="text-muted-foreground size-6 animate-spin" />
        </div>
      </ControlRoomShell>
    );
  }

  if (!session) {
    return (
      <ControlRoomShell>
        <LoginGate role="admin" onAuthenticated={(s) => setSession(s)} />
      </ControlRoomShell>
    );
  }

  return (
    <ControlRoomShell session={session} onLogout={handleLogout}>
      {/* A. Overview Metrics */}
      <section
        aria-label="Control Room Overview"
        className="mb-6 grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-6"
      >
        {[
          { label: t.overviewTotal, value: overview.total, accent: 'text-foreground' },
          { label: t.overviewCritical, value: overview.critical, accent: 'text-red-400' },
          { label: t.overviewHigh, value: overview.high, accent: 'text-orange-400' },
          { label: t.overviewPending, value: overview.pending, accent: 'text-amber-400' },
          { label: t.overviewConfirmed, value: overview.confirmed, accent: 'text-emerald-400' },
          { label: t.overviewRejected, value: overview.rejected, accent: 'text-muted-foreground' },
        ].map((kpi) => (
          <div key={kpi.label} className="bg-card border-border rounded-xl border p-4 shadow-sm">
            <span className="text-muted-foreground block text-[11px] font-medium tracking-wide uppercase">
              {kpi.label}
            </span>
            <span className={cn('mt-1 block text-2xl font-bold tabular-nums', kpi.accent)}>
              {kpi.value}
            </span>
          </div>
        ))}
      </section>

      {/* Navigation Tabs + Call Stats Pill */}
      <div className="mb-5 flex flex-wrap items-center justify-between gap-3">
        <div role="tablist" aria-label="Control Room Views" className="flex flex-wrap gap-2">
          {[
            { id: 'queue', label: t.priorityQueue, icon: Activity },
            { id: 'map', label: t.verifiedMap, icon: MapPin },
            { id: 'simulate', label: t.simulateNight, icon: Play },
            { id: 'trust', label: t.trustPanel, icon: ShieldCheck },
          ].map((item) => {
            const Icon = item.icon;
            const active = tab === item.id;
            return (
              <button
                key={item.id}
                role="tab"
                type="button"
                aria-selected={active}
                onClick={() => setTab(item.id as ControlRoomTab)}
                className={cn(
                  'inline-flex min-h-10 items-center gap-2 rounded-lg border px-3.5 text-sm font-medium transition-colors active:scale-[0.96]',
                  active
                    ? 'border-primary bg-primary text-primary-foreground'
                    : 'border-border bg-card text-muted-foreground hover:text-foreground'
                )}
              >
                <Icon className="size-4 shrink-0" strokeWidth={1.75} />
                {item.label}
              </button>
            );
          })}
        </div>

        <div className="flex items-center gap-2">
          {stats && (
            <span className="border-border bg-card text-muted-foreground inline-flex min-h-10 items-center gap-1.5 rounded-lg border px-3 font-mono text-xs tabular-nums">
              <BarChart3 className="size-3.5 shrink-0" />
              Calls: {stats.total} (OK {stats.successful})
            </span>
          )}
          <Button
            type="button"
            variant="outline"
            size="sm"
            onClick={fetchControlRoomData}
            aria-label="Refresh incidents"
            className="min-h-10 gap-1.5"
          >
            <RefreshCw className={cn('size-4', loadingData && 'animate-spin')} />
          </Button>
        </div>
      </div>

      {/* B / C / D. Priority Queue + Verification & Detail Workspace */}
      {tab === 'queue' && (
        <div className="grid gap-6 xl:grid-cols-12">
          <div className="space-y-3 xl:col-span-5">
            {/* Filters */}
            <div className="bg-card border-border space-y-2.5 rounded-xl border p-3">
              <div className="relative">
                <Search className="text-muted-foreground pointer-events-none absolute top-1/2 left-3 size-4 -translate-y-1/2" />
                <input
                  value={searchQuery}
                  onChange={(e) => setSearchQuery(e.target.value)}
                  placeholder={t.searchPlaceholder}
                  aria-label={t.searchPlaceholder}
                  className="border-input bg-background min-h-10 w-full rounded-lg border pr-3 pl-9 text-sm outline-none"
                />
              </div>
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex flex-wrap gap-1">
                  {(['ALL', 'CRITICAL', 'HIGH', 'MEDIUM', 'LOW'] as const).map((cat) => (
                    <button
                      key={cat}
                      type="button"
                      onClick={() => setPriorityFilter(cat)}
                      className={cn(
                        'min-h-8 rounded-md px-2.5 font-mono text-[11px] font-semibold transition-colors',
                        priorityFilter === cat
                          ? 'bg-primary text-primary-foreground'
                          : 'bg-secondary text-secondary-foreground hover:opacity-90'
                      )}
                    >
                      {cat === 'ALL' ? t.allPriorities : cat}
                    </button>
                  ))}
                </div>
                <label className="text-muted-foreground flex cursor-pointer items-center gap-1.5 text-xs">
                  <input
                    type="checkbox"
                    checked={includeSimulated}
                    onChange={(e) => setIncludeSimulated(e.target.checked)}
                  />
                  {t.includeSimulated}
                </label>
              </div>
            </div>

            {/* Incident Cards */}
            <div className="max-h-[70dvh] space-y-2.5 overflow-y-auto pr-1">
              {filteredQueue.map((inc) => {
                const selected = selectedIncident?.id === inc.id;
                return (
                  <button
                    key={inc.id}
                    type="button"
                    onClick={() => setSelectedIncident(inc)}
                    className={cn(
                      'bg-card w-full rounded-xl border p-4 text-left transition-colors active:scale-[0.99]',
                      selected
                        ? 'border-red-500/70 ring-1 ring-red-500/40'
                        : 'border-border hover:border-white/25'
                    )}
                  >
                    <div className="mb-1.5 flex flex-wrap items-center justify-between gap-2">
                      <div className="flex items-center gap-2">
                        <span className="font-mono text-xs font-bold">{inc.ticket_reference}</span>
                        <span className="text-muted-foreground text-xs">
                          {inc.incident_type || 'unclassified'}
                        </span>
                        {inc.is_simulated && (
                          <span className="rounded bg-violet-500/20 px-1.5 py-0.5 font-mono text-[10px] text-violet-300">
                            {t.simulatedTag}
                          </span>
                        )}
                      </div>
                      <span
                        className={cn(
                          'rounded px-2 py-0.5 font-mono text-[11px] font-bold',
                          inc.priority_category === 'CRITICAL' && 'bg-red-500/20 text-red-300',
                          inc.priority_category === 'HIGH' && 'bg-orange-500/20 text-orange-300',
                          inc.priority_category === 'MEDIUM' && 'bg-amber-500/20 text-amber-300',
                          inc.priority_category === 'LOW' && 'bg-emerald-500/20 text-emerald-300'
                        )}
                      >
                        {inc.priority_category}
                      </span>
                    </div>

                    <p className="mb-2 line-clamp-2 text-sm text-pretty">{inc.original_message}</p>

                    <div className="text-muted-foreground mb-1.5 flex flex-wrap gap-x-3 gap-y-1 font-mono text-[11px] tabular-nums">
                      <span>
                        Loc: {inc.location_text || 'Unknown'} ({inc.location_status})
                      </span>
                      <span>
                        {t.affected}: {inc.people_affected ?? '—'}
                      </span>
                      <span>
                        {t.injuries}: {inc.injuries ?? '—'}
                      </span>
                      <span>
                        {t.reportsCount}: {inc.report_count}
                      </span>
                      <span>
                        {t.confidence}:{' '}
                        {inc.confidence !== null ? `${Math.round(inc.confidence * 100)}%` : '—'}
                      </span>
                    </div>

                    {inc.resources_required.length > 0 && (
                      <p className="mb-1 font-mono text-[11px] text-sky-300">
                        Resources: {inc.resources_required.join(', ')}
                      </p>
                    )}

                    <p className="text-muted-foreground line-clamp-2 text-xs">
                      {inc.priority_reason || 'Pending prioritization'}
                    </p>

                    <div className="mt-2 flex flex-wrap items-center justify-between gap-2">
                      <span className="bg-secondary rounded px-2 py-0.5 font-mono text-[10px]">
                        {inc.verification_status}
                      </span>
                      {inc.flags.length > 0 && (
                        <span className="font-mono text-[10px] text-amber-300">
                          {inc.flags.length} flag(s)
                        </span>
                      )}
                    </div>
                  </button>
                );
              })}
              {filteredQueue.length === 0 && (
                <div className="bg-card border-border rounded-xl border p-6 text-center text-sm">
                  No incidents match the current filter.
                </div>
              )}
            </div>
          </div>

          <div className="xl:col-span-7">
            <IncidentDetailPanel
              incident={selectedIncident}
              onUpdated={(updated) => {
                setSelectedIncident(updated);
                setIncidents((prev) => prev.map((i) => (i.id === updated.id ? updated : i)));
              }}
            />
          </div>
        </div>
      )}

      {/* E. Verified-Only Map */}
      {tab === 'map' && (
        <div className="grid gap-6 xl:grid-cols-12">
          <div className="xl:col-span-7">
            <VerifiedMap
              incidents={incidents}
              onSelectIncident={(inc) => setSelectedIncident(inc)}
            />
          </div>
          <div className="xl:col-span-5">
            <IncidentDetailPanel
              incident={selectedIncident}
              onUpdated={(updated) => {
                setSelectedIncident(updated);
                setIncidents((prev) => prev.map((i) => (i.id === updated.id ? updated : i)));
              }}
            />
          </div>
        </div>
      )}

      {/* G. Simulate Night */}
      {tab === 'simulate' && (
        <SimulateNightPanel
          onIncidentProcessed={fetchControlRoomData}
          onInspectIncident={(inc) => {
            setSelectedIncident(inc);
            setTab('queue');
          }}
        />
      )}

      {/* F. Trust & Evaluation Panel */}
      {tab === 'trust' && <TrustPanel />}
    </ControlRoomShell>
  );
}
