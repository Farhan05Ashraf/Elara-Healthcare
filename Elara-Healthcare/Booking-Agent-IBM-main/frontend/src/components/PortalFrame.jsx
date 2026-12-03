import { LogOut } from 'lucide-react';
import { useAuth } from '../auth/AuthContext';
import Tabs from './Tabs';

const ROLE_LABEL = { admin: 'Admin', doctor: 'Doctor', nurse: 'Nurse', patient: 'Patient' };

// Common chrome for every signed-in role: who you are, sign out, and the tabs.
export default function PortalFrame({ eyebrow, title, tabs, active, onTab, children }) {
  const { user, logout } = useAuth();
  return (
    <div>
      <div className="admin-header">
        <div>
          <span className="admin-header__eyebrow">{eyebrow}</span>
          <h2 className="admin-header__title">{title}</h2>
          <p className="field__hint">
            {user?.name || user?.email} · {ROLE_LABEL[user?.role] || user?.role}
          </p>
        </div>
        <button className="btn btn--ghost" style={{ width: 'auto' }} onClick={logout}>
          <LogOut size={14} /> Sign out
        </button>
      </div>
      <Tabs items={tabs} active={active} onChange={onTab} label={eyebrow} />
      {children}
    </div>
  );
}
