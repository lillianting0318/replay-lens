import { useState } from 'react';
import { getSummary, type Summary } from '../lib/api';
import { fmtDuration } from '../lib/format';

type Props = { sessionId: string; onSeek: (offset: number) => void };

// The summary costs an LLM call, so it is generated on request, not on every page load.
// Only sentences that passed the evidence check are shown by default; each one jumps to its moment.
export function SummaryPanel({ sessionId, onSeek }: Props) {
  const [summary, setSummary] = useState<Summary | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');
  const [showRejected, setShowRejected] = useState(false);

  async function load(refresh = false) {
    setLoading(true);
    setError('');
    try {
      setSummary(await getSummary(sessionId, refresh));
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setLoading(false);
    }
  }

  const verified = summary?.sentences.filter((s) => s.verified) ?? [];
  const rejected = summary?.sentences.filter((s) => !s.verified) ?? [];

  return (
    <div className="summary">
      <div className="summary-head">
        <h3>AI summary</h3>
        {!summary && (
          <button onClick={() => load()} disabled={loading}>
            {loading ? 'Generating…' : 'Generate summary'}
          </button>
        )}
        {summary && (
          <button className="secondary" onClick={() => load(true)} disabled={loading}>
            {loading ? 'Regenerating…' : 'Regenerate'}
          </button>
        )}
      </div>
      {error && <p className="error-box">Summary unavailable: {error}</p>}
      {summary && (
        <>
          <ul className="summary-list">
            {verified.map((s, i) => (
              <li key={i}>
                <button onClick={() => onSeek(Math.max(0, (s.ts_ms ?? 0) - 500))} title="Jump to the evidence">
                  <span className="time">{fmtDuration(s.ts_ms ?? 0)}</span>
                  <span>{s.text}</span>
                  <span className="check" title="Checked against the recorded events">✓</span>
                </button>
              </li>
            ))}
          </ul>
          <p className="muted">
            {summary.stats.verified} of {summary.stats.total} sentences backed by recorded events · {summary.model}
            {rejected.length > 0 && (
              <>
                {' · '}
                <a href="#" onClick={(e) => { e.preventDefault(); setShowRejected((v) => !v); }}>
                  {showRejected ? 'hide' : 'show'} {rejected.length} rejected
                </a>
              </>
            )}
          </p>
          {showRejected && (
            <ul className="summary-list rejected">
              {rejected.map((s, i) => (
                <li key={i}>
                  <div>
                    <s>{s.text}</s>
                    <div className="reason">{s.reason}</div>
                  </div>
                </li>
              ))}
            </ul>
          )}
        </>
      )}
    </div>
  );
}
