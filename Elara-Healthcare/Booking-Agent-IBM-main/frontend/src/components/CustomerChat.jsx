import { useEffect, useRef, useState } from 'react';
import { motion } from 'framer-motion';
import { Send, CheckCircle2, ShieldAlert, Pill } from 'lucide-react';
import {
  sendChat,
  getEscalationThread,
  sendEscalationMessage,
  ApiError,
} from '../api';
import { useAuth } from '../auth/AuthContext';
import { BUSINESS_NAME } from './Header';
import PrescriptionList from './PrescriptionList';
import RichText from './RichText';
import TicketStub from './TicketStub';

function greetingFor(user) {
  const first = user?.role === 'patient' && user.name ? user.name.split(' ')[0] : null;
  return {
    role: 'assistant',
    content: first
      ? `Hi ${first}! I'm the assistant for ${BUSINESS_NAME}. I can book, cancel or reschedule appointments, check doctors' availability, and read back what your doctor prescribed. What do you need?`
      : `Hi! I'm the assistant for ${BUSINESS_NAME}. I can help you book, cancel or reschedule an appointment, or check when a doctor is free. What can I help you with today?`,
  };
}

export default function CustomerChat() {
  const { token, user } = useAuth();
  const [messages, setMessages] = useState(() => [greetingFor(user)]);
  const [input, setInput] = useState('');
  const [sending, setSending] = useState(false);
  const [error, setError] = useState('');

  // Emergency / pregnancy hand-off: the AI stops and a doctor or nurse takes over.
  const [handoff, setHandoff] = useState(null); // { id, category }
  const [locked, setLocked] = useState(false); // override fired but we have no case id
  const [thread, setThread] = useState(null);

  const listRef = useRef(null);
  const resolved = thread?.status === 'resolved';

  useEffect(() => {
    if (listRef.current) {
      listRef.current.scrollTop = listRef.current.scrollHeight;
    }
  }, [messages, thread, sending]);

  useEffect(() => {
    if (!handoff || resolved) return undefined;
    let cancelled = false;
    const load = async () => {
      try {
        const next = await getEscalationThread(handoff.id);
        if (!cancelled) setThread(next);
      } catch {
        // keep the last known thread; the next poll will retry
      }
    };
    load();
    const timer = setInterval(load, 4000);
    return () => {
      cancelled = true;
      clearInterval(timer);
    };
  }, [handoff, resolved]);

  const reset = () => {
    setMessages([greetingFor(user)]);
    setHandoff(null);
    setLocked(false);
    setThread(null);
    setError('');
  };

  const send = async (e) => {
    e.preventDefault();
    const text = input.trim();
    if (!text || sending) return;
    setError('');
    setInput('');
    setSending(true);

    try {
      if (handoff) {
        await sendEscalationMessage(handoff.id, text);
        setThread(await getEscalationThread(handoff.id));
        return;
      }

      const next = [...messages, { role: 'user', content: text }];
      setMessages(next);
      const res = await sendChat(
        next.map(({ role, content }) => ({ role, content })),
        token
      );
      setMessages((m) => [
        ...m,
        {
          role: 'assistant',
          content: res.reply,
          booking: res.booking || null,
          prescriptions: res.prescriptions || null,
        },
      ]);
      if (res.escalated) {
        if (res.escalation_id) {
          setHandoff({ id: res.escalation_id, category: res.escalation_category });
        } else {
          setLocked(true);
        }
      }
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Something went wrong. Please try again.');
    } finally {
      setSending(false);
    }
  };

  const staffNames = thread?.handler_name ? thread.handler_name : 'A doctor or nurse';
  const inputDisabled = sending || locked || resolved;

  return (
    <motion.div
      className="chat-panel"
      initial={{ opacity: 0, y: 10 }}
      animate={{ opacity: 1, y: 0 }}
      transition={{ duration: 0.4 }}
    >
      <div className="chat-panel__list" ref={listRef}>
        {messages.map((m, i) => (
          <div key={i} className={`chat-msg chat-msg--${m.role}`}>
            <div className="chat-bubble">
              <RichText text={m.content} />
            </div>
            {m.prescriptions && (
              <div className="chat-msg__ticket">
                <div className="chat-msg__ticket-flag" style={{ color: 'var(--accent-deep)' }}>
                  <Pill size={14} />
                  Exactly as written by your doctor — if the chat above differs, trust this
                </div>
                <PrescriptionList items={m.prescriptions} />
              </div>
            )}
            {m.booking && (
              <div className="chat-msg__ticket">
                <div className="chat-msg__ticket-flag">
                  <CheckCircle2 size={14} />
                  Booking confirmed — pending review
                </div>
                <TicketStub booking={m.booking} />
              </div>
            )}
          </div>
        ))}

        {handoff && (
          <>
            <div className="chat-handoff" role="status">
              <ShieldAlert size={15} />
              <span>
                The automated assistant has stopped. {resolved ? `${staffNames} has closed this case.` : `${staffNames} will reply here.`}
              </span>
            </div>
            {(thread?.messages || []).slice(1).map((m) => (
              <div
                key={m.id}
                className={`chat-msg chat-msg--${m.sender_role === 'patient' ? 'user' : 'assistant'}`}
              >
                {m.sender_role === 'staff' && <span className="chat-msg__who">{m.sender_name}</span>}
                <div className="chat-bubble">{m.content}</div>
              </div>
            ))}
            {!resolved && !(thread?.messages || []).some((m) => m.sender_role === 'staff') && (
              <p className="field__hint" style={{ textAlign: 'center' }}>
                Waiting for a doctor or nurse — you don't need to do anything. If you're in immediate
                danger, call emergency services now.
              </p>
            )}
          </>
        )}

        {sending && !handoff && (
          <div className="chat-msg chat-msg--assistant">
            <div className="chat-bubble chat-bubble--typing">
              <span /><span /><span />
            </div>
          </div>
        )}
      </div>

      {error && (
        <div className="banner banner--error" style={{ margin: '0 20px 12px' }} role="alert">
          {error}
        </div>
      )}

      {locked || resolved ? (
        <div className="chat-panel__input" style={{ justifyContent: 'space-between', alignItems: 'center' }}>
          <span className="field__hint" style={{ margin: 0 }}>
            {resolved ? 'This case is closed.' : 'Automated help is paused for this conversation.'}
          </span>
          <button className="btn btn--ghost" style={{ width: 'auto' }} onClick={reset}>
            Start a new chat
          </button>
        </div>
      ) : (
        <form className="chat-panel__input" onSubmit={send}>
          <input
            className="input"
            placeholder={handoff ? 'Message the doctor or nurse…' : 'Type a message…'}
            value={input}
            onChange={(e) => setInput(e.target.value)}
            disabled={inputDisabled}
            autoFocus
          />
          <button
            className="icon-btn icon-btn--accent"
            type="submit"
            disabled={inputDisabled || !input.trim()}
            aria-label="Send"
          >
            <Send size={16} />
          </button>
        </form>
      )}
    </motion.div>
  );
}
