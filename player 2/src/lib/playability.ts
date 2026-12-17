import type { Manifest } from './api';

export type Playability =
  | { ok: true; warning?: string }
  | { ok: false; reason: string };

// Playback needs a full snapshot to rebuild the page before any change can be applied.
// The recorder puts it in chunk 1, so a session without chunk 1 can't be replayed at all.
export function assessPlayability(m: Manifest): Playability {
  if (m.chunks.length === 0) return { ok: false, reason: 'This session has no events.' };
  const first = m.chunks[0];
  if (first.seq !== 1 || !first.has_full_snapshot) {
    return {
      ok: false,
      reason: 'The start of this session (the full page snapshot) is missing, so it cannot be replayed.',
    };
  }
  if (m.missing_seqs.length > 0) {
    return { ok: true, warning: `Chunks ${m.missing_seqs.join(', ')} are missing; playback may jump over gaps.` };
  }
  return { ok: true };
}
