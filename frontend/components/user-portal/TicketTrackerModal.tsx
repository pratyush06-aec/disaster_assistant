'use client';

import React, { useCallback, useEffect, useRef, useState } from 'react';
import { createPortal } from 'react-dom';
import 'leaflet/dist/leaflet.css';
import { Loader2, MapPin, RefreshCw, X } from 'lucide-react';
import { Button } from '@/components/ui/button';
import { authFetch } from '@/lib/client-auth';
import { cn } from '@/lib/shadcn/utils';
import type { IncidentRecord } from '@/types/incident';

interface TicketTrackerModalProps {
  incident: IncidentRecord;
  onClose: () => void;
}

function getUserTrackingMessage(inc: IncidentRecord): {
  headline: string;
  badgeClass: string;
} {
  if (inc.verification_status === 'CONFIRMED') {
    return {
      headline: 'Confirmed — Help has been sent to you.',
      badgeClass: 'border-[#88ccff]/40 bg-[#88ccff]/15 text-[#88ccff]',
    };
  }
  if (inc.verification_status === 'REJECTED') {
    return {
      headline: 'Closed by control room.',
      badgeClass: 'border-[#ff4d4d]/25 bg-[#1b0808] text-[#b89c9a]',
    };
  }
  return {
    headline: 'Pending — Your case is under review.',
    badgeClass: 'border-[#ff4d4d]/40 bg-[#bc0b0b]/25 text-[#ffd8d4]',
  };
}

