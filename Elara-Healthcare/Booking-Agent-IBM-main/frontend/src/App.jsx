import { useState } from 'react';
import { AnimatePresence, motion } from 'framer-motion';
import { CheckCircle2 } from 'lucide-react';
import './styles.css';
import { AuthProvider, useAuth } from './auth/AuthContext';
import { usePersistentState } from './usePersistentState';
import Header from './components/Header';
import Hero from './components/Hero';
import Tabs from './components/Tabs';
import CustomerChat from './components/CustomerChat';
import BookingForm from './components/BookingForm';
import StatusLookup from './components/StatusLookup';
import Footer from './components/Footer';
import TicketStub from './components/TicketStub';
import LoginPanel from './components/LoginPanel';
import PatientPortal from './components/PatientPortal';
import ClinicalPortal from './components/ClinicalPortal';
import AdminPortal from './components/AdminPortal';

const CUSTOMER_TABS = [
  { key: 'chat', label: 'Chat with us' },
  { key: 'book', label: 'Manual form' },
  { key: 'lookup', label: 'Find my booking' },
];

function CustomerFlow() {
  const [tab, setTab] = useState('chat');
  const [confirmed, setConfirmed] = useState(null);

  const startNewBooking = () => {
    setConfirmed(null);
    setTab('chat');
  };

  return (
    <>
      <Hero />
      <main className="wrap" style={{ paddingBottom: 40 }}>
        <AnimatePresence mode="wait">
          {confirmed ? (
            <motion.div
              key="confirmation"
              initial={{ opacity: 0, y: 10 }}
              animate={{ opacity: 1, y: 0 }}
              exit={{ opacity: 0, y: -8 }}
              transition={{ duration: 0.35 }}
            >
              <div className="success-flag">
                <CheckCircle2 size={18} />
                Request sent — here's your stub
              </div>
              <TicketStub booking={confirmed} />
              <div className="result-actions">
                <button className="btn btn--ghost" style={{ width: 'auto' }} onClick={startNewBooking}>
                  Book another appointment
                </button>
              </div>
            </motion.div>
          ) : (
            <motion.div
              key="flow"
              initial={{ opacity: 0, y: 10 }}
              animate={{ opacity: 1, y: 0 }}
              exit={{ opacity: 0, y: -8 }}
              transition={{ duration: 0.35 }}
            >
              <Tabs items={CUSTOMER_TABS} active={tab} onChange={setTab} label="Booking" />
              {tab === 'chat' && <CustomerChat />}
              {tab === 'book' && <BookingForm onBooked={setConfirmed} />}
              {tab === 'lookup' && <StatusLookup />}
            </motion.div>
          )}
        </AnimatePresence>
      </main>
    </>
  );
}

function NoAccess() {
  const { user, logout } = useAuth();
  return (
    <div className="card" style={{ maxWidth: 420, margin: '0 auto', textAlign: 'center' }}>
      <h3 style={{ fontSize: 16, fontWeight: 700, marginBottom: 6 }}>No dashboard for this account</h3>
      <p className="field__hint" style={{ marginBottom: 16 }}>
        {user?.email} has the legacy “{user?.role}” role, which has no screens. Ask an admin to create
        a nurse or admin login for you.
      </p>
      <button className="btn btn--ghost" style={{ width: 'auto' }} onClick={logout}>
        Sign out
      </button>
    </div>
  );
}

function PortalArea() {
  const { token, user, checking } = useAuth();
  const signedIn = Boolean(token && user);

  let body;
  if (checking) body = <div className="admin-empty">Checking your session…</div>;
  else if (!signedIn) body = <LoginPanel />;
  else if (user.role === 'patient') body = <PatientPortal />;
  else if (user.role === 'doctor' || user.role === 'nurse') body = <ClinicalPortal />;
  else if (user.role === 'admin') body = <AdminPortal />;
  else body = <NoAccess />;

  return (
    <main className="wrap" style={{ paddingTop: 44, paddingBottom: 60, maxWidth: signedIn ? 960 : 640 }}>
      {body}
    </main>
  );
}

function Shell() {
  // Which side of the site you're on survives a refresh. 'admin' is the value an
  // older version stored, so it still maps to the signed-in area.
  const [stored, setStored] = usePersistentState('view_mode', 'customer', ['customer', 'portal', 'admin']);
  const mode = stored === 'customer' ? 'customer' : 'portal';

  return (
    <div className="page">
      <Header mode={mode} onToggleMode={() => setStored(mode === 'portal' ? 'customer' : 'portal')} />
      {mode === 'portal' ? <PortalArea /> : <CustomerFlow />}
      <Footer />
    </div>
  );
}

export default function App() {
  return (
    <AuthProvider>
      <Shell />
    </AuthProvider>
  );
}
