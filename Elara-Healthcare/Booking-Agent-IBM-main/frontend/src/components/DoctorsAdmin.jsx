import { useCallback, useEffect, useState } from 'react';
import { AlertCircle, KeyRound, Trash2, UserPlus } from 'lucide-react';
import { useAuth } from '../auth/AuthContext';
import {
  adminListDoctors,
  createDoctor,
  createDoctorAccount,
  deleteDoctor,
  signupStaff,
  ApiError,
} from '../api';
import { WEEKDAYS, hourLabel } from '../format';

const HOURS = Array.from({ length: 25 }, (_, h) => h);

function DoctorLogin({ doctor, onDone }) {
  const { token } = useAuth();
  const [open, setOpen] = useState(false);
  const [email, setEmail] = useState(doctor.email || '');
  const [password, setPassword] = useState('');
  const [error, setError] = useState('');
  const [saving, setSaving] = useState(false);

  if (doctor.user_id) {
    return <span className="list-item__meta">Login: {doctor.email}</span>;
  }
  if (!open) {
    return (
      <button className="btn btn--ghost" style={{ width: 'auto' }} onClick={() => setOpen(true)}>
        <KeyRound size={14} /> Create login
      </button>
    );
  }

  const submit = async (e) => {
    e.preventDefault();
    setSaving(true);
    setError('');
    try {
      await createDoctorAccount(token, doctor.id, { email: email.trim(), password });
      onDone();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Could not create the login.');
    } finally {
      setSaving(false);
    }
  };

  return (
    <form className="inline-form" onSubmit={submit}>
      <input className="input" type="email" placeholder="Doctor's email" value={email} onChange={(e) => setEmail(e.target.value)} required />
      <input className="input" type="password" placeholder="Password (8+ characters)" minLength={8} value={password} onChange={(e) => setPassword(e.target.value)} required />
      <button className="btn btn--accent" style={{ width: 'auto' }} type="submit" disabled={saving}>Save</button>
      {error && <p className="field__error">{error}</p>}
    </form>
  );
}

function AddDoctor({ onCreated }) {
  const { token } = useAuth();
  const [form, setForm] = useState({ name: '', specialty: '', email: '', password: '', start_hour: 9, end_hour: 17 });
  const [days, setDays] = useState([0, 1, 2, 3, 4, 5]);
  const [error, setError] = useState('');
  const [saving, setSaving] = useState(false);

  const set = (key) => (e) => setForm((f) => ({ ...f, [key]: e.target.value }));
  const toggleDay = (d) => setDays((cur) => (cur.includes(d) ? cur.filter((x) => x !== d) : [...cur, d]));

  const submit = async (e) => {
    e.preventDefault();
    setError('');
    setSaving(true);
    try {
      await createDoctor(token, {
        name: form.name.trim(),
        specialty: form.specialty.trim(),
        email: form.email.trim() || null,
        login_password: form.password || null,
        available_days: days,
        start_hour: Number(form.start_hour),
        end_hour: Number(form.end_hour),
      });
      setForm({ name: '', specialty: '', email: '', password: '', start_hour: 9, end_hour: 17 });
      onCreated();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Could not add the doctor.');
    } finally {
      setSaving(false);
    }
  };

  return (
    <form className="card" onSubmit={submit}>
      <h4 className="card__title">Add a doctor</h4>
      {error && (
        <div className="banner banner--error" role="alert">
          <AlertCircle size={16} style={{ flex: 'none', marginTop: 1 }} />
          <span>{error}</span>
        </div>
      )}
      <div className="field field__row">
        <div>
          <label className="field__label" htmlFor="doc_name">Name</label>
          <input id="doc_name" className="input" placeholder="Dr. Jane Doe" value={form.name} onChange={set('name')} required minLength={2} />
        </div>
        <div>
          <label className="field__label" htmlFor="doc_spec">Specialty</label>
          <input id="doc_spec" className="input" placeholder="Cardiologist" value={form.specialty} onChange={set('specialty')} required minLength={2} />
        </div>
      </div>
      <div className="field field__row">
        <div>
          <label className="field__label" htmlFor="doc_email">Email <span className="muted">(for reminders and login)</span></label>
          <input id="doc_email" type="email" className="input" value={form.email} onChange={set('email')} />
        </div>
        <div>
          <label className="field__label" htmlFor="doc_pass">Login password <span className="muted">(optional)</span></label>
          <input id="doc_pass" type="password" className="input" minLength={8} value={form.password} onChange={set('password')} />
        </div>
      </div>
      <div className="field">
        <span className="field__label">Works on</span>
        <div className="admin-filters" style={{ marginBottom: 0 }}>
          {WEEKDAYS.map((label, d) => (
            <button type="button" key={label} className="filter-chip" data-active={days.includes(d)} onClick={() => toggleDay(d)}>
              {label}
            </button>
          ))}
        </div>
      </div>
      <div className="field field__row">
        <div>
          <label className="field__label" htmlFor="doc_start">From</label>
          <select id="doc_start" className="input" value={form.start_hour} onChange={set('start_hour')}>
            {HOURS.slice(0, 24).map((h) => <option key={h} value={h}>{hourLabel(h)}</option>)}
          </select>
        </div>
        <div>
          <label className="field__label" htmlFor="doc_end">Until</label>
          <select id="doc_end" className="input" value={form.end_hour} onChange={set('end_hour')}>
            {HOURS.slice(1).map((h) => <option key={h} value={h}>{hourLabel(h)}</option>)}
          </select>
        </div>
      </div>
      <button className="btn btn--accent" style={{ width: 'auto' }} type="submit" disabled={saving || days.length === 0}>
        {saving ? <span className="spinner" /> : <><UserPlus size={14} /> Add doctor</>}
      </button>
    </form>
  );
}

