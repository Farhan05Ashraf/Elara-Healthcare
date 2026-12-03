import { useCallback, useEffect, useMemo, useState } from 'react';
import { AlertCircle, MessageSquare, Search } from 'lucide-react';
import { useAuth } from '../auth/AuthContext';
import { listPatients, listPrescriptions, ApiError } from '../api';
import { formatDateTime } from '../format';
import PrescriptionList from './PrescriptionList';
import PrescriptionForm from './PrescriptionForm';

// Patients seen through bookings. A doctor sees their own patients and can write
// prescriptions; nurses see everyone (read-only).
export default function PatientsPanel({ onMessage }) {
  const { token, user } = useAuth();
  const canPrescribe = user?.role === 'doctor';

  const [patients, setPatients] = useState(null);
  const [query, setQuery] = useState('');
  const [selectedEmail, setSelectedEmail] = useState(null);
  const [prescriptions, setPrescriptions] = useState(null);
  const [error, setError] = useState('');

  useEffect(() => {
    listPatients(token)
      .then(setPatients)
      .catch((err) => setError(err instanceof ApiError ? err.message : 'Could not load patients.'));
  }, [token]);

  const selected = patients?.find((p) => p.email === selectedEmail) || null;

  const loadPrescriptions = useCallback(async () => {
    if (!selectedEmail) return;
    try {
      setPrescriptions(await listPrescriptions(token, selectedEmail));
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Could not load prescriptions.');
    }
  }, [token, selectedEmail]);

  useEffect(() => {
    setPrescriptions(null);
    loadPrescriptions();
  }, [loadPrescriptions]);

  const visible = useMemo(() => {
    const q = query.trim().toLowerCase();
    if (!patients) return [];
    return q ? patients.filter((p) => p.name.toLowerCase().includes(q) || p.email.includes(q)) : patients;
  }, [patients, query]);

  return (
    <div>
      {error && (
        <div className="banner banner--error" role="alert">
          <AlertCircle size={16} style={{ flex: 'none', marginTop: 1 }} />
          <span>{error}</span>
        </div>
      )}

      <div className="split">
        <div className="split__list">
          <div className="search-box">
            <Search size={14} />
            <input
              className="input"
              placeholder="Search patients"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              aria-label="Search patients"
            />
          </div>
          {patients === null && !error ? (
            <div className="admin-empty">Loading…</div>
          ) : visible.length === 0 ? (
            <div className="admin-empty">No patients yet. They appear here after they book.</div>
          ) : (
            visible.map((p) => (
              <button
                key={p.email}
                className="list-item"
                data-active={p.email === selectedEmail}
                onClick={() => setSelectedEmail(p.email)}
              >
                <span className="list-item__title">{p.name}</span>
                <span className="list-item__snippet">{p.email}</span>
                <span className="list-item__meta">
                  {p.bookings} appointment{p.bookings === 1 ? '' : 's'}
                  {p.last_booking_at ? ` · last ${formatDateTime(p.last_booking_at).date}` : ''}
                </span>
              </button>
            ))
          )}
        </div>

        <div className="split__detail">
          {!selected ? (
            <div className="admin-empty">Select a patient to see their prescriptions.</div>
          ) : (
            <div className="detail-stack">
              <div className="thread-card__head">
                <div>
                  <strong>{selected.name}</strong>
                  <div className="list-item__meta">{selected.email}</div>
                </div>
                {onMessage && selected.user_id && (
                  <button className="btn btn--ghost" style={{ width: 'auto' }} onClick={() => onMessage(selected.user_id)}>
                    <MessageSquare size={14} /> Message
                  </button>
                )}
              </div>
              {onMessage && !selected.user_id && (
                <p className="field__hint">This patient doesn't have an account yet, so they can't receive messages.</p>
              )}

              {canPrescribe && <PrescriptionForm patient={selected} onCreated={loadPrescriptions} />}

              <h4 className="card__title" style={{ marginTop: 8 }}>Prescription history</h4>
              {prescriptions === null ? (
                <div className="admin-empty">Loading…</div>
              ) : (
                <PrescriptionList items={prescriptions} emptyText="No prescriptions on record for this patient." />
              )}
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
