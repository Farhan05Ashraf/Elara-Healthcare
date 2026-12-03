import { Pill } from 'lucide-react';
import { formatDateTime } from '../format';

// Lines written in the same visit share doctor, diagnosis and timestamp.
function groupPrescriptions(items) {
  const groups = new Map();
  for (const item of items) {
    const key = `${item.doctor_name}|${item.diagnosis}|${item.created_at}`;
    if (!groups.has(key)) {
      groups.set(key, {
        key,
        doctor: item.doctor_name,
        diagnosis: item.diagnosis,
        created_at: item.created_at,
        lines: [],
      });
    }
    groups.get(key).lines.push(item);
  }
  return [...groups.values()];
}

export default function PrescriptionList({ items, emptyText = 'No prescriptions on record.' }) {
  if (!items || items.length === 0) {
    return <div className="admin-empty">{emptyText}</div>;
  }

  return (
    <div className="admin-list">
      {groupPrescriptions(items).map((group) => {
        const { date } = formatDateTime(group.created_at);
        return (
          <div key={group.key} className="card rx-card">
            <div className="rx-card__head">
              <div>
                <span className="admin-header__eyebrow">Diagnosis</span>
                <strong className="rx-card__title">{group.diagnosis}</strong>
              </div>
              <span className="list-item__meta">
                {group.doctor} · {date}
              </span>
            </div>
            <ul className="rx-lines">
              {group.lines.map((line) => (
                <li key={line.id} className="rx-line">
                  <Pill size={14} style={{ color: 'var(--accent-deep)', flex: 'none', marginTop: 3 }} />
                  <div>
                    <strong>{line.medicine_name}</strong> — {line.dosage}
                    <div className="rx-line__detail">{line.timing}</div>
                    {line.duration && <div className="rx-line__detail">For: {line.duration}</div>}
                    {line.instructions && <div className="rx-line__detail">{line.instructions}</div>}
                  </div>
                </li>
              ))}
            </ul>
          </div>
        );
      })}
    </div>
  );
}
