import { usePersistentState } from '../usePersistentState';
import PortalFrame from './PortalFrame';
import BookingsPanel from './BookingsPanel';
import DoctorsAdmin from './DoctorsAdmin';
import AgentChat from './AgentChat';

const TABS = [
  { key: 'bookings', label: 'Appointments' },
  { key: 'doctors', label: 'Doctors & staff' },
];

export default function AdminPortal() {
  const [tab, setTab] = usePersistentState('portal_tab_admin', 'bookings', TABS.map((t) => t.key));

  return (
    <>
      <PortalFrame eyebrow="Admin" title="Administration" tabs={TABS} active={tab} onTab={setTab}>
        {tab === 'bookings' && <BookingsPanel />}
        {tab === 'doctors' && <DoctorsAdmin />}
      </PortalFrame>
      <AgentChat />
    </>
  );
}
