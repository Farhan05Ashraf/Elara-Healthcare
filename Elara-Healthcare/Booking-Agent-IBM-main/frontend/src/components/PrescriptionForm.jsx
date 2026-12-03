import { useState } from 'react';
import { AlertCircle, Plus, Trash2 } from 'lucide-react';
import { useAuth } from '../auth/AuthContext';
import { createPrescription, ApiError } from '../api';

const emptyLine = () => ({ medicine_name: '', dosage: '', timing: '', duration: '', instructions: '' });

// Doctors only. What is written here is exactly what the assistant will read
// back to the patient, so be explicit about dose and timing.
export default function PrescriptionForm({ patient, onCreated }) {
  const { token } = useAuth();
  const [diagnosis, setDiagnosis] = useState('');
  const [lines, setLines] = useState([emptyLine()]);
  const [error, setError] = useState('');
  const [saving, setSaving] = useState(false);

  const updateLine = (index, key) => (e) =>
    setLines((rows) => rows.map((row, i) => (i === index ? { ...row, [key]: e.target.value } : row)));

  const handleSubmit = async (e) => {
    e.preventDefault();
    setError('');
    setSaving(true);
    try {
      await createPrescription(token, {
        patient_email: patient.email,
        patient_name: patient.name,
        diagnosis: diagnosis.trim(),
        medicines: lines.map((l) => ({
          medicine_name: l.medicine_name.trim(),
          dosage: l.dosage.trim(),
          timing: l.timing.trim(),
          duration: l.duration.trim() || null,
          instructions: l.instructions.trim() || null,
        })),
      });
      setDiagnosis('');
      setLines([emptyLine()]);
      onCreated();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Could not save the prescription.');
    } finally {
      setSaving(false);
    }
  };

  return (
    <form className="card" onSubmit={handleSubmit}>
      <h4 className="card__title">Write a prescription</h4>

      {error && (
        <div className="banner banner--error" role="alert">
          <AlertCircle size={16} style={{ flex: 'none', marginTop: 1 }} />
          <span>{error}</span>
        </div>
      )}

      <div className="field">
        <label className="field__label" htmlFor="rx_diagnosis">Diagnosis</label>
        <input
          id="rx_diagnosis"
          className="input"
          placeholder="e.g. Influenza (Flu)"
          value={diagnosis}
          onChange={(e) => setDiagnosis(e.target.value)}
          required
        />
      </div>

      {lines.map((line, i) => (
        <div key={i} className="rx-edit">
          <div className="field field__row">
            <div>
              <label className="field__label" htmlFor={`rx_name_${i}`}>Medicine</label>
              <input id={`rx_name_${i}`} className="input" value={line.medicine_name} onChange={updateLine(i, 'medicine_name')} required />
            </div>
            <div>
              <label className="field__label" htmlFor={`rx_dose_${i}`}>Dosage</label>
              <input id={`rx_dose_${i}`} className="input" placeholder="e.g. 500 mg" value={line.dosage} onChange={updateLine(i, 'dosage')} required />
            </div>
          </div>
          <div className="field field__row">
            <div>
              <label className="field__label" htmlFor={`rx_time_${i}`}>When / how often</label>
              <input id={`rx_time_${i}`} className="input" placeholder="e.g. Twice a day after meals" value={line.timing} onChange={updateLine(i, 'timing')} required />
            </div>
            <div>
              <label className="field__label" htmlFor={`rx_dur_${i}`}>Duration</label>
              <input id={`rx_dur_${i}`} className="input" placeholder="e.g. 5 days" value={line.duration} onChange={updateLine(i, 'duration')} />
            </div>
          </div>
          <div className="field">
            <label className="field__label" htmlFor={`rx_ins_${i}`}>Instructions</label>
            <input id={`rx_ins_${i}`} className="input" placeholder="Anything the patient should know" value={line.instructions} onChange={updateLine(i, 'instructions')} />
          </div>
          {lines.length > 1 && (
            <button type="button" className="btn btn--ghost" style={{ width: 'auto' }} onClick={() => setLines((rows) => rows.filter((_, idx) => idx !== i))}>
              <Trash2 size={14} /> Remove medicine
            </button>
          )}
        </div>
      ))}

      <div style={{ display: 'flex', gap: 10, marginTop: 14, flexWrap: 'wrap' }}>
        <button type="button" className="btn btn--ghost" style={{ width: 'auto' }} onClick={() => setLines((rows) => [...rows, emptyLine()])} disabled={lines.length >= 20}>
          <Plus size={14} /> Add another medicine
        </button>
        <button className="btn btn--accent" style={{ width: 'auto' }} type="submit" disabled={saving}>
          {saving ? <span className="spinner" /> : 'Save prescription'}
        </button>
      </div>
    </form>
  );
}
