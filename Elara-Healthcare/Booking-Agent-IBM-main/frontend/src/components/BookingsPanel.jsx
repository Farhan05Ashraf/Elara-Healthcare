import { useCallback, useEffect, useMemo, useState } from 'react';
import { AnimatePresence } from 'framer-motion';
import { AlertCircle, BellRing, RefreshCw } from 'lucide-react';
import { useAuth } from '../auth/AuthContext';
import {
  listBookings,
  updateBookingStatus,
  deleteBooking,
  runReminders,
  ApiError,
} from '../api';
import BookingRow from './BookingRow';

const FILTERS = [
  { key: '', label: 'All' },
  { key: 'pending', label: 'Pending' },
  { key: 'accepted', label: 'Accepted' },
  { key: 'rejected', label: 'Rejected' },
  { key: 'cancelled', label: 'Cancelled' },
];

// Appointment list shared by admins, nurses (all bookings) and doctors (their own;
// the server already scopes the list). Only admins can hard-delete.
export default function BookingsPanel() {
  const { token, user } = useAuth();
  const canDelete = user?.role === 'admin';
  const [filter, setFilter] = useState('pending');
  const [bookings, setBookings] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');
  const [busyId, setBusyId] = useState(null);
  const [reminding, setReminding] = useState(false);

  const load = useCallback(async () => {
    setLoading(true);
    setError('');
    try {
      setBookings(await listBookings(token));
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Could not load bookings.');
    } finally {
      setLoading(false);
    }
  }, [token]);

  useEffect(() => {
    load();
  }, [load]);

  const counts = useMemo(() => {
    const base = { pending: 0, accepted: 0, rejected: 0, cancelled: 0 };
    for (const b of bookings) {
      if (base[b.status] !== undefined) base[b.status] += 1;
    }
    return { ...base, total: bookings.length };
  }, [bookings]);

  const visible = useMemo(
    () => (filter ? bookings.filter((b) => b.status === filter) : bookings),
    [bookings, filter]
  );

  const handleAction = async (bookingId, action) => {
    setBusyId(bookingId);
    setError('');
    setNotice('');
    try {
      if (action === 'delete') {
        if (!window.confirm('Delete this booking permanently?')) {
          return;
        }
        await deleteBooking(token, bookingId);
        setBookings((rows) => rows.filter((b) => b.id !== bookingId));
      } else {
        const updated = await updateBookingStatus(token, bookingId, action);
        setBookings((rows) => rows.map((b) => (b.id === bookingId ? updated : b)));
      }
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'That action failed.');
    } finally {
      setBusyId(null);
    }
  };

  const sendReminders = async () => {
    setReminding(true);
    setError('');
    setNotice('');
    try {
      const { processed } = await runReminders(token);
      setNotice(
        processed
          ? `Reminders sent for ${processed} upcoming appointment${processed === 1 ? '' : 's'}.`
          : 'No reminders are due right now. (They go out automatically for confirmed appointments in the next 24 hours.)'
      );
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Could not send reminders.');
    } finally {
      setReminding(false);
    }
  };

  return (
    <div>
      <div className="panel-toolbar">
        <button className="btn btn--ghost" style={{ width: 'auto' }} onClick={sendReminders} disabled={reminding}>
          <BellRing size={14} /> {reminding ? 'Sending…' : 'Send due reminders'}
        </button>
        <button className="icon-btn" title="Refresh" aria-label="Refresh" onClick={load} disabled={loading}>
          <RefreshCw size={15} className={loading ? 'spin-icon' : ''} />
        </button>
      </div>

      <div className="stat-grid">
        <div className="stat-card">
          <span className="stat-card__value">{counts.total}</span>
          <span className="stat-card__label">Total</span>
        </div>
        <div className="stat-card stat-card--pending">
          <span className="stat-card__value">{counts.pending}</span>
          <span className="stat-card__label">Pending</span>
        </div>
        <div className="stat-card stat-card--success">
          <span className="stat-card__value">{counts.accepted}</span>
          <span className="stat-card__label">Accepted</span>
        </div>
        <div className="stat-card stat-card--danger">
          <span className="stat-card__value">{counts.rejected}</span>
          <span className="stat-card__label">Rejected</span>
        </div>
        <div className="stat-card stat-card--muted">
          <span className="stat-card__value">{counts.cancelled}</span>
          <span className="stat-card__label">Cancelled</span>
        </div>
      </div>

      <div className="admin-filters">
        {FILTERS.map((f) => (
          <button
            key={f.key}
            className="filter-chip"
            data-active={filter === f.key}
            onClick={() => setFilter(f.key)}
          >
            {f.label}
            <span className="filter-chip__count">{f.key ? counts[f.key] : counts.total}</span>
          </button>
        ))}
      </div>

      {notice && (
        <div className="banner" style={{ background: 'var(--success-wash)', color: 'var(--success)' }}>
          <span>{notice}</span>
        </div>
      )}
      {error && (
        <div className="banner banner--error" role="alert">
          <AlertCircle size={16} style={{ flex: 'none', marginTop: 1 }} />
          <span>{error}</span>
        </div>
      )}

      {loading ? (
        <div className="admin-empty">Loading bookings…</div>
      ) : visible.length === 0 ? (
        <div className="admin-empty">No bookings here yet.</div>
      ) : (
        <div className="admin-list">
          <AnimatePresence initial={false}>
            {visible.map((b) => (
              <BookingRow
                key={b.id}
                booking={b}
                onAction={handleAction}
                busy={busyId === b.id}
                canDelete={canDelete}
              />
            ))}
          </AnimatePresence>
        </div>
      )}
    </div>
  );
}
