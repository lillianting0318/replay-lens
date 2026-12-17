import { useEffect, useState } from 'react';
import { getManifest, getMoments, type Manifest, type Moment } from '../lib/api';
import { assessPlayability } from '../lib/playability';
import { fmtDate, fmtDuration, fmtKB } from '../lib/format';
import { ReplayView, type LoadStrategy } from './ReplayView';

export function SessionPage({ id }: { id: string }) {
  const [manifest, setManifest] = useState<Manifest | null>(null);
  const [moments, setMoments] = useState<Moment[]>([]);
  const [error, setError] = useState('');
  const [strategy, setStrategy] = useState<LoadStrategy>('prefetch');
  const [firstFrameMs, setFirstFrameMs] = useState<number | null>(null);

  useEffect(() => {
    getManifest(id).then(setManifest).catch((e: Error) => setError(e.message));
    // Moments are a nice-to-have: if they fail, the replay still works.
    getMoments(id).then(setMoments).catch(() => setMoments([]));
  }, [id]);

  if (error) return <p className="error-box">Could not load session: {error}</p>;
  if (!manifest) return <p className="muted">Loading session…</p>;

  const play = assessPlayability(manifest);
  return (
    <div>
      <a href="#/">← All sessions</a>
      <h2>Session {id.slice(0, 8)}</h2>
      <p className="muted">
        {fmtDate(manifest.started_at)} · {fmtDuration(manifest.duration_ms)} · {manifest.event_count} events ·{' '}
        {manifest.error_count} errors · {manifest.chunks.length} chunks · {fmtKB(manifest.bytes)}
      </p>

      {!play.ok ? (
        <p className="error-box">{play.reason}</p>
      ) : (
        <>
          {play.warning && <p className="warn-box">{play.warning}</p>}
          <div className="strategy">
            Load strategy:{' '}
            <select
              value={strategy}
              onChange={(e) => {
                setFirstFrameMs(null);
                setStrategy(e.target.value as LoadStrategy);
              }}
            >
              <option value="prefetch">first chunk, then prefetch the rest</option>
              <option value="all">download everything first</option>
            </select>
            {firstFrameMs !== null && <span className="ttff">time to first frame: {firstFrameMs} ms</span>}
          </div>
          <ReplayView key={strategy} manifest={manifest} strategy={strategy} moments={moments} onFirstFrame={setFirstFrameMs} />
        </>
      )}
    </div>
  );
}
