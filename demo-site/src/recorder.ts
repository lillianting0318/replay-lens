import { record } from '@rrweb/record';
import { getRecordConsolePlugin } from '@rrweb/rrweb-plugin-console-record';
import type { eventWithTime } from '@rrweb/types';

const API_URL = import.meta.env.VITE_API_URL ?? 'http://localhost:8000';
const FLUSH_EVERY_MS = 5_000; // send a chunk at least every 5 s...
const FLUSH_AT_EVENTS = 50; // ...or as soon as 50 events are buffered

export type Chunk = { session_id: string; seq: number; events: eventWithTime[] };
export type RecorderStats = {
  sessionId: string;
  eventsRecorded: number;
  chunksSent: number;
  chunksFailed: number;
  jsonBytes: number; // size before compression
  wireBytes: number; // size actually sent
};

// One session per browser tab. sessionStorage survives a reload but not a new tab,
// so a reload continues the same session instead of starting a new one.
function getSessionId(): string {
  let id = sessionStorage.getItem('rl_session_id');
  if (!id) {
    id = crypto.randomUUID();
    sessionStorage.setItem('rl_session_id', id);
    sessionStorage.setItem('rl_seq', '0');
  }
  return id;
}

async function gzip(text: string): Promise<Blob> {
  const stream = new Blob([text]).stream().pipeThrough(new CompressionStream('gzip'));
  return new Response(stream).blob();
}

export function startRecording(onStats?: (s: RecorderStats) => void) {
  const sessionId = getSessionId();
  let seq = Number(sessionStorage.getItem('rl_seq') ?? '0');
  let buffer: eventWithTime[] = [];
  let pending: Chunk[] = []; // chunks that failed to send; retried with the SAME seq
  const stats: RecorderStats = {
    sessionId, eventsRecorded: 0, chunksSent: 0, chunksFailed: 0, jsonBytes: 0, wireBytes: 0,
  };
  const report = () => onStats?.({ ...stats });

  // Move the buffer into a numbered chunk. The seq is assigned once, here,
  // so a retry of the same chunk reuses its number (the server can de-duplicate).
  function cutChunk(): void {
    if (buffer.length === 0) return;
    seq += 1;
    sessionStorage.setItem('rl_seq', String(seq));
    pending.push({ session_id: sessionId, seq, events: buffer });
    buffer = [];
  }

  let flushing = false;
  async function flush(): Promise<void> {
    cutChunk();
    if (flushing || pending.length === 0) return;
    flushing = true;
    try {
      while (pending.length > 0) {
        const chunk = pending[0];
        const json = JSON.stringify(chunk);
        const body = await gzip(json);
        const res = await fetch(`${API_URL}/sessions/${sessionId}/chunks?encoding=gzip`, {
          method: 'POST',
          headers: { 'Content-Type': 'application/octet-stream' },
          body,
        });
        if (!res.ok) throw new Error(`HTTP ${res.status}`);
        pending.shift();
        stats.chunksSent += 1;
        stats.jsonBytes += json.length;
        stats.wireBytes += body.size;
      }
    } catch (err) {
      // Keep the chunk in `pending`; the next flush retries it.
      // console.debug is not recorded (the plugin only records warn/error),
      // so the recorder does not record its own logs.
      stats.chunksFailed += 1;
      console.debug('[replaylens] upload failed, will retry', err);
    } finally {
      flushing = false;
      report();
    }
  }

  // The page is going away: no time for async gzip or awaiting a fetch.
  // sendBeacon queues the request and the browser sends it after the page is gone.
  // text/plain is a "CORS-safelisted" type, so no preflight is needed.
  function flushOnExit(): void {
    cutChunk();
    for (const chunk of pending) {
      navigator.sendBeacon(
        `${API_URL}/sessions/${sessionId}/chunks?encoding=identity`,
        new Blob([JSON.stringify(chunk)], { type: 'text/plain' }),
      );
    }
    pending = [];
  }

  const stop = record({
    emit(event) {
      buffer.push(event);
      stats.eventsRecorded += 1;
      if (buffer.length >= FLUSH_AT_EVENTS) void flush();
    },
    maskAllInputs: true, // typed values are replaced with *** before they leave the browser
    plugins: [getRecordConsolePlugin({ level: ['warn', 'error'] })],
  });

  const timer = window.setInterval(() => void flush(), FLUSH_EVERY_MS);
  window.addEventListener('pagehide', flushOnExit);
  document.addEventListener('visibilitychange', () => {
    if (document.visibilityState === 'hidden') flushOnExit();
  });

  return {
    sessionId,
    /** Add a named marker to the recording (shows up on the player timeline later). */
    mark: (tag: string, payload: Record<string, unknown> = {}) => record.addCustomEvent(tag, payload),
    stop: () => {
      window.clearInterval(timer);
      stop?.();
      void flush();
    },
  };
}