function AddStaff() {
  const { token } = useAuth();
  const [form, setForm] = useState({ name: '', email: '', password: '', role: 'nurse' });
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');
  const [saving, setSaving] = useState(false);
  const set = (key) => (e) => setForm((f) => ({ ...f, [key]: e.target.value }));

  const submit = async (e) => {
    e.preventDefault();
    setError('');
    setNotice('');
    setSaving(true);
    try {
      await signupStaff({ token, email: form.email.trim(), password: form.password, role: form.role, name: form.name.trim() || undefined });
      setNotice(`${form.role === 'nurse' ? 'Nurse' : 'Admin'} login created for ${form.email.trim()}.`);
      setForm({ name: '', email: '', password: '', role: form.role });
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Could not create the login.');
    } finally {
      setSaving(false);
    }
  };

  return (
    <form className="card" onSubmit={submit}>
      <h4 className="card__title">Create a nurse or admin login</h4>
      {notice && <div className="banner" style={{ background: 'var(--success-wash)', color: 'var(--success)' }}><span>{notice}</span></div>}
      {error && (
        <div className="banner banner--error" role="alert">
          <AlertCircle size={16} style={{ flex: 'none', marginTop: 1 }} />
          <span>{error}</span>
        </div>
      )}
      <div className="field field__row">
        <div>
          <label className="field__label" htmlFor="st_name">Name</label>
          <input id="st_name" className="input" value={form.name} onChange={set('name')} />
        </div>
        <div>
          <label className="field__label" htmlFor="st_role">Role</label>
          <select id="st_role" className="input" value={form.role} onChange={set('role')}>
            <option value="nurse">Nurse</option>
            <option value="admin">Admin</option>
          </select>
        </div>
      </div>
      <div className="field field__row">
        <div>
          <label className="field__label" htmlFor="st_email">Email</label>
          <input id="st_email" type="email" className="input" value={form.email} onChange={set('email')} required />
        </div>
        <div>
          <label className="field__label" htmlFor="st_pass">Password</label>
          <input id="st_pass" type="password" className="input" minLength={8} value={form.password} onChange={set('password')} required />
        </div>
      </div>
      <button className="btn btn--accent" style={{ width: 'auto' }} type="submit" disabled={saving}>
        {saving ? <span className="spinner" /> : 'Create login'}
      </button>
    </form>
  );
}

export default function DoctorsAdmin() {
  const { token } = useAuth();
  const [doctors, setDoctors] = useState(null);
  const [error, setError] = useState('');

  const load = useCallback(async () => {
    try {
      setDoctors(await adminListDoctors(token));
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Could not load doctors.');
    }
  }, [token]);

  useEffect(() => {
    load();
  }, [load]);

  const remove = async (doctor) => {
    if (!window.confirm(`Remove ${doctor.name}? Their login (if any) is kept.`)) return;
    setError('');
    try {
      await deleteDoctor(token, doctor.id);
      load();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Could not remove the doctor.');
    }
  };

  return (
    <div className="detail-stack">
      {error && (
        <div className="banner banner--error" role="alert">
          <AlertCircle size={16} style={{ flex: 'none', marginTop: 1 }} />
          <span>{error}</span>
        </div>
      )}

      <h4 className="card__title">Doctors</h4>
      {doctors === null && !error ? (
        <div className="admin-empty">Loading…</div>
      ) : doctors && doctors.length === 0 ? (
        <div className="admin-empty">No doctors yet — add one below.</div>
      ) : (
        <div className="admin-list">
          {(doctors || []).map((d) => (
            <div key={d.id} className="card appt">
              <div className="appt__row">
                <div className="admin-row__main">
                  <span className="admin-row__name">{d.name}</span>
                  <p className="admin-row__reason">{d.specialty}</p>
                  <div className="admin-row__meta">
                    <span>{d.available_days.map((x) => WEEKDAYS[x]).join(' ')}</span>
                    <span>{hourLabel(d.start_hour)} – {hourLabel(d.end_hour)}</span>
                  </div>
                </div>
                <div className="appt__actions">
                  <DoctorLogin doctor={d} onDone={load} />
                  <button className="icon-btn icon-btn--danger" title="Remove doctor" aria-label={`Remove ${d.name}`} onClick={() => remove(d)}>
                    <Trash2 size={15} />
                  </button>
                </div>
              </div>
            </div>
          ))}
        </div>
      )}

      <AddDoctor onCreated={load} />
      <AddStaff />
    </div>
  );
}
