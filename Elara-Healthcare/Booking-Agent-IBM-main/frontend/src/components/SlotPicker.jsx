import { useEffect, useState } from 'react';
import { ChevronLeft, ChevronRight } from 'lucide-react';
import { getAvailability, ApiError } from '../api';
import { formatDateTime, shiftDate, todayInClinic } from '../format';

const MAX_DAYS_AHEAD = 90;

// Shows a doctor's free 30-minute slots for one day. `value` is the selected
// slot ({ start_time, end_time }) or null; the parent owns it.
export default function SlotPicker({ doctorId, value, onChange }) {
  const today = todayInClinic();
  const [date, setDate] = useState(today);
  const [slots, setSlots] = useState([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');

  useEffect(() => {
    if (!doctorId) {
      setSlots([]);
      return undefined;
    }
    let cancelled = false;
    setLoading(true);
    setError('');
    getAvailability(doctorId, date)
      .then((rows) => {
        if (!cancelled) setSlots(rows);
      })
      .catch((err) => {
        if (!cancelled) {
          setSlots([]);
          setError(err instanceof ApiError ? err.message : 'Could not load available times.');
        }
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [doctorId, date]);

  const changeDate = (next) => {
    if (!next || next < today) return;
    setDate(next);
    onChange(null);
  };

  const { date: prettyDate } = formatDateTime(`${date}T12:00:00Z`);

  return (
    <div className="slot-picker">
      <div className="slot-picker__nav">
        <button
          type="button"
          className="icon-btn"
          aria-label="Previous day"
          disabled={date <= today}
          onClick={() => changeDate(shiftDate(date, -1))}
        >
          <ChevronLeft size={15} />
        </button>
        <input
          type="date"
          className="input slot-picker__date"
          value={date}
          min={today}
          max={shiftDate(today, MAX_DAYS_AHEAD)}
          onChange={(e) => changeDate(e.target.value)}
        />
        <button
          type="button"
          className="icon-btn"
          aria-label="Next day"
          disabled={date >= shiftDate(today, MAX_DAYS_AHEAD)}
          onClick={() => changeDate(shiftDate(date, 1))}
        >
          <ChevronRight size={15} />
        </button>
      </div>

      {!doctorId ? (
        <p className="field__hint">Choose a doctor to see their free times.</p>
      ) : loading ? (
        <p className="field__hint">Loading times for {prettyDate}…</p>
      ) : error ? (
        <p className="field__error">{error}</p>
      ) : slots.length === 0 ? (
        <p className="field__hint">
          No free times on {prettyDate} — the doctor may be off, fully booked, or the day has passed.
          Try another day.
        </p>
      ) : (
        <div className="slot-grid" role="listbox" aria-label={`Free times on ${prettyDate}`}>
          {slots.map((slot) => {
            const selected = value?.start_time === slot.start_time;
            return (
              <button
                key={slot.start_time}
                type="button"
                role="option"
                aria-selected={selected}
                className="slot"
                data-active={selected}
                onClick={() => onChange(slot)}
              >
                {formatDateTime(slot.start_time).time}
              </button>
            );
          })}
        </div>
      )}
    </div>
  );
}
