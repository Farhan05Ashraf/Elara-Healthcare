import { useAuth } from '../auth/AuthContext';

const BUSINESS_NAME = import.meta.env.VITE_BUSINESS_NAME || 'Elara Healthcare';

export default function Header({ mode, onToggleMode }) {
  const { user } = useAuth();
  const initial = BUSINESS_NAME.trim().charAt(0).toUpperCase() || 'M';

  let linkLabel = 'Sign in';
  if (mode === 'portal') linkLabel = 'Customer site';
  else if (user) linkLabel = 'My dashboard';

  return (
    <header className="header">
      <div className="wrap header__row">
        <span className="header__mark">{initial}</span>
        <span className="header__name">{BUSINESS_NAME}</span>
        <button className="header__link" style={{ marginLeft: 'auto' }} onClick={onToggleMode}>
          {linkLabel}
        </button>
      </div>
    </header>
  );
}

export { BUSINESS_NAME };
