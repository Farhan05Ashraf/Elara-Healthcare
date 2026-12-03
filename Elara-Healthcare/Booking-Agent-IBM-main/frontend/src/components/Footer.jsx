import { BUSINESS_NAME } from './Header';

const EMERGENCY_NUMBER = import.meta.env.VITE_EMERGENCY_NUMBER || '112 (108 for an ambulance)';

export default function Footer() {
  return (
    <footer className="footer">
      <div className="wrap">
        <strong>In an emergency, call {EMERGENCY_NUMBER}.</strong> This chat is not for emergencies and the
        assistant is not a doctor.
        <br />© {new Date().getFullYear()} {BUSINESS_NAME}. All appointments reviewed within one business day.
      </div>
    </footer>
  );
}
