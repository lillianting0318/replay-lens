import type { Marker } from '../lib/markers';
import { fmtDuration } from '../lib/format';

type Props = {
  duration: number;
  current: number;
  loadedUntil: number; // offset up to which chunks are downloaded
  markers: Marker[];
  onSeek: (offset: number) => void;
};

export function Timeline({ duration, current, loadedUntil, markers, onSeek }: Props) {
  const pct = (ms: number) => `${Math.min(100, Math.max(0, (ms / duration) * 100))}%`;

  function handleBarClick(e: React.MouseEvent<HTMLDivElement>) {
    const rect = e.currentTarget.getBoundingClientRect();
    onSeek(((e.clientX - rect.left) / rect.width) * duration);
  }

  return (
    <div className="timeline">
      <div className="timeline-bar" onClick={handleBarClick}>
        <div className="timeline-loaded" style={{ width: pct(loadedUntil) }} />
        <div className="timeline-progress" style={{ width: pct(current) }} />
        {markers.map((m, i) => (
          <button
            key={`${m.kind}-${m.offset}-${i}`}
            className={`marker marker-${m.kind}`}
            style={{ left: pct(m.offset) }}
            title={`${fmtDuration(m.offset)} · ${m.label}`}
            onClick={(e) => {
              e.stopPropagation(); // don't also trigger the bar's seek
              onSeek(Math.max(0, m.offset - 500)); // start just before the moment
            }}
          />
        ))}
      </div>
      <div className="timeline-legend">
        <span><i className="dot marker-click" /> click</span>
        <span><i className="dot marker-step" /> step</span>
        <span><i className="dot marker-error" /> error</span>
        <span className="muted">grey = downloaded</span>
      </div>
    </div>
  );
}
