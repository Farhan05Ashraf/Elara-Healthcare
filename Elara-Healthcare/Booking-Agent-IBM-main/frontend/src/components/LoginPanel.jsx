import { useState } from 'react';
import { motion } from 'framer-motion';
import { AlertCircle, ArrowRight, KeyRound } from 'lucide-react';
import { useAuth } from '../auth/AuthContext';
import { registerPatient, signupStaff, ApiError } from '../api';

const COPY = {
  signin: {
    title: 'Sign in',
    hint: 'Patients, doctors, nurses and admins all sign in here.',
  },
  register: {
    title: 'Create a patient account',
    hint: 'With an account you can book, reschedule, see your prescriptions and message your doctor.',
  },
  admin: {
    title: 'Set up an admin account',
    hint: 'First time here? Create an admin account using the admin key from the backend .env. Admins then add doctors and nurses from their dashboard.',
  },
};

export default function LoginPanel() {
  const { login } = useAuth();
  const [mode, setMode] = useState('signin'); // 'signin' | 'register' | 'admin'
  const [name, setName] = useState('');
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [adminKey, setAdminKey] = useState('');
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');
  const [submitting, setSubmitting] = useState(false);

  const switchMode = (next) => {
    setMode(next);
    setError('');
    setNotice('');
  };

  const handleSubmit = async (e) => {
    e.preventDefault();
    setError('');
    setNotice('');
    setSubmitting(true);
    try {
      if (mode === 'signin') {
        await login(email.trim(), password);
      } else if (mode === 'register') {
        await registerPatient({ email: email.trim(), password, name: name.trim() });
        await login(email.trim(), password);
      } else {
        await signupStaff({ email: email.trim(), password, role: 'admin', adminKey });
        setNotice('Admin account created — you can sign in now.');
        setMode('signin');
        setPassword('');
        setAdminKey('');
      }
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Something went wrong. Please try again.');
    } finally {
      setSubmitting(false);
    }
  };

  const copy = COPY[mode];
  const submitLabel = mode === 'signin' ? 'Sign in' : mode === 'register' ? 'Create account' : 'Create admin account';

  return (
    <motion.div
      className="card"
      style={{ maxWidth: 420, margin: '0 auto' }}
      initial={{ opacity: 0, y: 10 }}
      animate={{ opacity: 1, y: 0 }}
      transition={{ duration: 0.4 }}
    >
      <div style={{ display: 'flex', alignItems: 'center', gap: 8, marginBottom: 4 }}>
        <KeyRound size={16} style={{ color: 'var(--accent-deep)' }} />
        <h3 style={{ fontSize: 16, fontWeight: 700 }}>{copy.title}</h3>
      </div>
      <p className="field__hint" style={{ marginBottom: 18 }}>{copy.hint}</p>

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

      <form onSubmit={handleSubmit}>
        {mode === 'register' && (
          <div className="field">
            <label className="field__label" htmlFor="auth_name">Full name</label>
            <input
              id="auth_name"
              className="input"
              value={name}
              onChange={(e) => setName(e.target.value)}
              minLength={2}
              required
            />
          </div>
        )}
        <div className="field">
          <label className="field__label" htmlFor="auth_email">Email</label>
          <input
            id="auth_email"
            type="email"
            className="input"
            autoComplete="email"
            value={email}
            onChange={(e) => setEmail(e.target.value)}
            required
          />
        </div>
        <div className="field">
          <label className="field__label" htmlFor="auth_password">Password</label>
          <input
            id="auth_password"
            type="password"
            className="input"
            autoComplete={mode === 'signin' ? 'current-password' : 'new-password'}
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            minLength={mode === 'signin' ? undefined : 8}
            required
          />
          {mode !== 'signin' && <p className="field__hint">At least 8 characters.</p>}
        </div>
        {mode === 'admin' && (
          <div className="field">
            <label className="field__label" htmlFor="auth_admin_key">Admin key</label>
            <input
              id="auth_admin_key"
              type="password"
              className="input"
              placeholder="from backend .env"
              value={adminKey}
              onChange={(e) => setAdminKey(e.target.value)}
              required
            />
          </div>
        )}

        <button className="btn btn--accent" type="submit" disabled={submitting} style={{ marginTop: 6 }}>
          {submitting ? <span className="spinner" /> : <>{submitLabel} <ArrowRight size={15} /></>}
        </button>

        {mode === 'signin' ? (
          <>
            <button type="button" className="btn btn--ghost" style={{ marginTop: 10 }} onClick={() => switchMode('register')}>
              New patient? Create an account
            </button>
            <button type="button" className="link-btn" onClick={() => switchMode('admin')}>
              Set up an admin account
            </button>
          </>
        ) : (
          <button type="button" className="btn btn--ghost" style={{ marginTop: 10 }} onClick={() => switchMode('signin')}>
            Back to sign in
          </button>
        )}
      </form>
    </motion.div>
  );
}
