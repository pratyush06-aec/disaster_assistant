'use client';

import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import {
  AlertTriangle,
  CheckCircle2,
  GitMerge,
  Pause,
  Play,
  RotateCcw,
  SkipForward,
  Truck,
} from 'lucide-react';
import { toast } from 'sonner';
import { Button } from '@/components/ui/button';
import { authFetch } from '@/lib/client-auth';
import { useI18n } from '@/lib/i18n';
import { cn } from '@/lib/shadcn/utils';
import type {
  IncidentRecord,
  SimulationScenarioItem,
  SimulationStepResponse,
} from '@/types/incident';

interface SimulateNightPanelProps {
  onIncidentProcessed: () => Promise<void> | void;
  onInspectIncident: (incident: IncidentRecord) => void;
}

const SPEED_OPTIONS = [
  { label: '1x', delayMs: 2400 },
  { label: '2x', delayMs: 1100 },
  { label: '5x', delayMs: 400 },
] as const;

const PRIORITY_STYLE: Record<string, string> = {
  CRITICAL: 'border-red-500/40 bg-red-500/15 text-red-400',
  HIGH: 'border-orange-500/40 bg-orange-500/15 text-orange-400',
  MEDIUM: 'border-amber-500/40 bg-amber-500/15 text-amber-300',
  LOW: 'border-slate-500/40 bg-slate-500/15 text-slate-300',
};

