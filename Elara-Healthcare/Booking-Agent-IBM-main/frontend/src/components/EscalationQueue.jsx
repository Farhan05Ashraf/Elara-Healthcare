import { useCallback, useEffect, useState } from 'react';
import { AlertCircle, CheckCircle2, ShieldAlert, Send } from 'lucide-react';
import { useAuth } from '../auth/AuthContext';
import {
  listEscalations,
  escalationMessages,
  staffReply,
  resolveEscalation,
  ApiError,
} from '../api';
import { formatDateTime } from '../format';

const POLL_MS = 5000;

const CATEGORY = {
  emergency: { label: 'Possible emergency', fg: 'var(--danger)', bg: 'var(--danger-wash)' },
  pregnancy: { label: 'Pregnancy-related', fg: 'var(--pending)', bg: 'var(--pending-wash)' },
};

// Cases the AI refused to handle. Only doctors and nurses see this screen.
export default function EscalationQueue({ onCountChange }) {
  const { token } = useAuth();
  const [status, setStatus] = useState('open');
  const [cases, setCases] = useState([]);
  const [selectedId, setSelectedId] = useState(null);
  const [messages, setMessages] = useState([]);
  const [reply, setReply] = useState('');
  const [note, setNote] = useState('');
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);

  const selected = cases.find((c) => c.id === selectedId) || null;

  const loadCases = useCallback(async () => {
    try {
      const rows = await listEscalations(token, status);
      setCases(rows);
      if (status === 'open') onCountChange?.(rows.length);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Could not load cases.');
    }
  }, [token, status, onCountChange]);

  useEffect(() => {
    loadCases();
    const timer = setInterval(loadCases, POLL_MS);
    return () => clearInterval(timer);
  }, [loadCases]);

  useEffect(() => {
    if (!selectedId) {
      setMessages([]);
      return undefined;
    }
    let cancelled = false;
    const load = async () => {
      try {
        const rows = await escalationMessages(token, selectedId);
        if (!cancelled) setMessages(rows);
      } catch {
        // retried on the next poll
      }
    };
    load();
    const timer = setInterval(load, POLL_MS);
    return () => {
      cancelled = true;
      clearInterval(timer);
    };
  }, [token, selectedId]);

  const sendReply = async (e) => {
    e.preventDefault();
    const text = reply.trim();
    if (!text || !selected) return;
    setBusy(true);
    setError('');
    try {
      await staffReply(token, selected.id, text);
      setReply('');
      setMessages(await escalationMessages(token, selected.id));
      loadCases();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Could not send the reply.');
    } finally {
      setBusy(false);
    }
  };

  const resolve = async () => {
    if (!selected || !window.confirm('Mark this case as resolved? The patient will no longer be able to reply.')) return;
    setBusy(true);
    setError('');
    try {
      await resolveEscalation(token, selected.id, note.trim());
      setNote('');
      setSelectedId(null);
      loadCases();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Could not resolve the case.');
    } finally {
      setBusy(false);
    }
  };

  return (
    <div>
      <div className="banner" style={{ background: 'var(--danger-wash)', color: 'var(--danger)' }}>
        <ShieldAlert size={16} style={{ flex: 'none', marginTop: 1 }} />
        <span>
          These patients described a possible emergency or a pregnancy-related concern. The AI
          assistant has stopped for them — only doctors and nurses reply here.
        </span>
      </div>

      <div className="admin-filters">
        {['open', 'resolved'].map((s) => (
          <button
            key={s}
            className="filter-chip"
            data-active={status === s}
            onClick={() => {
              setStatus(s);
              setSelectedId(null);
            }}
          >
            {s === 'open' ? 'Open' : 'Resolved'}
          </button>
        ))}
      </div>

      {error && (
        <div className="banner banner--error" role="alert">
          <AlertCircle size={16} style={{ flex: 'none', marginTop: 1 }} />
          <span>{error}</span>
        </div>
      )}

      <div className="split">
        <div className="split__list">
          {cases.length === 0 ? (
            <div className="admin-empty">{status === 'open' ? 'No open cases. All clear.' : 'Nothing resolved yet.'}</div>
          ) : (
            cases.map((c) => {
              const cat = CATEGORY[c.category] || CATEGORY.emergency;
              const { date, time } = formatDateTime(c.created_at);
              return (
                <button
                  key={c.id}
                  className="list-item"
                  data-active={c.id === selectedId}
                  onClick={() => setSelectedId(c.id)}
                >
                  <span className="list-item__top">
                    <span className="admin-row__status" style={{ color: cat.fg, background: cat.bg }}>
                      {cat.label}
                    </span>
                    <span className="list-item__meta">{date} · {time}</span>
                  </span>
                  <span className="list-item__title">{c.patient_name || 'Anonymous visitor'}</span>
                  <span className="list-item__snippet">{c.trigger_text}</span>
                  {c.handler_name && <span className="list-item__meta">Handled by {c.handler_name}</span>}
                </button>
              );
            })
          )}
        </div>

        <div className="split__detail">
          {!selected ? (
            <div className="admin-empty">Select a case to read and reply.</div>
          ) : (
            <div className="card thread-card">
              <div className="thread-card__head">
                <strong>{selected.patient_name || 'Anonymous visitor'}</strong>
                {selected.patient_email && <span className="list-item__meta">{selected.patient_email}</span>}
              </div>

              <div className="thread">
                {messages.map((m) => (
                  <div key={m.id} className={`thread__msg thread__msg--${m.sender_role === 'staff' ? 'mine' : 'theirs'}`}>
                    <span className="thread__who">{m.sender_name || m.sender_role}</span>
                    <div className="thread__bubble">{m.content}</div>
                  </div>
                ))}
              </div>

              {selected.status === 'open' ? (
                <>
                  <form className="thread-card__reply" onSubmit={sendReply}>
                    <input
                      className="input"
                      placeholder="Reply to the patient…"
                      value={reply}
                      onChange={(e) => setReply(e.target.value)}
                      disabled={busy}
                    />
                    <button className="icon-btn icon-btn--accent" type="submit" disabled={busy || !reply.trim()} aria-label="Send reply">
                      <Send size={15} />
                    </button>
                  </form>
                  <div className="thread-card__resolve">
                    <input
                      className="input"
                      placeholder="Resolution note (optional)"
                      value={note}
                      onChange={(e) => setNote(e.target.value)}
                    />
                    <button className="btn btn--ghost" style={{ width: 'auto' }} onClick={resolve} disabled={busy}>
                      <CheckCircle2 size={14} /> Resolve
                    </button>
                  </div>
                </>
              ) : (
                <p className="field__hint">
                  Resolved{selected.handler_name ? ` by ${selected.handler_name}` : ''}
                  {selected.resolution_note ? ` — ${selected.resolution_note}` : ''}
                </p>
              )}
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
