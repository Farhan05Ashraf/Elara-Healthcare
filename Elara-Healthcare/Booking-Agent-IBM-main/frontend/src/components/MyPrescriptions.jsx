import { useEffect, useState } from 'react';
import { AlertCircle, Info } from 'lucide-react';
import { useAuth } from '../auth/AuthContext';
import { myPrescriptions, ApiError } from '../api';
import PrescriptionList from './PrescriptionList';

export default function MyPrescriptions() {
  const { token } = useAuth();
  const [items, setItems] = useState(null);
  const [error, setError] = useState('');

  useEffect(() => {
    myPrescriptions(token)
      .then(setItems)
      .catch((err) => setError(err instanceof ApiError ? err.message : 'Could not load prescriptions.'));
  }, [token]);

  return (
    <div>
      <div className="banner" style={{ background: 'var(--accent-wash)', color: 'var(--accent-deep)' }}>
        <Info size={16} style={{ flex: 'none', marginTop: 1 }} />
        <span>
          These were written by your doctor. The assistant can read them back to you, but it never
          prescribes or changes a dose — ask your doctor for that.
        </span>
      </div>

      {error && (
        <div className="banner banner--error" role="alert">
          <AlertCircle size={16} style={{ flex: 'none', marginTop: 1 }} />
          <span>{error}</span>
        </div>
      )}

      {items === null && !error ? (
        <div className="admin-empty">Loading…</div>
      ) : (
        <PrescriptionList
          items={items}
          emptyText="No prescriptions yet. After a visit, anything your doctor prescribes will appear here."
        />
      )}
    </div>
  );
}