export function SimulateNightPanel({
  onIncidentProcessed,
  onInspectIncident,
}: SimulateNightPanelProps) {
  const { t } = useI18n();
  const [items, setItems] = useState<SimulationScenarioItem[]>([]);
  const [cursor, setCursor] = useState(0);
  const [status, setStatus] = useState<'idle' | 'running' | 'paused' | 'completed'>('idle');
  const [speedIdx, setSpeedIdx] = useState(1);
  const [inFlight, setInFlight] = useState(false);
  const [runTag, setRunTag] = useState(() => `night-${Date.now()}`);
  const [steps, setSteps] = useState<SimulationStepResponse[]>([]);
  const timerRef = useRef<ReturnType<typeof setTimeout> | null>(null);

  useEffect(() => {
    let active = true;
    authFetch('/api/control-room/simulation/dataset')
      .then((res) => (res.ok ? res.json() : null))
      .then((data) => {
        if (!active || !data) return;
        setItems(Array.isArray(data.items) ? data.items : []);
      })
      .catch(() => {
        toast.error('Failed to load Simulate Night dataset');
      });
    return () => {
      active = false;
    };
  }, []);

  const executeOneStep = useCallback(
    async (index: number) => {
      const target = items[index];
      if (!target) {
        setStatus('completed');
        return;
      }
      setInFlight(true);
      try {
        const res = await authFetch('/api/control-room/simulation/step', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ sim_id: target.sim_id, run_tag: runTag }),
        });
        const data = (await res.json()) as SimulationStepResponse & { detail?: string };
        if (!res.ok) {
          toast.error(data.detail ?? `Simulation step ${target.sim_id} failed`);
          setStatus('paused');
          return;
        }
        setSteps((prev) => [data, ...prev]);
        setCursor(index + 1);
        await onIncidentProcessed();
        if (index + 1 >= items.length) {
          setStatus('completed');
          toast.success('Simulate Night replay completed');
        }
      } catch {
        toast.error('Network error during simulation replay');
        setStatus('paused');
      } finally {
        setInFlight(false);
      }
    },
    [items, onIncidentProcessed, runTag]
  );

  useEffect(() => {
    if (status !== 'running' || inFlight) return;
    if (cursor >= items.length) {
      setStatus('completed');
      return;
    }
    const delay = SPEED_OPTIONS[speedIdx]?.delayMs ?? 1100;
    timerRef.current = setTimeout(() => {
      void executeOneStep(cursor);
    }, delay);

    return () => {
      if (timerRef.current) {
        clearTimeout(timerRef.current);
        timerRef.current = null;
      }
    };
  }, [status, inFlight, cursor, items.length, speedIdx, executeOneStep]);

  const handleReset = async () => {
    if (timerRef.current) {
      clearTimeout(timerRef.current);
      timerRef.current = null;
    }
    setStatus('idle');
    setInFlight(true);
    try {
      const res = await authFetch('/api/control-room/simulation/reset', {
        method: 'POST',
      });
      if (!res.ok) {
        toast.error('Failed to reset simulated records');
        return;
      }
      setSteps([]);
      setCursor(0);
      setRunTag(`night-${Date.now()}`);
      await onIncidentProcessed();
      toast.success('Cleared simulated incidents cleanly');
    } catch {
      toast.error('Network error clearing simulation');
    } finally {
      setInFlight(false);
    }
  };

  const summary = useMemo(() => {
    const priorityCounts: Record<string, number> = {
      CRITICAL: 0,
      HIGH: 0,
      MEDIUM: 0,
      LOW: 0,
    };
    let duplicatesLinked = 0;
    let sameUserBlocked = 0;
    let flaggedCount = 0;
    let resourcesSuggested = 0;

    for (const s of steps) {
      const inc = s.result.incident;
      priorityCounts[inc.priority_category] = (priorityCounts[inc.priority_category] ?? 0) + 1;
      if (s.result.dedupe_outcome === 'AUTO_LINKED_EXISTING') duplicatesLinked += 1;
      if (s.result.dedupe_outcome === 'SAME_USER_DUPLICATE_BLOCKED') sameUserBlocked += 1;
      if (inc.flags.length > 0) flaggedCount += 1;
      resourcesSuggested += s.suggested_resources.length;
    }

    return {
      priorityCounts,
      duplicatesLinked,
      sameUserBlocked,
      flaggedCount,
      resourcesSuggested,
    };
  }, [steps]);

  const progressPct = items.length > 0 ? Math.round((cursor / items.length) * 100) : 0;

  return (
    <div className="space-y-5">
      {/* Control Strip */}
      <section className="bg-card border-border rounded-2xl border p-5 shadow-md">
        <div className="flex flex-wrap items-start justify-between gap-4">
          <div className="max-w-2xl space-y-1">
            <div className="flex flex-wrap items-center gap-2">
              <h2 className="text-base font-semibold text-balance">{t.simulateNight}</h2>
              <span className="rounded border border-amber-500/40 bg-amber-500/15 px-2 py-0.5 font-mono text-[10px] font-semibold text-amber-300">
                {t.simulatedTag}
              </span>
            </div>
            <p className="text-muted-foreground text-sm text-pretty">{t.simulationHint}</p>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            {(status === 'idle' || status === 'paused') && cursor < items.length && (
              <Button
                type="button"
                size="sm"
                onClick={() => setStatus('running')}
                disabled={items.length === 0 || inFlight}
                className="min-h-10 gap-1.5"
              >
                <Play className="size-4 shrink-0" />
                {cursor === 0 ? t.startSimulation : t.resumeSimulation}
              </Button>
            )}

            {status === 'running' && (
              <Button
                type="button"
                size="sm"
                variant="secondary"
                onClick={() => setStatus('paused')}
                className="min-h-10 gap-1.5"
              >
                <Pause className="size-4 shrink-0" />
                {t.pauseSimulation}
              </Button>
            )}

            {cursor < items.length && (
              <Button
                type="button"
                size="sm"
                variant="outline"
                disabled={inFlight || status === 'running'}
                onClick={() => void executeOneStep(cursor)}
                className="min-h-10 gap-1.5"
              >
                <SkipForward className="size-4 shrink-0" />
                {t.stepNext}
              </Button>
            )}

            <Button
              type="button"
              size="sm"
              variant="outline"
              disabled={inFlight}
              onClick={handleReset}
              className="min-h-10 gap-1.5"
            >
              <RotateCcw className="size-4 shrink-0" />
              {t.resetSimulation}
            </Button>
          </div>
        </div>

        {/* Speed + Progress */}
        <div className="mt-4 flex flex-wrap items-center justify-between gap-4 border-t border-white/5 pt-4">
          <div className="flex items-center gap-2">
            <span className="text-muted-foreground text-xs font-medium">{t.replaySpeed}:</span>
            <div className="flex gap-1">
              {SPEED_OPTIONS.map((opt, idx) => (
                <button
                  key={opt.label}
                  type="button"
                  onClick={() => setSpeedIdx(idx)}
                  className={cn(
                    'min-h-8 rounded-md px-2.5 font-mono text-xs font-semibold transition-colors',
                    speedIdx === idx
                      ? 'bg-primary text-primary-foreground'
                      : 'bg-secondary text-secondary-foreground hover:opacity-90'
                  )}
                >
                  {opt.label}
                </button>
              ))}
            </div>
          </div>

          <div className="flex min-w-56 flex-1 items-center gap-3 sm:max-w-xs">
            <div
              role="progressbar"
              aria-valuenow={cursor}
              aria-valuemin={0}
              aria-valuemax={items.length}
              className="bg-secondary h-2 flex-1 overflow-hidden rounded-full"
            >
              <div
                className="bg-primary h-full rounded-full transition-[width] duration-200 ease-out"
                style={{ width: `${progressPct}%` }}
              />
            </div>
            <span className="text-muted-foreground font-mono text-xs tabular-nums">
              {cursor}/{items.length} ({progressPct}%)
            </span>
          </div>
        </div>
      </section>

      {/* Final / Live Simulation Summary */}
      {steps.length > 0 && (
        <section className="bg-card border-border rounded-2xl border p-5 shadow-sm">
          <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
            <h3 className="flex items-center gap-2 text-sm font-semibold">
              <CheckCircle2 className="size-4 text-emerald-400" />
              {t.simulationSummary}
            </h3>
          </div>
          <div className="grid gap-3 sm:grid-cols-3 lg:grid-cols-6">
            {[
              { label: 'Replayed', value: steps.length, cls: 'text-foreground' },
              {
                label: 'CRITICAL / HIGH',
                value: `${summary.priorityCounts.CRITICAL} / ${summary.priorityCounts.HIGH}`,
                cls: 'text-red-400',
              },
              { label: 'Duplicates Linked', value: summary.duplicatesLinked, cls: 'text-sky-400' },
              {
                label: 'Same-User Blocked',
                value: summary.sameUserBlocked,
                cls: 'text-amber-300',
              },
              {
                label: 'Flags Raised',
                value: summary.flaggedCount,
                cls: 'text-orange-400',
              },
              {
                label: 'Suggested Resources',
                value: summary.resourcesSuggested,
                cls: 'text-emerald-400',
              },
            ].map((stat) => (
              <div key={stat.label} className="bg-background border-border rounded-xl border p-3">
                <span className="text-muted-foreground block text-[11px] uppercase">
                  {stat.label}
                </span>
                <span className={cn('mt-1 block text-lg font-bold tabular-nums', stat.cls)}>
                  {stat.value}
                </span>
              </div>
            ))}
          </div>
        </section>
      )}

      {/* Incoming Replayed Stream */}
      <div className="space-y-3">
        {steps.length === 0 ? (
          <div className="bg-card border-border text-muted-foreground rounded-2xl border p-8 text-center text-sm">
            Press <strong className="text-foreground">{t.startSimulation}</strong> or{' '}
            <strong className="text-foreground">{t.stepNext}</strong> to replay incoming night
            emergency reports in chronological order.
          </div>
        ) : (
          steps.map((step) => {
            const inc = step.result.incident;
            return (
              <article
                key={step.scenario.sim_id}
                className="bg-card border-border rounded-xl border p-4 shadow-sm"
              >
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="rounded border border-amber-500/40 bg-amber-500/15 px-1.5 py-0.5 font-mono text-[10px] font-semibold text-amber-300">
                      {t.simulatedTag}
                    </span>
                    <span className="font-mono text-xs font-semibold">{inc.ticket_reference}</span>
                    <span
                      className={cn(
                        'rounded border px-2 py-0.5 font-mono text-[10px] font-semibold',
                        PRIORITY_STYLE[inc.priority_category] ?? PRIORITY_STYLE.MEDIUM
                      )}
                    >
                      {inc.priority_category} ({inc.priority_score})
                    </span>
                    <span className="bg-secondary text-secondary-foreground rounded px-2 py-0.5 font-mono text-[10px]">
                      {inc.verification_status}
                    </span>
                    {step.result.dedupe_outcome !== 'NEW_INCIDENT' && (
                      <span className="inline-flex items-center gap-1 rounded border border-sky-500/40 bg-sky-500/15 px-2 py-0.5 font-mono text-[10px] font-semibold text-sky-300">
                        <GitMerge className="size-3 shrink-0" />
                        {step.result.dedupe_outcome}
                      </span>
                    )}
                  </div>

                  <div className="flex items-center gap-2">
                    <span className="text-muted-foreground font-mono text-[11px] tabular-nums">
                      {step.scenario.simulated_timestamp}
                    </span>
                    <Button
                      type="button"
                      size="sm"
                      variant="outline"
                      onClick={() => onInspectIncident(inc)}
                      className="min-h-8 text-xs"
                    >
                      Inspect
                    </Button>
                  </div>
                </div>

                <p className="text-foreground mt-2 text-sm text-pretty">
                  {step.scenario.original_message}
                </p>

                <div className="text-muted-foreground mt-2 flex flex-wrap items-center gap-x-4 gap-y-1 text-xs">
                  <span>
                    Scenario:{' '}
                    <strong className="text-foreground">{step.scenario.scenario_tag}</strong>
                  </span>
                  <span>
                    Location:{' '}
                    <strong className="text-foreground">{inc.location_text ?? 'Unknown'}</strong>
                  </span>
                  <span>
                    Affected:{' '}
                    <strong className="text-foreground tabular-nums">
                      {inc.people_affected ?? 'Unknown'}
                    </strong>
                  </span>
                </div>

                {inc.flags.length > 0 && (
                  <div className="mt-2 flex flex-wrap items-center gap-1.5">
                    <AlertTriangle className="size-3.5 shrink-0 text-amber-400" />
                    {inc.flags.map((f) => (
                      <span
                        key={f}
                        className="rounded border border-amber-500/30 bg-amber-500/10 px-1.5 py-0.5 font-mono text-[10px] text-amber-300"
                      >
                        {f}
                      </span>
                    ))}
                  </div>
                )}

                {step.suggested_resources.length > 0 && (
                  <div className="mt-2 flex flex-wrap items-center gap-1.5">
                    <Truck className="size-3.5 shrink-0 text-emerald-400" />
                    <span className="text-muted-foreground text-[11px]">
                      Suggested (not dispatched):
                    </span>
                    {step.suggested_resources.slice(0, 3).map((rec) => (
                      <span
                        key={`${rec.resource_code}-${rec.id}`}
                        className="rounded border border-emerald-500/30 bg-emerald-500/10 px-1.5 py-0.5 text-[11px] text-emerald-300"
                      >
                        {rec.resource_name}
                      </span>
                    ))}
                  </div>
                )}
              </article>
            );
          })
        )}
      </div>
    </div>
  );
}
