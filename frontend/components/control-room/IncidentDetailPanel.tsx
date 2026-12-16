'use client';

import React, { useEffect, useState } from 'react';
import { CheckCircle2, Edit3, Loader2, MapPinCheck, ShieldAlert, X, XCircle } from 'lucide-react';
import { AlertDialog, Dialog } from 'radix-ui';
import { toast } from 'sonner';
import { Button } from '@/components/ui/button';
import { authFetch } from '@/lib/client-auth';
import { useI18n } from '@/lib/i18n';
import type {
  AuditEntry,
  DuplicateLink,
  IncidentRecord,
  LocationStatus,
  PriorityCategory,
  PriorityHistoryItem,
  SuggestedResource,
} from '@/types/incident';

interface IncidentDetailPanelProps {
  incident: IncidentRecord | null;
  onUpdated: (updated: IncidentRecord) => void;
}

export function IncidentDetailPanel({ incident, onUpdated }: IncidentDetailPanelProps) {
  const { t } = useI18n();
  const [detail, setDetail] = useState<IncidentRecord | null>(incident);
  const [resources, setResources] = useState<SuggestedResource[]>([]);
  const [duplicates, setDuplicates] = useState<DuplicateLink[]>([]);
  const [priorityHistory, setPriorityHistory] = useState<PriorityHistoryItem[]>([]);
  const [auditLogs, setAuditLogs] = useState<AuditEntry[]>([]);
  const [busyAction, setBusyAction] = useState(false);

  // Edit dialog state
  const [editOpen, setEditOpen] = useState(false);
  const [editType, setEditType] = useState('');
  const [editLocation, setEditLocation] = useState('');
  const [editLat, setEditLat] = useState('');
  const [editLon, setEditLon] = useState('');
  const [editLocStatus, setEditLocStatus] = useState<LocationStatus>('UNKNOWN');
  const [editAffected, setEditAffected] = useState('');
  const [editInjuries, setEditInjuries] = useState('');
  const [editPriority, setEditPriority] = useState<PriorityCategory>('MEDIUM');
  const [editPriorityReason, setEditPriorityReason] = useState('');
  const [editNote, setEditNote] = useState('');

  // Reject AlertDialog state
  const [rejectOpen, setRejectOpen] = useState(false);
  const [rejectReason, setRejectReason] = useState('');

  useEffect(() => {
    setDetail(incident);
    if (!incident) return;

    let active = true;
    async function loadRelated(id: number) {
      try {
        const [incRes, resEp, dupEp, priEp, audEp] = await Promise.all([
          authFetch(`/api/control-room/incidents/${id}`, { cache: 'no-store' }),
          authFetch(`/api/control-room/incidents/${id}/resources`, { cache: 'no-store' }),
          authFetch(`/api/control-room/incidents/${id}/duplicates`, { cache: 'no-store' }),
          authFetch(`/api/control-room/incidents/${id}/priority-history`, { cache: 'no-store' }),
          authFetch(`/api/control-room/incidents/${id}/audit`, { cache: 'no-store' }),
        ]);
        if (!active) return;
        if (incRes.ok) setDetail(await incRes.json());
        if (resEp.ok) setResources((await resEp.json()).suggested_resources || []);
        if (dupEp.ok) setDuplicates((await dupEp.json()).duplicates || []);
        if (priEp.ok) setPriorityHistory((await priEp.json()).priority_history || []);
        if (audEp.ok) setAuditLogs((await audEp.json()).audit_logs || []);
      } catch {
        // leave current partial data
      }
    }
    loadRelated(incident.id);
    return () => {
      active = false;
    };
  }, [incident]);

  if (!detail) {
    return (
      <div className="bg-card border-border flex min-h-[360px] items-center justify-center rounded-2xl border p-6 text-center">
        <p className="text-muted-foreground max-w-sm text-sm text-pretty">
          {t.selectIncidentPrompt}
        </p>
      </div>
    );
  }

  const openEditModal = () => {
    setEditType(detail.incident_type || '');
    setEditLocation(detail.location_text || '');
    setEditLat(detail.latitude !== null ? String(detail.latitude) : '');
    setEditLon(detail.longitude !== null ? String(detail.longitude) : '');
    setEditLocStatus(detail.location_status);
    setEditAffected(detail.people_affected !== null ? String(detail.people_affected) : '');
    setEditInjuries(detail.injuries !== null ? String(detail.injuries) : '');
    setEditPriority(detail.priority_category);
    setEditPriorityReason(detail.priority_reason || '');
    setEditNote('');
    setEditOpen(true);
  };

  const handleConfirm = async (verifyLocation: boolean) => {
    setBusyAction(true);
    try {
      const res = await authFetch(`/api/control-room/incidents/${detail.id}/confirm`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          verify_location: verifyLocation,
          note: verifyLocation ? 'Confirmed & map location verified' : 'Confirmed by operator',
        }),
      });
      const body = await res.json();
      if (!res.ok) {
        toast.error(body.detail || 'Confirm failed');
        return;
      }
      setDetail(body);
      setAuditLogs(body.audit_logs || []);
      onUpdated(body);
      toast.success(`Incident ${body.ticket_reference} confirmed`);
    } finally {
      setBusyAction(false);
    }
  };

  const handleEditSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusyAction(true);
    try {
      const payload: Record<string, unknown> = {
        incident_type: editType.trim() || null,
        location_text: editLocation.trim() || null,
        location_status: editLocStatus,
        priority_category: editPriority,
        priority_reason: editPriorityReason.trim() || null,
        note: editNote.trim() || 'Edited by operator',
      };
      if (editLat.trim()) payload.latitude = Number(editLat);
      if (editLon.trim()) payload.longitude = Number(editLon);
      if (editAffected.trim()) payload.people_affected = Number(editAffected);
      if (editInjuries.trim()) payload.injuries = Number(editInjuries);

      const res = await authFetch(`/api/control-room/incidents/${detail.id}`, {
        method: 'PATCH',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload),
      });
      const body = await res.json();
      if (!res.ok) {
        toast.error(body.detail || 'Edit failed');
        return;
      }
      setDetail(body);
      setAuditLogs(body.audit_logs || []);
      onUpdated(body);
      setEditOpen(false);
      toast.success(`Updated ${body.ticket_reference}`);
    } finally {
      setBusyAction(false);
    }
  };

  const handleReject = async () => {
    if (rejectReason.trim().length < 3) {
      toast.error('Please enter a brief rejection reason (min 3 chars).');
      return;
    }
    setBusyAction(true);
    try {
      const res = await authFetch(`/api/control-room/incidents/${detail.id}/reject`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ reason: rejectReason.trim() }),
      });
      const body = await res.json();
      if (!res.ok) {
        toast.error(body.detail || 'Reject failed');
        return;
      }
      setDetail(body);
      setAuditLogs(body.audit_logs || []);
      onUpdated(body);
      setRejectOpen(false);
      setRejectReason('');
      toast.info(`Incident ${body.ticket_reference} marked REJECTED`);
    } finally {
      setBusyAction(false);
    }
  };

  const hasCoords = detail.latitude !== null && detail.longitude !== null;

  return (
    <div className="bg-card border-border space-y-5 rounded-2xl border p-5 shadow-md">
      {/* Header */}
      <div className="flex flex-wrap items-start justify-between gap-3 border-b border-white/10 pb-4">
        <div>
          <div className="flex flex-wrap items-center gap-2">
            <h2 className="font-mono text-lg font-bold">{detail.ticket_reference}</h2>
            {detail.is_simulated && (
              <span className="rounded bg-violet-500/20 px-2 py-0.5 font-mono text-[11px] font-semibold text-violet-300">
                {t.simulatedTag}
              </span>
            )}
            <span className="bg-secondary rounded px-2 py-0.5 font-mono text-xs">
              {detail.priority_category} ·{' '}
              <span className="tabular-nums">{detail.priority_score.toFixed(0)}</span>/100
            </span>
          </div>
          <p className="text-muted-foreground mt-1 font-mono text-xs">
            {detail.verification_status} · {detail.location_status}
          </p>
        </div>

        {/* Human Operator Actions */}
        <div className="flex flex-wrap gap-2">
          <Button
            type="button"
            size="sm"
            disabled={busyAction}
            onClick={() => handleConfirm(false)}
            className="min-h-10 gap-1.5 bg-emerald-600 text-white hover:bg-emerald-500 active:scale-[0.96]"
          >
            {busyAction ? (
              <Loader2 className="size-4 animate-spin" />
            ) : (
              <CheckCircle2 className="size-4 shrink-0" strokeWidth={1.75} />
            )}
            {t.confirmAction}
          </Button>
          {hasCoords && detail.location_status !== 'HUMAN_VERIFIED' && (
            <Button
              type="button"
              size="sm"
              variant="outline"
              disabled={busyAction}
              onClick={() => handleConfirm(true)}
              className="min-h-10 gap-1.5 active:scale-[0.96]"
            >
              <MapPinCheck className="size-4 shrink-0 text-emerald-400" strokeWidth={1.75} />
              {t.confirmWithMapAction}
            </Button>
          )}
          <Button
            type="button"
            size="sm"
            variant="outline"
            disabled={busyAction}
            onClick={openEditModal}
            className="min-h-10 gap-1.5 active:scale-[0.96]"
          >
            <Edit3 className="size-4 shrink-0" strokeWidth={1.75} />
            {t.editAction}
          </Button>
          <Button
            type="button"
            size="sm"
            variant="destructive"
            disabled={busyAction}
            onClick={() => setRejectOpen(true)}
            className="min-h-10 gap-1.5 active:scale-[0.96]"
          >
            <XCircle className="size-4 shrink-0" strokeWidth={1.75} />
            {t.rejectAction}
          </Button>
        </div>
      </div>

      {/* Flags */}
      {detail.flags.length > 0 && (
        <div className="flex flex-wrap gap-1.5">
          {detail.flags.map((flag) => (
            <span
              key={flag}
              className="inline-flex items-center gap-1 rounded-md border border-amber-500/30 bg-amber-500/15 px-2 py-0.5 font-mono text-[11px] font-medium text-amber-300"
            >
              <ShieldAlert className="size-3 shrink-0" strokeWidth={1.75} />
              {flag}
            </span>
          ))}
        </div>
      )}

      {/* Immutable Original Citizen Message */}
      <section className="rounded-xl border border-white/10 bg-neutral-950/60 p-3.5">
        <h3 className="text-muted-foreground mb-1 font-mono text-xs font-semibold uppercase">
          {t.originalMessage}
        </h3>
        <p className="text-sm leading-relaxed text-pretty">{detail.original_message}</p>
      </section>

      {/* Extracted & Location Evidence */}
      <section className="grid gap-3 sm:grid-cols-2">
        <div className="rounded-xl border border-white/10 bg-neutral-950/40 p-3.5 text-xs">
          <h3 className="text-muted-foreground mb-2 font-mono font-semibold uppercase">
            {t.priorityReason}
          </h3>
          <p className="leading-relaxed text-pretty">{detail.priority_reason || '—'}</p>
        </div>
        <div className="rounded-xl border border-white/10 bg-neutral-950/40 p-3.5 text-xs">
          <h3 className="text-muted-foreground mb-2 font-mono font-semibold uppercase">
            {t.locationEvidence}
          </h3>
          <p>
            {detail.location_text || 'Unknown'}{' '}
            {detail.location_evidence ? `("${detail.location_evidence}")` : ''}
          </p>
          <p className="text-muted-foreground mt-1 font-mono tabular-nums">
            Coords:{' '}
            {hasCoords ? `${detail.latitude?.toFixed(4)}, ${detail.longitude?.toFixed(4)}` : 'None'}
          </p>
        </div>
      </section>

      {/* Suggested Resources (Advisory only) */}
      <section>
        <h3 className="text-muted-foreground mb-2 font-mono text-xs font-semibold uppercase">
          {t.suggestedResources}
        </h3>
        {resources.length === 0 ? (
          <p className="text-muted-foreground text-xs">No resource recommendations generated.</p>
        ) : (
          <div className="grid gap-2 sm:grid-cols-2">
            {resources.map((r) => (
              <div
                key={r.id}
                className="rounded-xl border border-sky-500/20 bg-sky-950/20 p-3 text-xs"
              >
                <div className="flex items-center justify-between gap-2">
                  <span className="font-semibold text-sky-200">{r.resource_name}</span>
                  <span className="rounded bg-sky-500/20 px-1.5 py-0.5 font-mono text-[10px] text-sky-300">
                    {r.status} · {r.suggested_priority}
                  </span>
                </div>
                <p className="text-muted-foreground mt-1 text-pretty">{r.reason}</p>
              </div>
            ))}
          </div>
        )}
      </section>

      {/* Source Reports, Duplicates, Priority History & Audit Trail */}
      <div className="grid gap-4 lg:grid-cols-2">
        <section className="rounded-xl border border-white/10 p-3.5">
          <h3 className="text-muted-foreground mb-2 font-mono text-xs font-semibold uppercase">
            {t.priorityHistory} ({priorityHistory.length})
          </h3>
          <ul className="space-y-1.5 text-xs">
            {priorityHistory.map((h) => (
              <li key={h.id} className="border-b border-white/5 pb-1.5 last:border-none">
                <span className="font-mono font-semibold tabular-nums">
                  {h.priority_category} ({h.priority_score})
                </span>{' '}
                — <span className="text-muted-foreground">{h.reason}</span>
              </li>
            ))}
          </ul>
          {duplicates.length > 0 && (
            <div className="mt-3 border-t border-white/10 pt-2">
              <h4 className="text-muted-foreground mb-1 font-mono text-[11px] font-semibold uppercase">
                {t.duplicateLinks} ({duplicates.length})
              </h4>
              {duplicates.map((d) => (
                <p key={d.id} className="text-muted-foreground text-xs">
                  {d.link_type} ({d.status}) · {d.reason}
                </p>
              ))}
            </div>
          )}
        </section>

        <section className="rounded-xl border border-white/10 p-3.5">
          <h3 className="text-muted-foreground mb-2 font-mono text-xs font-semibold uppercase">
            {t.auditTrail} ({auditLogs.length})
          </h3>
          <ul className="max-h-48 space-y-1.5 overflow-y-auto pr-1 text-xs">
            {auditLogs.map((a) => (
              <li key={a.id} className="border-b border-white/5 pb-1.5 last:border-none">
                <span className="font-mono font-semibold">{a.action}</span>{' '}
                <span className="text-muted-foreground">
                  by {a.actor_type}:{a.actor_id}
                </span>
              </li>
            ))}
          </ul>
        </section>
      </div>

      {/* Edit Radix Dialog */}
      <Dialog.Root open={editOpen} onOpenChange={setEditOpen}>
        <Dialog.Portal>
          <Dialog.Overlay className="fixed inset-0 z-50 bg-black/70 backdrop-blur-xs" />
          <Dialog.Content className="bg-card border-border fixed top-1/2 left-1/2 z-50 max-h-[90dvh] w-[92vw] max-w-lg -translate-x-1/2 -translate-y-1/2 overflow-y-auto rounded-2xl border p-6 shadow-2xl">
            <div className="mb-4 flex items-center justify-between">
              <Dialog.Title className="text-base font-semibold">
                {t.editAction} · {detail.ticket_reference}
              </Dialog.Title>
              <Dialog.Close asChild>
                <button
                  type="button"
                  aria-label="Close edit dialog"
                  className="hover:bg-accent inline-flex size-10 items-center justify-center rounded-md"
                >
                  <X className="size-4" />
                </button>
              </Dialog.Close>
            </div>
            <form onSubmit={handleEditSubmit} className="space-y-3 text-sm">
              <div className="grid gap-3 sm:grid-cols-2">
                <div>
                  <label className="mb-1 block text-xs font-medium">Incident Type</label>
                  <input
                    value={editType}
                    onChange={(e) => setEditType(e.target.value)}
                    className="border-input bg-background min-h-10 w-full rounded-md border px-2.5"
                  />
                </div>
                <div>
                  <label className="mb-1 block text-xs font-medium">Priority Category</label>
                  <select
                    value={editPriority}
                    onChange={(e) => setEditPriority(e.target.value as PriorityCategory)}
                    className="border-input bg-background min-h-10 w-full rounded-md border px-2.5"
                  >
                    <option value="CRITICAL">CRITICAL</option>
                    <option value="HIGH">HIGH</option>
                    <option value="MEDIUM">MEDIUM</option>
                    <option value="LOW">LOW</option>
                  </select>
                </div>
              </div>
              <div className="grid gap-3 sm:grid-cols-2">
                <div>
                  <label className="mb-1 block text-xs font-medium">Location Text</label>
                  <input
                    value={editLocation}
                    onChange={(e) => setEditLocation(e.target.value)}
                    className="border-input bg-background min-h-10 w-full rounded-md border px-2.5"
                  />
                </div>
                <div>
                  <label className="mb-1 block text-xs font-medium">Location Status</label>
                  <select
                    value={editLocStatus}
                    onChange={(e) => setEditLocStatus(e.target.value as LocationStatus)}
                    className="border-input bg-background min-h-10 w-full rounded-md border px-2.5"
                  >
                    <option value="UNKNOWN">UNKNOWN</option>
                    <option value="EXTRACTED">EXTRACTED</option>
                    <option value="GEOCODED_UNVERIFIED">GEOCODED_UNVERIFIED</option>
                    <option value="HUMAN_VERIFIED">HUMAN_VERIFIED</option>
                    <option value="INVALID">INVALID</option>
                  </select>
                </div>
              </div>
              <div className="grid gap-3 sm:grid-cols-4">
                <div>
                  <label className="mb-1 block text-xs font-medium">Latitude</label>
                  <input
                    type="number"
                    step="any"
                    value={editLat}
                    onChange={(e) => setEditLat(e.target.value)}
                    className="border-input bg-background min-h-10 w-full rounded-md border px-2.5 tabular-nums"
                  />
                </div>
                <div>
                  <label className="mb-1 block text-xs font-medium">Longitude</label>
                  <input
                    type="number"
                    step="any"
                    value={editLon}
                    onChange={(e) => setEditLon(e.target.value)}
                    className="border-input bg-background min-h-10 w-full rounded-md border px-2.5 tabular-nums"
                  />
                </div>
                <div>
                  <label className="mb-1 block text-xs font-medium">{t.affected}</label>
                  <input
                    type="number"
                    min={0}
                    value={editAffected}
                    onChange={(e) => setEditAffected(e.target.value)}
                    className="border-input bg-background min-h-10 w-full rounded-md border px-2.5 tabular-nums"
                  />
                </div>
                <div>
                  <label className="mb-1 block text-xs font-medium">{t.injuries}</label>
                  <input
                    type="number"
                    min={0}
                    value={editInjuries}
                    onChange={(e) => setEditInjuries(e.target.value)}
                    className="border-input bg-background min-h-10 w-full rounded-md border px-2.5 tabular-nums"
                  />
                </div>
              </div>
              <div>
                <label className="mb-1 block text-xs font-medium">Priority Reason / Note</label>
                <input
                  value={editNote}
                  onChange={(e) => setEditNote(e.target.value)}
                  placeholder="Operator verification note..."
                  className="border-input bg-background min-h-10 w-full rounded-md border px-2.5"
                />
              </div>
              <div className="flex justify-end gap-2 pt-2">
                <Button type="button" variant="outline" onClick={() => setEditOpen(false)}>
                  {t.cancel}
                </Button>
                <Button type="submit" disabled={busyAction}>
                  {t.saveChanges}
                </Button>
              </div>
            </form>
          </Dialog.Content>
        </Dialog.Portal>
      </Dialog.Root>

      {/* Reject AlertDialog (ibelick rule: destructive confirmation) */}
      <AlertDialog.Root open={rejectOpen} onOpenChange={setRejectOpen}>
        <AlertDialog.Portal>
          <AlertDialog.Overlay className="fixed inset-0 z-50 bg-black/70 backdrop-blur-xs" />
          <AlertDialog.Content className="bg-card border-border fixed top-1/2 left-1/2 z-50 w-[92vw] max-w-md -translate-x-1/2 -translate-y-1/2 rounded-2xl border p-6 shadow-2xl">
            <AlertDialog.Title className="text-base font-semibold">
              {t.rejectConfirmTitle}
            </AlertDialog.Title>
            <AlertDialog.Description className="text-muted-foreground mt-2 text-xs leading-relaxed">
              {t.rejectConfirmDesc}
            </AlertDialog.Description>
            <div className="mt-4">
              <label
                htmlFor="reject-reason-input"
                className="mb-1 block text-xs font-medium uppercase"
              >
                {t.rejectReasonLabel}
              </label>
              <input
                id="reject-reason-input"
                value={rejectReason}
                onChange={(e) => setRejectReason(e.target.value)}
                placeholder="e.g., Confirmed prank / duplicate test"
                className="border-input bg-background min-h-10 w-full rounded-md border px-3 text-sm"
              />
            </div>
            <div className="mt-5 flex justify-end gap-2">
              <AlertDialog.Cancel asChild>
                <Button type="button" variant="outline">
                  {t.cancel}
                </Button>
              </AlertDialog.Cancel>
              <Button
                type="button"
                variant="destructive"
                disabled={busyAction}
                onClick={handleReject}
              >
                {t.rejectAction}
              </Button>
            </div>
          </AlertDialog.Content>
        </AlertDialog.Portal>
      </AlertDialog.Root>
    </div>
  );
}
