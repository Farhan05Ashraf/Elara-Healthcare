import { useEffect, useState } from 'react';
import { motion } from 'framer-motion';
import { AlertCircle, ArrowRight } from 'lucide-react';
import { createBooking, listDoctors, ApiError } from '../api';
import { useAuth } from '../auth/AuthContext';
import { formatDateTime } from '../format';
import SlotPicker from './SlotPicker';

export default function BookingForm({ onBooked }) {
  const { token, user } = useAuth();
  const isPatient = user?.role === 'patient';

  const [doctors, setDoctors] = useState([]);
  const [doctorId, setDoctorId] = useState('');
  const [slot, setSlot] = useState(null);
  const [form, setForm] = useState({
    customer_name: isPatient ? user.name || '' : '',
    customer_email: isPatient ? user.email : '',
    customer_phone: '',
    reason: '',
  });
  const [error, setError] = useState('');
  const [submitting, setSubmitting] = useState(false);

  useEffect(() => {
    listDoctors()
      .then(setDoctors)
      .catch((err) => setError(err instanceof ApiError ? err.message : 'Could not load doctors.'));
  }, []);

  const update = (key) => (e) => setForm((f) => ({ ...f, [key]: e.target.value }));

  const chooseDoctor = (e) => {
    setDoctorId(e.target.value);
    setSlot(null);
  };

  const handleSubmit = async (e) => {
    e.preventDefault();
    setError('');
    if (!doctorId) {
      setError('Please choose a doctor.');
      return;
    }
    if (!slot) {
      setError('Please pick a time slot.');
      return;
    }

    setSubmitting(true);
    try {
      const booking = await createBooking(
        {
          customer_name: form.customer_name.trim(),
          customer_email: form.customer_email.trim(),
          customer_phone: form.customer_phone.trim() || undefined,
          reason: form.reason.trim(),
          doctor_id: doctorId,
          start_time: slot.start_time,
          end_time: slot.end_time,
        },
        token
      );
      onBooked(booking);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Something went wrong. Please try again.');
      setSlot(null);
    } finally {
      setSubmitting(false);
    }
  };

  const selectedDoctor = doctors.find((d) => d.id === doctorId);

  return (
    <motion.form
      className="card"
      onSubmit={handleSubmit}
      initial={{ opacity: 0, y: 10 }}
      animate={{ opacity: 1, y: 0 }}
      transition={{ duration: 0.4 }}
    >
      {error && (
        <div className="banner banner--error" role="alert">
          <AlertCircle size={16} style={{ flex: 'none', marginTop: 1 }} />
          <span>{error}</span>
        </div>
      )}

      <div className="field">
        <label className="field__label" htmlFor="doctor">
          Doctor
        </label>
        <select id="doctor" className="input" value={doctorId} onChange={chooseDoctor} required>
          <option value="">Select a doctor…</option>
          {doctors.map((d) => (
            <option key={d.id} value={d.id}>
              {d.name} — {d.specialty}
            </option>
          ))}
        </select>
      </div>

      <div className="field">
        <span className="field__label">Date and time</span>
        <SlotPicker doctorId={doctorId} value={slot} onChange={setSlot} />
        {slot && (
          <p className="field__hint" style={{ color: 'var(--success)', fontWeight: 600 }}>
            Selected: {formatDateTime(slot.start_time).date} · {formatDateTime(slot.start_time).time}
            {selectedDoctor ? ` with ${selectedDoctor.name}` : ''}
          </p>
        )}
      </div>

      <div className="field">
        <label className="field__label" htmlFor="customer_name">
          Full name
        </label>
        <input
          id="customer_name"
          className="input"
          placeholder="Jordan Lee"
          value={form.customer_name}
          onChange={update('customer_name')}
          required
        />
      </div>

      <div className="field field__row">
        <div>
          <label className="field__label" htmlFor="customer_email">
            Email
          </label>
          <input
            id="customer_email"
            type="email"
            className="input"
            placeholder="jordan@email.com"
            value={form.customer_email}
            onChange={update('customer_email')}
            required
          />
        </div>
        <div>
          <label className="field__label" htmlFor="customer_phone">
            Phone <span style={{ color: 'var(--muted)', fontWeight: 400 }}>(optional)</span>
          </label>
          <input
            id="customer_phone"
            type="tel"
            className="input"
            placeholder="+91 98765 43210"
            value={form.customer_phone}
            onChange={update('customer_phone')}
          />
        </div>
      </div>

      <div className="field">
        <label className="field__label" htmlFor="reason">
          Reason for visit
        </label>
        <textarea
          id="reason"
          className="textarea"
          placeholder="Briefly tell us what this appointment is for"
          value={form.reason}
          onChange={update('reason')}
          required
        />
      </div>

      <div className="field" style={{ marginTop: 22 }}>
        <button className="btn btn--accent" type="submit" disabled={submitting}>
          {submitting ? (
            <>
              <span className="spinner" /> Reserving…
            </>
          ) : (
            <>
              Reserve this slot <ArrowRight size={15} />
            </>
          )}
        </button>
        <p className="field__hint" style={{ textAlign: 'center', marginTop: 10 }}>
          You'll get a confirmation ID to track your appointment's status.
        </p>
      </div>
    </motion.form>
  );
}
