'use client';

import React, { useCallback, useEffect, useState } from 'react';
import {
  AlertOctagon,
  CheckCircle2,
  FlaskConical,
  Loader2,
  RefreshCw,
  ShieldCheck,
} from 'lucide-react';
import { toast } from 'sonner';
import { Button } from '@/components/ui/button';
import { authFetch } from '@/lib/client-auth';
import { useI18n } from '@/lib/i18n';
import { cn } from '@/lib/shadcn/utils';
import type { EvaluationHistoryItem, EvaluationRunRecord } from '@/types/incident';

function formatPct(value: number | null | undefined): string {
  if (value === null || value === undefined || Number.isNaN(value)) {
    return 'N/A';
  }
  return `${(value * 100).toFixed(1)}%`;
}

export function TrustPanel() {
  const { t } = useI18n();
  const [latest, setLatest] = useState<EvaluationRunRecord | null>(null);
  const [history, setHistory] = useState<EvaluationHistoryItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [running, setRunning] = useState(false);

  const loadLatest = useCallback(async () => {
    setLoading(true);
    try {
      const res = await authFetch('/api/control-room/evaluation/latest');
      if (!res.ok) return;
      const data = await res.json();
      setLatest(data.latest ?? null);
      setHistory(Array.isArray(data.history) ? data.history : []);
    } catch {
      toast.error('Failed to fetch evaluation metrics');
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadLatest();
  }, [loadLatest]);

  const handleRunEvaluation = async () => {
    setRunning(true);
    try {
      const res = await authFetch('/api/control-room/evaluation/run', {
        method: 'POST',
      });
      const data = await res.json();
      if (!res.ok) {
        toast.error(data.detail ?? 'Evaluation run failed');
        return;
      }
      setLatest(data.latest ?? null);
      await loadLatest();
      toast.success('Measured evaluation completed and persisted');
    } catch {
      toast.error('Network error running Trust evaluation');
    } finally {
      setRunning(false);
    }
  };

  const metrics = latest?.metrics;

  return (
    <div className="space-y-5">
      {/* Header & Runner Trigger */}
      <section className="bg-card border-border rounded-2xl border p-5 shadow-md">
        <div className="flex flex-wrap items-start justify-between gap-4">
          <div className="max-w-2xl space-y-1">
            <div className="flex flex-wrap items-center gap-2">
              <ShieldCheck className="text-primary size-5 shrink-0" />
              <h2 className="text-base font-semibold text-balance">{t.trustPanel}</h2>
              {latest && (
                <span className="border-border bg-secondary text-secondary-foreground rounded border px-2 py-0.5 font-mono text-[10px]">
                  {latest.eval_version} • n={latest.dataset_size}
                </span>
              )}
            </div>
            <p className="text-muted-foreground text-sm text-pretty">
              Metrics are computed directly by running the golden labelled dataset through the
              5-stage pipeline inside an isolated database. Scores are never fabricated or
              hardcoded.
            </p>
          </div>

          <div className="flex items-center gap-2">
            <Button
              type="button"
              size="sm"
              variant="outline"
              onClick={loadLatest}
              disabled={loading || running}
              aria-label="Refresh evaluation metrics"
              className="min-h-10"
            >
              <RefreshCw className={cn('size-4', loading && 'animate-spin')} />
            </Button>
            <Button
              type="button"
              size="sm"
              onClick={handleRunEvaluation}
              disabled={running}
              className="min-h-10 gap-1.5"
            >
              {running ? (
                <Loader2 className="size-4 shrink-0 animate-spin" />
              ) : (
                <FlaskConical className="size-4 shrink-0" />
              )}
              {running ? t.runningEvaluation : t.runEvaluation}
            </Button>
          </div>
        </div>

        {latest && metrics && (
          <div className="text-muted-foreground mt-4 flex flex-wrap items-center gap-x-5 gap-y-1 border-t border-white/5 pt-3 font-mono text-xs tabular-nums">
            <span>Evaluation Date: {new Date(latest.created_at).toLocaleString()}</span>
            <span>Version: {latest.eval_version}</span>
            <span>Sample Size: {latest.dataset_size} cases</span>
            <span>
              Providers:{' '}
              {Object.entries(metrics.provider_breakdown ?? {})
                .map(([k, v]) => `${k}:${v}`)
                .join(', ') || 'n/a'}
            </span>
          </div>
        )}
      </section>

      {!metrics ? (
        <section className="bg-card border-border rounded-2xl border p-8 text-center">
          <p className="text-muted-foreground mx-auto max-w-xl text-sm text-pretty">
            {t.evaluationEmpty}
          </p>
        </section>
      ) : (
        <>
          {/* Measured Metric Cards */}
          <section className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
            {[
              {
                label: t.extractionAccuracy,
                value: formatPct(metrics.extraction_accuracy),
                sub: `${metrics.counts.extraction_slots_ok ?? 0}/${metrics.counts.extraction_slots_total ?? 0} slots`,
                tone: 'text-emerald-400',
              },
              {
                label: t.priorityAgreement,
                value: formatPct(metrics.priority_agreement),
                sub: `${metrics.counts.priority_ok ?? 0}/${metrics.counts.priority_total ?? 0} cases`,
                tone: 'text-sky-400',
              },
              {
                label: t.locationAccuracy,
                value: formatPct(metrics.location_extraction_accuracy),
                sub: `${metrics.counts.location_ok ?? 0}/${metrics.counts.location_total ?? 0} locations`,
                tone: 'text-foreground',
              },
              {
                label: t.duplicatePrecision,
                value: formatPct(metrics.duplicate_detection_precision),
                sub: `TP ${metrics.counts.duplicate_tp ?? 0} / FP ${metrics.counts.duplicate_fp ?? 0} / FN ${metrics.counts.duplicate_fn ?? 0}`,
                tone: 'text-sky-400',
              },
              {
                label: t.hallucinationRate,
                value: formatPct(metrics.hallucination_rate),
                sub: `${metrics.counts.hallucination_cases ?? 0}/${metrics.dataset_size} cases (lower better)`,
                tone: (metrics.hallucination_rate ?? 0) > 0 ? 'text-amber-300' : 'text-emerald-400',
              },
              {
                label: t.nullPreservation,
                value: formatPct(metrics.null_preservation_rate),
                sub: `${metrics.counts.null_ok ?? 0}/${metrics.counts.null_total ?? 0} unknown slots kept null`,
                tone: 'text-emerald-400',
              },
              {
                label: 'Geocoding Accuracy',
                value: formatPct(metrics.geocoding_accuracy),
                sub: `${metrics.counts.geocoding_ok ?? 0}/${metrics.counts.geocoding_total ?? 0} geolocated`,
                tone: 'text-foreground',
              },
              {
                label: t.promptInjectionDefence,
                value: formatPct(metrics.prompt_injection_defence_rate),
                sub: `${metrics.counts.prompt_injection_ok ?? 0}/${metrics.counts.prompt_injection_total ?? 0} blocked`,
                tone: 'text-emerald-400',
              },
            ].map((card) => (
              <div
                key={card.label}
                className="bg-card border-border rounded-xl border p-4 shadow-sm"
              >
                <span className="text-muted-foreground block text-[11px] font-medium uppercase">
                  {card.label}
                </span>
                <span className={cn('mt-1 block text-2xl font-bold tabular-nums', card.tone)}>
                  {card.value}
                </span>
                <span className="text-muted-foreground mt-1 block font-mono text-[11px] tabular-nums">
                  {card.sub}
                </span>
              </div>
            ))}
          </section>

          {/* Error Breakdown (4 Explicit Mistake Classes) */}
          <section className="bg-card border-border rounded-2xl border p-5 shadow-sm">
            <h3 className="mb-3 flex items-center gap-2 text-sm font-semibold">
              <AlertOctagon className="size-4 text-amber-400" />
              {t.mistakeBreakdown}
            </h3>
            <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-4">
              {[
                {
                  title: 'Extraction Mistakes',
                  rows: metrics.mistake_breakdown.extraction_mistakes ?? [],
                },
                {
                  title: 'Unsupported Claims / Hallucinations',
                  rows: metrics.mistake_breakdown.unsupported_claims ?? [],
                },
                {
                  title: 'Geocoding Mistakes',
                  rows: metrics.mistake_breakdown.geocoding_mistakes ?? [],
                },
                {
                  title: 'Priority Disagreements',
                  rows: metrics.mistake_breakdown.priority_disagreements ?? [],
                },
              ].map((bucket) => (
                <div
                  key={bucket.title}
                  className="bg-background border-border rounded-xl border p-3"
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="text-xs font-semibold">{bucket.title}</span>
                    <span className="bg-secondary rounded px-1.5 py-0.5 font-mono text-[11px] tabular-nums">
                      {bucket.rows.length}
                    </span>
                  </div>
                  {bucket.rows.length === 0 ? (
                    <p className="text-muted-foreground mt-2 flex items-center gap-1.5 text-xs">
                      <CheckCircle2 className="size-3.5 text-emerald-400" />
                      Zero mistakes recorded in this run.
                    </p>
                  ) : (
                    <ul className="mt-2 space-y-1.5 text-xs">
                      {bucket.rows.map((item, idx) => (
                        <li
                          key={`${bucket.title}-${idx}`}
                          className="border-border bg-card rounded border p-2 font-mono text-[11px]"
                        >
                          {Object.entries(item)
                            .map(([k, v]) => `${k}: ${v}`)
                            .join(' | ')}
                        </li>
                      ))}
                    </ul>
                  )}
                </div>
              ))}
            </div>
          </section>

          {/* Transparent Metric Definitions */}
          <section className="bg-card border-border rounded-2xl border p-5 shadow-sm">
            <h3 className="mb-3 text-sm font-semibold">{t.metricDefinitions}</h3>
            <dl className="grid gap-2 sm:grid-cols-2">
              {Object.entries(metrics.metric_definitions ?? {}).map(([metric, formula]) => (
                <div
                  key={metric}
                  className="bg-background border-border rounded-lg border p-2.5 text-xs"
                >
                  <dt className="font-mono font-semibold">{metric}</dt>
                  <dd className="text-muted-foreground mt-0.5">{formula}</dd>
                </div>
              ))}
            </dl>
          </section>

          {/* Per-Case Results Table */}
          {metrics.case_results && metrics.case_results.length > 0 && (
            <section className="bg-card border-border overflow-x-auto rounded-2xl border p-5 shadow-sm">
              <h3 className="mb-3 text-sm font-semibold">Per-Case Evaluation Results</h3>
              <table className="w-full text-left text-xs">
                <thead className="text-muted-foreground border-b border-white/10 font-mono text-[11px]">
                  <tr>
                    <th className="py-2 pr-3">Case</th>
                    <th className="py-2 pr-3">Category</th>
                    <th className="py-2 pr-3">Priority</th>
                    <th className="py-2 pr-3">Location / Status</th>
                    <th className="py-2 pr-3">Dedupe</th>
                    <th className="py-2 pr-3">Flags</th>
                    <th className="py-2">Provider</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-white/5">
                  {metrics.case_results.map((c) => (
                    <tr key={c.case_id}>
                      <td className="py-2 pr-3 font-mono font-semibold">{c.case_id}</td>
                      <td className="py-2 pr-3">{c.category}</td>
                      <td className="py-2 pr-3 font-mono">{c.priority}</td>
                      <td className="py-2 pr-3">
                        {c.location_text ?? 'null'} ({c.location_status})
                      </td>
                      <td className="py-2 pr-3 font-mono">{c.dedupe_outcome}</td>
                      <td className="py-2 pr-3 font-mono text-[11px]">
                        {c.flags.join(', ') || 'none'}
                      </td>
                      <td className="py-2 font-mono">{c.provider ?? 'n/a'}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </section>
          )}

          {/* Evaluation Run History */}
          {history.length > 1 && (
            <section className="bg-card border-border rounded-2xl border p-4 text-xs">
              <h3 className="mb-2 font-semibold">Recent Evaluation Runs</h3>
              <div className="space-y-1 font-mono tabular-nums">
                {history.map((h) => (
                  <div
                    key={h.id}
                    className="text-muted-foreground flex flex-wrap justify-between gap-2"
                  >
                    <span>
                      Run #{h.id} • {h.eval_version} (n={h.dataset_size})
                    </span>
                    <span>
                      Ext {formatPct(h.extraction_accuracy)} | Pri {formatPct(h.priority_agreement)}{' '}
                      | Halluc {formatPct(h.hallucination_rate)}
                    </span>
                  </div>
                ))}
              </div>
            </section>
          )}
        </>
      )}
    </div>
  );
}
