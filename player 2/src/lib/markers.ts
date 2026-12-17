import type { eventWithTime } from '@rrweb/types';

// rrweb event type numbers (same table as in the M1 notes)
const INCREMENTAL = 3;
const CUSTOM = 5;
const PLUGIN = 6;
const MOUSE_INTERACTION = 2; // incremental source
const CLICK = 2; // mouse interaction type

export type MarkerKind = 'click' | 'step' | 'error';
export type Marker = { kind: MarkerKind; offset: number; label: string };

// Turn raw rrweb events into timeline markers. `startedAt` is the session start
// timestamp from the manifest, so offset = milliseconds since the session started.
export function extractMarkers(events: eventWithTime[], startedAt: number): Marker[] {
  const out: Marker[] = [];
  for (const e of events) {
    const offset = e.timestamp - startedAt;
    const data = e.data as Record<string, any>;
    if (e.type === INCREMENTAL && data.source === MOUSE_INTERACTION && data.type === CLICK) {
      out.push({ kind: 'click', offset, label: 'Click' });
    } else if (e.type === CUSTOM && data.tag === 'step') {
      out.push({ kind: 'step', offset, label: `Step: ${data.payload?.step ?? '?'}` });
    } else if (e.type === PLUGIN && data.payload?.level === 'error') {
      const text = (data.payload.payload ?? []).join(' ').replace(/^"|"$/g, '');
      out.push({ kind: 'error', offset, label: `Error: ${text.slice(0, 80)}` });
    }
  }
  return out;
}
