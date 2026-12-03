import { useEffect, useRef, useState } from 'react';
import { AnimatePresence, motion } from 'framer-motion';
import { Sparkles, X, Send } from 'lucide-react';
import { useAuth } from '../auth/AuthContext';
import { agentQuery, ApiError } from '../api';

const GREETING = {
  role: 'assistant',
  text:
    'Hi! I can book, cancel or reschedule, check a doctor\'s availability, match symptoms to conditions in the reference database, list the medicines on file for a condition, and look up a patient\'s prescriptions. Try "fever, dry cough and body ache — which conditions match?"',
};

// Renders the structured data behind a reply. All of it comes straight from the
// database; the model only chose which lookup to run.
function ResultView({ result }) {
  if (!result) return null;

  if (result.matches?.length) {
    return (
      <ul className="agent-list">
        {result.matches.map((m) => (
          <li key={m.name}>
            <strong>
              {m.urgent && <em className="agent-urgent">URGENT </em>}
              {m.name}
            </strong>
            <span> — {m.matched_symptoms.join(', ')}</span>
            {m.care_note && <div className="agent-note">{m.care_note}</div>}
          </li>
        ))}
      </ul>
    );
  }

  if (result.medicines?.length) {
    return (
      <ul className="agent-list">
        {result.medicines.map((m) => (
          <li key={m.name}>
            <strong>{m.name}</strong>
            {m.drug_class && <span> — {m.drug_class}</span>}
            {m.requires_prescription && <em className="agent-rx"> Rx</em>}
            {m.general_instructions && <div className="agent-note">{m.general_instructions}</div>}
          </li>
        ))}
      </ul>
    );
  }

  if (result.prescriptions?.length) {
    return (
      <ul className="agent-list">
        {result.prescriptions.map((p, i) => (
          <li key={i}>
            <strong>{p.medicine}</strong> — {p.dosage}, {p.timing}
            <div className="agent-note">
              {p.diagnosis} · {p.prescribed_by} · {p.prescribed_on}
              {p.duration ? ` · ${p.duration}` : ''}
            </div>
          </li>
        ))}
      </ul>
    );
  }

  if (result.bookings?.length) {
    return (
      <ul className="agent-list">
        {result.bookings.map((b) => (
          <li key={b.id}>
            <strong>{b.patient}</strong> — {b.when} ({b.status})
            <div className="agent-note">ID: {b.id.slice(0, 8)}…</div>
          </li>
        ))}
      </ul>
    );
  }

  if (result.booking_id) {
    return <div className="agent-bubble__meta">ID: {result.booking_id.slice(0, 8)}…</div>;
  }
  return null;
}

export default function AgentChat() {
  const { token } = useAuth();
  const [open, setOpen] = useState(false);
  const [messages, setMessages] = useState([GREETING]);
  const [input, setInput] = useState('');
  const [sending, setSending] = useState(false);
  const listRef = useRef(null);

  useEffect(() => {
    if (listRef.current) {
      listRef.current.scrollTop = listRef.current.scrollHeight;
    }
  }, [messages, open]);

  const send = async (e) => {
    e.preventDefault();
    const text = input.trim();
    if (!text || sending) return;
    setInput('');
    setMessages((m) => [...m, { role: 'user', text }]);
    setSending(true);
    try {
      const res = await agentQuery(token, text);
      setMessages((m) => [
        ...m,
        { role: 'assistant', text: res.message || 'Done.', result: res.result, intent: res.intent },
      ]);
    } catch (err) {
      setMessages((m) => [
        ...m,
        {
          role: 'assistant',
          text: err instanceof ApiError ? err.message : 'Something went wrong reaching the agent.',
          error: true,
        },
      ]);
    } finally {
      setSending(false);
    }
  };

  return (
    <>
      <motion.button
        className="agent-fab"
        onClick={() => setOpen((o) => !o)}
        whileTap={{ scale: 0.94 }}
        aria-label="Open AI assistant"
      >
        {open ? <X size={20} /> : <Sparkles size={20} />}
      </motion.button>

      <AnimatePresence>
        {open && (
          <motion.div
            className="agent-panel"
            initial={{ opacity: 0, y: 16, scale: 0.97 }}
            animate={{ opacity: 1, y: 0, scale: 1 }}
            exit={{ opacity: 0, y: 12, scale: 0.97 }}
            transition={{ duration: 0.22, ease: [0.22, 1, 0.36, 1] }}
          >
            <div className="agent-panel__header">
              <Sparkles size={14} style={{ color: 'var(--accent-deep)' }} />
              <span>Clinic assistant</span>
            </div>

            <div className="agent-panel__list" ref={listRef}>
              {messages.map((m, i) => (
                <div key={i} className={`agent-msg agent-msg--${m.role}`}>
                  <div className={`agent-bubble ${m.error ? 'agent-bubble--error' : ''}`}>
                    {m.text}
                    <ResultView result={m.result} />
                  </div>
                </div>
              ))}
              {sending && (
                <div className="agent-msg agent-msg--assistant">
                  <div className="agent-bubble agent-bubble--typing">
                    <span /><span /><span />
                  </div>
                </div>
              )}
            </div>

            <form className="agent-panel__input" onSubmit={send}>
              <input
                className="input"
                placeholder="Symptoms, a condition, a patient, a booking…"
                value={input}
                onChange={(e) => setInput(e.target.value)}
                disabled={sending}
                maxLength={1000}
              />
              <button className="icon-btn icon-btn--accent" type="submit" disabled={sending || !input.trim()} aria-label="Send">
                <Send size={15} />
              </button>
            </form>
          </motion.div>
        )}
      </AnimatePresence>
    </>
  );
}
