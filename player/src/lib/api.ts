import type { eventWithTime } from '@rrweb/types';

export const API_URL: string = import.meta.env.VITE_API_URL ?? 'http://localhost:8000';

export type ChunkInfo = {
  seq: number;
  events: number;
  first_ts: number;
  last_ts: number;
  bytes: number;
  has_full_snapshot: boolean;
  errors: number;
};

export type Manifest = {
  session_id: string;
  started_at: number;
  ended_at: number;
  duration_ms: number;
  event_count: number;
  error_count: number;
  bytes: number;
  missing_seqs: number[];
  chunks: ChunkInfo[];
};

export type SessionSummary = {
  session_id: string;
  started_at: number;
  duration_ms: number;
  event_count: number;
  error_count: number;
  bytes: number;
  chunk_count: number;
  missing_seqs: number[];
};

async function getJSON<T>(path: string): Promise<T> {
  const res = await fetch(`${API_URL}${path}`);
  if (!res.ok) throw new Error(`${res.status} ${res.statusText} (${path})`);
  return res.json() as Promise<T>;
}

export type MomentType = 'rage_click' | 'dead_click' | 'error' | 'idle';
export type Moment = {
  type: MomentType;
  ts: number;
  offset_ms: number;
  duration_ms?: number;
  label: string;
  evidence_event_ids: number[];
};

export const listSessions = () => getJSON<SessionSummary[]>('/sessions');
export const getManifest = (id: string) => getJSON<Manifest>(`/sessions/${id}/manifest`);
export const getChunk = (id: string, seq: number) =>
  getJSON<eventWithTime[]>(`/sessions/${id}/chunks/${seq}`);
export const getMoments = (id: string) => getJSON<Moment[]>(`/sessions/${id}/moments`);

export type SummarySentence = {
  text: string;
  ts_ms: number | null;
  kind: string;
  verified: boolean;
  reason: string | null;
  evidence_item_ids: number[];
};
export type Summary = {
  model: string;
  generated_at: number;
  stats: { total: number; verified: number; rejected: number };
  sentences: SummarySentence[];
};

export async function getSummary(id: string, refresh = false): Promise<Summary> {
  const res = await fetch(`${API_URL}/sessions/${id}/summary${refresh ? '?refresh=true' : ''}`);
  if (!res.ok) {
    const body = await res.json().catch(() => ({}));
    throw new Error(body.detail ?? `${res.status} ${res.statusText}`);
  }
  return res.json() as Promise<Summary>;
}
