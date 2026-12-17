import { useCallback, useEffect, useRef, useState } from 'react';
import { Replayer } from '@rrweb/replay';
import '@rrweb/replay/dist/style.css';
import { getReplayConsolePlugin } from '@rrweb/rrweb-plugin-console-replay';
import type { eventWithTime } from '@rrweb/types';
import { getChunk, type Manifest, type Moment } from '../lib/api';
import { extractMarkers, type Marker } from '../lib/markers';
import { fmtDuration } from '../lib/format';
import { Timeline } from './Timeline';
import { MomentsPanel } from './MomentsPanel';
import { SummaryPanel } from './SummaryPanel';

export type LoadStrategy = 'prefetch' | 'all';

type Props = {
  manifest: Manifest;
  strategy: LoadStrategy;
  moments: Moment[];
  onFirstFrame?: (ms: number) => void;
};

export function ReplayView({ manifest, strategy, moments, onFirstFrame }: Props) {
  const stageRef = useRef<HTMLDivElement>(null);
  const replayerRef = useRef<Replayer | null>(null);
  const [status, setStatus] = useState<'loading' | 'ready' | 'error'>('loading');
  const [error, setError] = useState('');
  const [markers, setMarkers] = useState<Marker[]>([]);
  const [loadedUntil, setLoadedUntil] = useState(0);
  const [chunksLoaded, setChunksLoaded] = useState(0);
  const [current, setCurrent] = useState(0);
  const [playing, setPlaying] = useState(false);

  const { session_id: id, started_at: startedAt, duration_ms: duration } = manifest;

  // Scale the recorded page (e.g. 1280×720) down to fit the stage width.
  const fit = useCallback(() => {
    const r = replayerRef.current;
    const stage = stageRef.current;
    if (!r || !stage) return;
    const w = r.iframe.width ? Number(r.iframe.width) : r.iframe.offsetWidth;
    const h = r.iframe.height ? Number(r.iframe.height) : r.iframe.offsetHeight;
    if (!w || !h) return;
    const scale = stage.clientWidth / w;
    r.wrapper.style.transform = `scale(${scale})`;
    r.wrapper.style.transformOrigin = 'top left';
    stage.style.height = `${h * scale}px`;
  }, []);

  useEffect(() => {
    let cancelled = false;
    const stage = stageRef.current!;
    const t0 = performance.now();
    const seqs = manifest.chunks.map((c) => c.seq);
    const lastTsOf = (seq: number) => manifest.chunks.find((c) => c.seq === seq)!.last_ts - startedAt;

    async function load() {
      try {
        let initial: eventWithTime[];
        let rest: { seq: number; events: Promise<eventWithTime[]> }[] = [];

        if (strategy === 'all') {
          // Baseline: download every chunk before showing anything.
          initial = (await Promise.all(seqs.map((s) => getChunk(id, s)))).flat();
        } else {
          // Download chunk 1 (it holds the full snapshot), start right away,
          // and start downloading the other chunks in parallel in the background.
          initial = await getChunk(id, seqs[0]);
          rest = seqs.slice(1).map((s) => ({ seq: s, events: getChunk(id, s) }));
        }
        if (cancelled) return;

        const r = new Replayer(initial, {
          root: stage,
          plugins: [getReplayConsolePlugin({ level: ['error', 'warn'] })],
          mouseTail: false,
          triggerFocus: false,
        });
        replayerRef.current = r;
        r.on('resize', fit);
        r.on('finish', () => setPlaying(false));
        r.pause(0); // render the first frame
        fit();

        onFirstFrame?.(Math.round(performance.now() - t0));
        setMarkers(extractMarkers(initial, startedAt));
        setChunksLoaded(strategy === 'all' ? seqs.length : 1);
        setLoadedUntil(strategy === 'all' ? duration : lastTsOf(seqs[0]));
        setStatus('ready');

        // Append the background chunks in seq order as they arrive.
        for (const { seq, events } of rest) {
          const evs = await events;
          if (cancelled) return;
          evs.forEach((e) => r.addEvent(e));
          setMarkers((prev) => [...prev, ...extractMarkers(evs, startedAt)]);
          setChunksLoaded((n) => n + 1);
          setLoadedUntil(lastTsOf(seq));
        }
      } catch (err) {
        if (!cancelled) {
          setError(err instanceof Error ? err.message : String(err));
          setStatus('error');
        }
      }
    }
    void load();

    const ro = new ResizeObserver(fit);
    ro.observe(stage);
    return () => {
      // React (StrictMode in dev) may run this effect twice: clean up fully each time.
      cancelled = true;
      ro.disconnect();
      replayerRef.current?.destroy();
      replayerRef.current = null;
      stage.innerHTML = '';
    };
  }, [id, strategy]); // eslint-disable-line react-hooks/exhaustive-deps

  // While playing, read the current time from the replayer ~10 times a second.
  useEffect(() => {
    if (!playing) return;
    const timer = window.setInterval(() => {
      const r = replayerRef.current;
      if (r) setCurrent(Math.min(duration, r.getCurrentTime()));
    }, 100);
    return () => window.clearInterval(timer);
  }, [playing, duration]);

  function togglePlay() {
    const r = replayerRef.current;
    if (!r) return;
    if (playing) {
      r.pause();
      setPlaying(false);
    } else {
      r.play(current >= duration ? 0 : current);
      setPlaying(true);
    }
  }

  function seek(offset: number) {
    const r = replayerRef.current;
    if (!r) return;
    const t = Math.min(Math.max(0, offset), duration);
    if (playing) r.play(t);
    else r.pause(t);
    setCurrent(t);
  }

  return (
    <div className="replay">
      <div className="stage" ref={stageRef} />
      {status === 'loading' && <p className="muted">Loading replay…</p>}
      {status === 'error' && <p className="error-box">Could not load this replay: {error}</p>}
      {status === 'ready' && (
        <>
          <div className="controls">
            <button onClick={togglePlay}>{playing ? 'Pause' : 'Play'}</button>
            <span className="time">
              {fmtDuration(current)} / {fmtDuration(duration)}
            </span>
            <span className="muted">
              chunks {chunksLoaded}/{manifest.chunks.length}
            </span>
          </div>
          <Timeline
            duration={duration}
            current={current}
            loadedUntil={loadedUntil}
            markers={markers}
            moments={moments}
            onSeek={seek}
          />
          <SummaryPanel sessionId={id} onSeek={seek} />
          <MomentsPanel moments={moments} current={current} onSeek={seek} />
        </>
      )}
    </div>
  );
}
