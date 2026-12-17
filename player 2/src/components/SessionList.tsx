import { useEffect, useState } from 'react';
import { listSessions, type SessionSummary } from '../lib/api';
import { fmtDate, fmtDuration, fmtKB } from '../lib/format';

export function SessionList() {
  const [sessions, setSessions] = useState<SessionSummary[] | null>(null);
  const [error, setError] = useState('');

  useEffect(() => {
    listSessions().then(setSessions).catch((e: Error) => setError(e.message));
  }, []);

  if (error) return <p className="error-box">Could not load sessions: {error}. Is the API running on port 8000?</p>;
  if (!sessions) return <p className="muted">Loading sessions…</p>;
  if (sessions.length === 0)
    return <p className="muted">No sessions yet. Open the demo site (port 5173) and click around.</p>;

  return (
    <table className="sessions">
      <thead>
        <tr>
          <th>Started</th><th>Duration</th><th>Events</th><th>Errors</th><th>Size</th><th>Status</th>
        </tr>
      </thead>
      <tbody>
        {sessions.map((s) => (
          <tr key={s.session_id} onClick={() => (location.hash = `#/sessions/${s.session_id}`)}>
            <td>{fmtDate(s.started_at)}</td>
            <td>{fmtDuration(s.duration_ms)}</td>
            <td>{s.event_count}</td>
            <td className={s.error_count ? 'has-errors' : ''}>{s.error_count}</td>
            <td>{fmtKB(s.bytes)}</td>
            <td>
              {s.missing_seqs.length === 0 ? (
                <span className="pill ok">complete</span>
              ) : (
                <span className="pill warn">missing {s.missing_seqs.length}</span>
              )}
            </td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}
