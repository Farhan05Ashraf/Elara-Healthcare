import { useCallback, useEffect, useMemo, useState } from 'react';
import { AlertCircle, BellRing, CalendarClock, Ban } from 'lucide-react';
import { useAuth } from '../auth/AuthContext';
import { myBookings, cancelBooking, rescheduleBooking, ApiError } from '../api';
import { formatDateTime, STATUS_LABEL } from '../format';
import SlotPicker from './SlotPicker';

const STATUS_STYLE = {
  pending: { fg: 'var(--pending)', bg: 'var(--pending-wash)' },
  accepted: { fg: 'var(--success)', bg: 'var(--success-wash)' },
  rejected: { fg: 'var(--danger)', bg: 'var(--danger-wash)' },
  cancelled: { fg: 'var(--muted)', bg: 'var(--surface-alt)' },
};

export default function MyAppointments() {
  const { token } = useAuth();
  const [bookings, setBookings] = useState(null);
  const [error, setError] = useState('');
  const [busyId, setBusyId] = useState(null);
  const [movingId, setMovingId] = useState(null);
  const [newSlot, setNewSlot] = useState(null);

  const load = useCallback(async () => {
    try {
      setBookings(await myBookings(token));
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Could not load your appointments.');
    }
  }, [token]);

  useEffect(() => {
    load();
  }, [load]);

  const { upcoming, history } = useMemo(() => {
    const now = Date.now();
    const rows = bookings || [];
    const isUpcoming = (b) =>
      (b.status === 'pending' || b.status === 'accepted') && new Date(b.start_time).getTime() > now;
    return {
      upcoming: rows.filter(isUpcoming).sort((a, b) => new Date(a.start_time) - new Date(b.start_time)),
      history: rows.filter((b) => !isUpcoming(b)),
    };
  }, [bookings]);

  const replace = (updated) => setBookings((rows) => rows.map((b) => (b.id === updated.id ? updated : b)));

  const cancel = async (booking) => {
    if (!window.confirm('Cancel this appointment?')) return;
    setBusyId(booking.id);
    setError('');
    try {
      replace(await cancelBooking(booking.id, { token }));
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Could not cancel the appointment.');
    } finally {
      setBusyId(null);
    }
  };

  const confirmMove = async (booking) => {
    if (!newSlot) return;
    setBusyId(booking.id);
    setError('');
    try {
      replace(await rescheduleBooking(booking.id, { start: newSlot.start_time, end: newSlot.end_time, token }));
      setMovingId(null);
      setNewSlot(null);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Could not reschedule the appointment.');
      setNewSlot(null);
    } finally {
      setBusyId(null);
    }
  };

  const renderRow = (b, withActions) => {
    const { date, time } = formatDateTime(b.start_time);
    const style = STATUS_STYLE[b.status] || STATUS_STYLE.pending;
    const moving = movingId === b.id;
    return (
      <div key={b.id} className="card appt">
        <div className="appt__row">
          <div className="admin-row__main">
            <div className="admin-row__top">
              <span className="admin-row__name">{b.doctor_name || 'Clinic appointment'}</span>
              <span className="admin-row__status" style={{ color: style.fg, background: style.bg }}>
                {STATUS_LABEL[b.status] || b.status}
              </span>
            </div>
            <p className="admin-row__reason" style={{ whiteSpace: 'normal' }}>{b.reason}</p>
            <div className="admin-row__meta">
              <span>{date} · {time}</span>
              <span className="admin-row__id">{b.id.slice(0, 8)}…</span>
            </div>
          </div>
          {withActions && (
            <div className="appt__actions">
              {b.doctor_id && (
                <button
                  className="btn btn--ghost"
                  style={{ width: 'auto' }}
                  disabled={busyId === b.id}
                  onClick={() => {
                    setMovingId(moving ? null : b.id);
                    setNewSlot(null);
                  }}
                >
                  <CalendarClock size={14} /> Reschedule
                </button>
              )}
              <button className="btn btn--ghost" style={{ width: 'auto' }} disabled={busyId === b.id} onClick={() => cancel(b)}>
                <Ban size={14} /> Cancel
              </button>
            </div>
          )}
        </div>

        {moving && (
          <div className="appt__move">
            <span className="field__label">Pick a new time with {b.doctor_name}</span>
            <SlotPicker doctorId={b.doctor_id} value={newSlot} onChange={setNewSlot} />
            <button
              className="btn btn--accent"
              style={{ width: 'auto', marginTop: 12 }}
              disabled={!newSlot || busyId === b.id}
              onClick={() => confirmMove(b)}
            >
              Confirm new time
            </button>
            <p className="field__hint">Your doctor will need to confirm the new time again.</p>
          </div>
        )}
      </div>
    );
  };

  return (
    <div>
      <div className="banner" style={{ background: 'var(--accent-wash)', color: 'var(--accent-deep)' }}>
        <BellRing size={16} style={{ flex: 'none', marginTop: 1 }} />
        <span>We email you a reminder about 24 hours before a confirmed appointment.</span>
      </div>

      {error && (
        <div className="banner banner--error" role="alert">
          <AlertCircle size={16} style={{ flex: 'none', marginTop: 1 }} />
          <span>{error}</span>
        </div>
      )}

      {bookings === null && !error ? (
        <div className="admin-empty">Loading…</div>
      ) : (
        <>
          <h4 className="card__title">Upcoming</h4>
          {upcoming.length === 0 ? (
            <div className="admin-empty">Nothing coming up. Use the Assistant or Book tab to make an appointment.</div>
          ) : (
            <div className="admin-list">{upcoming.map((b) => renderRow(b, true))}</div>
          )}

          {history.length > 0 && (
            <>
              <h4 className="card__title" style={{ marginTop: 28 }}>Past and cancelled</h4>
              <div className="admin-list">{history.map((b) => renderRow(b, false))}</div>
            </>
          )}
        </>
      )}
    </div>
  );
}
