import type { Moment, MomentType } from '../lib/api';
import { fmtDuration } from '../lib/format';

const NAMES: Record<MomentType, string> = {
  rage_click: 'Rage click',
  dead_click: 'Dead click',
  error: 'Error',
  idle: 'Idle',
};

type Props = {
  moments: Moment[];
  current: number;
  onSeek: (offset: number) => void;
};

export function MomentsPanel({ moments, current, onSeek }: Props) {
  if (moments.length === 0) return <p className="muted">No moments detected in this session.</p>;
  return (
    <div className="moments">
      <h3>Moments ({moments.length})</h3>
      <ul>
        {moments.map((m, i) => {
          const end = m.offset_ms + (m.duration_ms ?? 2000);
          const active = current >= m.offset_ms - 500 && current <= end;
          return (
            <li key={i} className={active ? 'active' : ''}>
              <button onClick={() => onSeek(Math.max(0, m.offset_ms - 500))}>
                <span className={`badge badge-${m.type}`}>{NAMES[m.type]}</span>
                <span className="time">{fmtDuration(m.offset_ms)}</span>
                <span className="label">{m.label}</span>
              </button>
            </li>
          );
        })}
      </ul>
    </div>
  );
}
