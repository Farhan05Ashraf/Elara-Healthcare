import { useState } from 'react';
import { CheckCircle2 } from 'lucide-react';
import { usePersistentState } from '../usePersistentState';
import PortalFrame from './PortalFrame';
import CustomerChat from './CustomerChat';
import BookingForm from './BookingForm';
import TicketStub from './TicketStub';
import MyAppointments from './MyAppointments';
import MyPrescriptions from './MyPrescriptions';
import MessagesPanel from './MessagesPanel';

const TABS = [
  { key: 'assistant', label: 'Assistant' },
  { key: 'book', label: 'Book' },
  { key: 'appointments', label: 'Appointments' },
  { key: 'prescriptions', label: 'Prescriptions' },
  { key: 'messages', label: 'Messages' },
];
const KEYS = TABS.map((t) => t.key);

export default function PatientPortal() {
  const [tab, setTab] = usePersistentState('portal_tab_patient', 'assistant', KEYS);
  const [confirmed, setConfirmed] = useState(null);

  const changeTab = (next) => {
    setConfirmed(null);
    setTab(next);
  };

  return (
    <PortalFrame eyebrow="Patient portal" title="My care" tabs={TABS} active={tab} onTab={changeTab}>
      {tab === 'assistant' && <CustomerChat />}

      {tab === 'book' &&
        (confirmed ? (
          <div>
            <div className="success-flag">
              <CheckCircle2 size={18} /> Request sent — your doctor will confirm it
            </div>
            <TicketStub booking={confirmed} />
            <div className="result-actions">
              <button className="btn btn--ghost" style={{ width: 'auto' }} onClick={() => changeTab('appointments')}>
                View my appointments
              </button>
              <button className="btn btn--ghost" style={{ width: 'auto' }} onClick={() => setConfirmed(null)}>
                Book another
              </button>
            </div>
          </div>
        ) : (
          <BookingForm onBooked={setConfirmed} />
        ))}

      {tab === 'appointments' && <MyAppointments />}
      {tab === 'prescriptions' && <MyPrescriptions />}
      {tab === 'messages' && <MessagesPanel />}
    </PortalFrame>
  );
}
