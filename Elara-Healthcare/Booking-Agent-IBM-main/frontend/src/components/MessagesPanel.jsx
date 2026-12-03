import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { AlertCircle, Send } from 'lucide-react';
import { useAuth } from '../auth/AuthContext';
import { messageThreads, messageThread, sendMessage, myDoctors, listPatients, ApiError } from '../api';
import { formatDateTime } from '../format';

const THREADS_POLL_MS = 10000;
const THREAD_POLL_MS = 5000;

// Direct messages between a patient and their doctors. Human to human: the AI
// assistant is not part of this conversation.
export default function MessagesPanel({ initialUserId = null }) {
  const { token, user } = useAuth();
  const isPatient = user?.role === 'patient';

  const [threads, setThreads] = useState([]);
  const [partners, setPartners] = useState([]); // people you may start a conversation with
  const [activeId, setActiveId] = useState(initialUserId);
  const [messages, setMessages] = useState([]);
  const [input, setInput] = useState('');
  const [sending, setSending] = useState(false);
  const [error, setError] = useState('');
  const listRef = useRef(null);

  const loadThreads = useCallback(async () => {
    try {
      setThreads(await messageThreads(token));
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Could not load messages.');
    }
  }, [token]);

  useEffect(() => {
    loadThreads();
    const timer = setInterval(loadThreads, THREADS_POLL_MS);
    return () => clearInterval(timer);
  }, [loadThreads]);

  useEffect(() => {
    let cancelled = false;
    const loadPartners = async () => {
      try {
        const rows = isPatient
          ? (await myDoctors(token)).map((d) => ({ user_id: d.user_id, name: d.name, sub: d.specialty }))
          : (await listPatients(token))
              .filter((p) => p.user_id)
              .map((p) => ({ user_id: p.user_id, name: p.name, sub: p.email }));
        if (!cancelled) setPartners(rows);
      } catch {
        // partners are a convenience; threads still work without them
      }
    };
    loadPartners();
    return () => {
      cancelled = true;
    };
  }, [token, isPatient]);

  useEffect(() => {
    if (!activeId) {
      setMessages([]);
      return undefined;
    }
    let cancelled = false;
    const load = async () => {
      try {
        const rows = await messageThread(token, activeId);
        if (!cancelled) setMessages(rows);
      } catch {
        // retried on the next poll
      }
    };
    load();
    const timer = setInterval(load, THREAD_POLL_MS);
    return () => {
      cancelled = true;
      clearInterval(timer);
    };
  }, [token, activeId]);

  useEffect(() => {
    if (listRef.current) listRef.current.scrollTop = listRef.current.scrollHeight;
  }, [messages]);

  const entries = useMemo(() => {
    const byId = new Map();
    for (const t of threads) {
      byId.set(t.user_id, { user_id: t.user_id, name: t.name, snippet: t.last_message, unread: t.unread, at: t.last_at });
    }
    for (const p of partners) {
      if (!byId.has(p.user_id)) byId.set(p.user_id, { user_id: p.user_id, name: p.name, snippet: p.sub, unread: 0, at: null });
    }
    if (activeId && !byId.has(activeId)) {
      byId.set(activeId, { user_id: activeId, name: 'New conversation', snippet: '', unread: 0, at: null });
    }
    return [...byId.values()].sort((a, b) => (b.at || '').localeCompare(a.at || ''));
  }, [threads, partners, activeId]);

  const active = entries.find((e) => e.user_id === activeId) || null;

  const send = async (e) => {
    e.preventDefault();
    const text = input.trim();
    if (!text || !activeId || sending) return;
    setSending(true);
    setError('');
    try {
      await sendMessage(token, activeId, text);
      setInput('');
      setMessages(await messageThread(token, activeId));
      loadThreads();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Could not send the message.');
    } finally {
      setSending(false);
    }
  };

  return (
    <div>
      <p className="field__hint" style={{ marginBottom: 14 }}>
        {isPatient
          ? 'Message a doctor you have an appointment or prescription with. Replies come from your doctor — the AI assistant is not part of this chat.'
          : 'Message patients you have seen. Patients need an account to receive messages.'}
      </p>

      {error && (
        <div className="banner banner--error" role="alert">
          <AlertCircle size={16} style={{ flex: 'none', marginTop: 1 }} />
          <span>{error}</span>
        </div>
      )}

      <div className="split">
        <div className="split__list">
          {entries.length === 0 ? (
            <div className="admin-empty">
              {isPatient
                ? 'No doctors to message yet. Book an appointment first.'
                : 'No patients with an account to message yet.'}
            </div>
          ) : (
            entries.map((entry) => (
              <button
                key={entry.user_id}
                className="list-item"
                data-active={entry.user_id === activeId}
                onClick={() => setActiveId(entry.user_id)}
              >
                <span className="list-item__top">
                  <span className="list-item__title">{entry.name}</span>
                  {entry.unread > 0 && <b className="tabs__badge">{entry.unread}</b>}
                </span>
                {entry.snippet && <span className="list-item__snippet">{entry.snippet}</span>}
              </button>
            ))
          )}
        </div>

        <div className="split__detail">
          {!active ? (
            <div className="admin-empty">Select a conversation.</div>
          ) : (
            <div className="card thread-card">
              <div className="thread-card__head">
                <strong>{active.name}</strong>
              </div>
              <div className="thread" ref={listRef}>
                {messages.length === 0 && <p className="field__hint">No messages yet — say hello.</p>}
                {messages.map((m) => {
                  const mine = m.sender_id === user.id;
                  const { date, time } = formatDateTime(m.created_at);
                  return (
                    <div key={m.id} className={`thread__msg thread__msg--${mine ? 'mine' : 'theirs'}`}>
                      <div className="thread__bubble">{m.content}</div>
                      <span className="thread__who">{date} · {time}</span>
                    </div>
                  );
                })}
              </div>
              <form className="thread-card__reply" onSubmit={send}>
                <input
                  className="input"
                  placeholder="Write a message…"
                  value={input}
                  onChange={(e) => setInput(e.target.value)}
                  disabled={sending}
                  maxLength={2000}
                />
                <button className="icon-btn icon-btn--accent" type="submit" disabled={sending || !input.trim()} aria-label="Send message">
                  <Send size={15} />
                </button>
              </form>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