export function TicketTrackerModal({ incident, onClose }: TicketTrackerModalProps) {
  const [detail, setDetail] = useState<IncidentRecord>(incident);
  const [loading, setLoading] = useState(true);
  const [mounted, setMounted] = useState(false);

  const mapContainerRef = useRef<HTMLDivElement>(null);
  const mapRef = useRef<import('leaflet').Map | null>(null);
  const layerGroupRef = useRef<import('leaflet').LayerGroup | null>(null);

  useEffect(() => {
    setMounted(true);
  }, []);

  const refreshTracking = useCallback(async () => {
    setLoading(true);
    try {
      const incRes = await authFetch(`/api/control-room/incidents/${incident.id}`, {
        cache: 'no-store',
      });
      if (incRes.ok) {
        setDetail(await incRes.json());
      }
    } finally {
      setLoading(false);
    }
  }, [incident.id]);

  useEffect(() => {
    void refreshTracking();
  }, [refreshTracking]);

  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === 'Escape') onClose();
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, [onClose]);

  const hasCoords =
    typeof detail.latitude === 'number' &&
    typeof detail.longitude === 'number' &&
    Number.isFinite(detail.latitude) &&
    Number.isFinite(detail.longitude);

  useEffect(() => {
    if (!mounted || !hasCoords) return;
    let active = true;
    async function initMap() {
      if (!mapContainerRef.current || mapRef.current) return;
      const L = await import('leaflet');
      if (!active || !mapContainerRef.current) return;

      const lat = detail.latitude as number;
      const lon = detail.longitude as number;
      const map = L.map(mapContainerRef.current, {
        center: [lat, lon],
        zoom: 13,
      });
      L.tileLayer('https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png', {
        attribution: '&copy; OpenStreetMap contributors',
        maxZoom: 18,
      }).addTo(map);

      layerGroupRef.current = L.layerGroup().addTo(map);
      mapRef.current = map;
      setTimeout(() => map.invalidateSize(), 60);
    }

    void initMap();
    return () => {
      active = false;
      if (mapRef.current) {
        mapRef.current.remove();
        mapRef.current = null;
        layerGroupRef.current = null;
      }
    };
  }, [mounted, hasCoords, detail.latitude, detail.longitude]);

  useEffect(() => {
    if (!mounted || !hasCoords) return;
    let active = true;
    async function syncPath() {
      if (!mapRef.current || !layerGroupRef.current) return;
      const L = await import('leaflet');
      if (!active || !layerGroupRef.current || !mapRef.current) return;

      layerGroupRef.current.clearLayers();
      const userLat = detail.latitude as number;
      const userLon = detail.longitude as number;
      const helpLat = userLat + 0.018;
      const helpLon = userLon - 0.022;

      const userMarker = L.circleMarker([userLat, userLon], {
        radius: 9,
        color: '#ff3300',
        fillColor: '#bc0b0b',
        fillOpacity: 0.9,
        weight: 2.5,
      });
      userMarker.bindTooltip(detail.location_text || 'Reported Location', {
        permanent: true,
        direction: 'top',
      });
      userMarker.addTo(layerGroupRef.current);

      const helpCenterMarker = L.circleMarker([helpLat, helpLon], {
        radius: 9,
        color: '#88ccff',
        fillColor: '#88ccff',
        fillOpacity: 0.9,
        weight: 2.5,
      });
      helpCenterMarker.bindTooltip('Help Center', {
        permanent: true,
        direction: 'bottom',
      });
      helpCenterMarker.addTo(layerGroupRef.current);

      L.polyline(
        [
          [helpLat, helpLon],
          [userLat, userLon],
        ],
        {
          color: detail.verification_status === 'CONFIRMED' ? '#88ccff' : '#ff4d4d',
          weight: 3,
          dashArray: detail.verification_status === 'CONFIRMED' ? undefined : '6 6',
        }
      ).addTo(layerGroupRef.current);

      mapRef.current.fitBounds(
        [
          [helpLat, helpLon],
          [userLat, userLon],
        ],
        { padding: [48, 48], maxZoom: 14 }
      );
    }

    void syncPath();
    return () => {
      active = false;
    };
  }, [
    mounted,
    hasCoords,
    detail.latitude,
    detail.longitude,
    detail.location_text,
    detail.verification_status,
  ]);

  if (!mounted) return null;

  const status = getUserTrackingMessage(detail);

  return createPortal(
    <div
      role="dialog"
      aria-modal="true"
      aria-labelledby="ticket-tracker-title"
      className="fixed inset-0 z-[100] flex items-center justify-center bg-[#050000]/80 p-4 backdrop-blur-sm"
      onClick={(e) => {
        if (e.target === e.currentTarget) onClose();
      }}
    >
      <div className="max-h-[90dvh] w-full max-w-2xl overflow-y-auto rounded-2xl border border-[#ff4d4d]/35 bg-[#140606]/95 p-4 text-[#f6efee] shadow-[0_24px_64px_rgba(5,0,0,0.95),0_0_36px_rgba(188,11,11,0.32)] sm:p-5">
        {/* Header */}
        <div className="mb-4 flex flex-wrap items-center justify-between gap-3 border-b border-[#ff4d4d]/20 pb-3">
          <div>
            <h2 id="ticket-tracker-title" className="font-mono text-base font-bold text-[#ffd8d4]">
              {detail.ticket_reference}
            </h2>
            <p
              className={cn(
                'mt-1.5 inline-block rounded-full border px-3 py-1 text-xs font-medium',
                status.badgeClass
              )}
            >
              {status.headline}
            </p>
          </div>

          <div className="flex items-center gap-2">
            <Button
              type="button"
              variant="outline"
              size="sm"
              onClick={() => void refreshTracking()}
              disabled={loading}
              aria-label="Refresh ticket status"
              className="min-h-9 border-[#ff4d4d]/35 bg-[#1e0a0a]/90 text-[#ffd8d4] hover:bg-[#2a0d0d] hover:text-white"
            >
              {loading ? (
                <Loader2 className="size-4 animate-spin" />
              ) : (
                <RefreshCw className="size-4" />
              )}
            </Button>
            <button
              type="button"
              aria-label="Close ticket tracker"
              onClick={onClose}
              className="inline-flex size-9 shrink-0 items-center justify-center rounded-lg text-[#b89c9a] transition-colors hover:bg-[#2a0d0d] hover:text-[#ffd8d4]"
            >
              <X className="size-4" strokeWidth={1.75} />
            </button>
          </div>
        </div>

        {/* Map showing only the path between the Help Center and the reporter */}
        <div className="overflow-hidden rounded-xl border border-[#ff4d4d]/25 bg-[#1b0808]/80">
          <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[#ff4d4d]/15 px-3.5 py-2 text-xs">
            <span className="inline-flex items-center gap-1.5 font-medium text-[#ffd8d4]">
              <MapPin className="size-3.5 text-[#ff4d4d]" strokeWidth={1.75} />
              Help Center → {detail.location_text || 'Reported Location'}
            </span>
          </div>

          {hasCoords ? (
            <div ref={mapContainerRef} className="h-56 w-full sm:h-72" />
          ) : (
            <div className="flex h-48 flex-col items-center justify-center gap-1.5 p-4 text-center text-xs text-[#b89c9a]">
              <MapPin className="size-5 text-[#ff4d4d]/60" strokeWidth={1.75} />
              <p>Location coordinates are not attached yet.</p>
            </div>
          )}
        </div>
      </div>
    </div>,
    document.body
  );
}
