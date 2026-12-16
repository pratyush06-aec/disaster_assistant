'use client';

import React, { useEffect, useRef } from 'react';
import 'leaflet/dist/leaflet.css';
import { MapPin } from 'lucide-react';
import { useI18n } from '@/lib/i18n';
import type { IncidentRecord } from '@/types/incident';

interface VerifiedMapProps {
  incidents: IncidentRecord[];
  onSelectIncident: (incident: IncidentRecord) => void;
}

export function VerifiedMap({ incidents, onSelectIncident }: VerifiedMapProps) {
  const { t } = useI18n();
  const containerRef = useRef<HTMLDivElement>(null);
  const mapRef = useRef<import('leaflet').Map | null>(null);
  const layerGroupRef = useRef<import('leaflet').LayerGroup | null>(null);

  // Strictly enforce HUMAN_VERIFIED-only coordinate filtering on the map.
  const verifiedIncidents = incidents.filter(
    (inc) =>
      inc.location_status === 'HUMAN_VERIFIED' &&
      typeof inc.latitude === 'number' &&
      typeof inc.longitude === 'number' &&
      Number.isFinite(inc.latitude) &&
      Number.isFinite(inc.longitude)
  );

  useEffect(() => {
    let mounted = true;
    async function initMap() {
      if (!containerRef.current || mapRef.current) return;
      const L = await import('leaflet');
      if (!mounted || !containerRef.current) return;

      const map = L.map(containerRef.current, {
        center: [22.5726, 88.3639],
        zoom: 7,
      });
      L.tileLayer('https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png', {
        attribution: '&copy; OpenStreetMap contributors',
        maxZoom: 18,
      }).addTo(map);

      layerGroupRef.current = L.layerGroup().addTo(map);
      mapRef.current = map;
    }

    initMap();
    return () => {
      mounted = false;
      if (mapRef.current) {
        mapRef.current.remove();
        mapRef.current = null;
        layerGroupRef.current = null;
      }
    };
  }, []);

  useEffect(() => {
    let active = true;
    async function syncMarkers() {
      if (!mapRef.current || !layerGroupRef.current) return;
      const L = await import('leaflet');
      if (!active || !layerGroupRef.current || !mapRef.current) return;

      layerGroupRef.current.clearLayers();
      const bounds: [number, number][] = [];

      for (const inc of verifiedIncidents) {
        const lat = inc.latitude as number;
        const lon = inc.longitude as number;
        bounds.push([lat, lon]);

        const color =
          inc.priority_category === 'CRITICAL'
            ? '#ef4444'
            : inc.priority_category === 'HIGH'
              ? '#f97316'
              : inc.priority_category === 'MEDIUM'
                ? '#f59e0b'
                : '#10b981';

        const marker = L.circleMarker([lat, lon], {
          radius: 9,
          color,
          fillColor: color,
          fillOpacity: 0.75,
          weight: 2,
        });

        // Use plain text binding to avoid HTML injection from untrusted fields.
        const label = `${inc.ticket_reference} · ${inc.priority_category} · ${inc.location_text || 'Verified'}`;
        marker.bindTooltip(label, { direction: 'top' });
        marker.on('click', () => onSelectIncident(inc));
        marker.addTo(layerGroupRef.current);
      }

      if (bounds.length > 0) {
        mapRef.current.fitBounds(bounds, { padding: [32, 32], maxZoom: 12 });
      }
    }

    syncMarkers();
    return () => {
      active = false;
    };
  }, [verifiedIncidents, onSelectIncident]);

  return (
    <div className="bg-card border-border rounded-2xl border p-4 shadow-md">
      <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <MapPin className="size-4 shrink-0 text-emerald-400" strokeWidth={1.75} />
          <h2 className="text-base font-semibold">{t.verifiedMap}</h2>
        </div>
        <span className="text-muted-foreground font-mono text-xs tabular-nums">
          {verifiedIncidents.length} HUMAN_VERIFIED
        </span>
      </div>

      <p className="text-muted-foreground mb-3 text-xs text-pretty">{t.mapRuleNote}</p>

      <div className="relative overflow-hidden rounded-xl border border-white/10">
        <div ref={containerRef} className="h-[420px] w-full bg-neutral-900" />
        {verifiedIncidents.length === 0 && (
          <div className="pointer-events-none absolute inset-0 flex items-center justify-center bg-neutral-950/60 p-4 text-center">
            <p className="text-muted-foreground text-sm">{t.noVerifiedMarkers}</p>
          </div>
        )}
      </div>
    </div>
  );
}
