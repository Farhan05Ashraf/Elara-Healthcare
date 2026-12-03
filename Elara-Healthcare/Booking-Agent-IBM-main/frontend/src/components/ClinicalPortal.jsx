import { useEffect, useMemo, useState } from 'react';
import { usePersistentState } from '../usePersistentState';
import { useAuth } from '../auth/AuthContext';
import { listEscalations } from '../api';
import PortalFrame from './PortalFrame';
import BookingsPanel from './BookingsPanel';
import PatientsPanel from './PatientsPanel';
import MessagesPanel from './MessagesPanel';
import EscalationQueue from './EscalationQueue';
import AgentChat from './AgentChat';

const BADGE_POLL_MS = 15000;

// Doctors and nurses. Doctors also write prescriptions and message patients;
// both roles own the emergency queue.
export default function ClinicalPortal() {
  const { token, user } = useAuth();
  const isDoctor = user.role === 'doctor';
  const [openCases, setOpenCases] = useState(0);
  const [messageTarget, setMessageTarget] = useState(null);

  const tabs = useMemo(
    () => [
      { key: 'appointments', label: 'Appointments' },
      { key: 'patients', label: 'Patients' },
      ...(isDoctor ? [{ key: 'messages', label: 'Messages' }] : []),
      { key: 'emergency', label: 'Emergency queue', badge: openCases || null },
    ],
    [isDoctor, openCases]
  );
  const [tab, setTab] = usePersistentState(
    `portal_tab_${user.role}`,
    'appointments',
    ['appointments', 'patients', 'messages', 'emergency']
  );
  const activeTab = tabs.some((t) => t.key === tab) ? tab : 'appointments';

  useEffect(() => {
    let cancelled = false;
    const load = async () => {
      try {
        const rows = await listEscalations(token, 'open');
        if (!cancelled) setOpenCases(rows.length);
      } catch {
        // the badge is best-effort
      }
    };
    load();
    const timer = setInterval(load, BADGE_POLL_MS);
    return () => {
      cancelled = true;
      clearInterval(timer);
    };
  }, [token]);

  const openThread = (userId) => {
    setMessageTarget(userId);
    setTab('messages');
  };

  return (
    <>
      <PortalFrame
        eyebrow={isDoctor ? 'Doctor dashboard' : 'Nurse dashboard'}
        title={isDoctor ? 'My clinic' : 'Clinic floor'}
        tabs={tabs}
        active={activeTab}
        onTab={setTab}
      >
        {activeTab === 'appointments' && <BookingsPanel />}
        {activeTab === 'patients' && <PatientsPanel onMessage={isDoctor ? openThread : undefined} />}
        {activeTab === 'messages' && isDoctor && <MessagesPanel key={messageTarget || 'none'} initialUserId={messageTarget} />}
        {activeTab === 'emergency' && <EscalationQueue onCountChange={setOpenCases} />}
      </PortalFrame>
      <AgentChat />
    </>
  );
}
