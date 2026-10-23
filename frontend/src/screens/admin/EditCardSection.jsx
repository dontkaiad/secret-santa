import { useRef, useState } from 'react';
import { FIELD_KEYS } from '../../card.js';
import Field from '../../components/Field.jsx';
import { explain, TEXT } from '../../text.js';

const E = TEXT.admin.edit;
const EMPTY = Object.fromEntries(FIELD_KEYS.map((k) => [k, '']));

// Write-only: nothing about the chosen person's card is loaded or shown. The
// organizer types new values; the server answers with the names of the fields
// that actually changed, never their contents.
export default function EditCardSection({ api, status, reload }) {
  const [who, setWho] = useState('');                  // index into status.participants
  const [values, setValues] = useState(EMPTY);
  const [cleared, setCleared] = useState({});          // fields the organizer chose to wipe on purpose
  const [confirmed, setConfirmed] = useState(false);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState(null);
  const busyRef = useRef(false);
  const people = status.participants || [];
  const limits = status.limits || {};

  // Only what was touched goes out. A field left empty is NOT sent (it is not "empty"); a field
  // is sent as "" only when its "clear" box is ticked.
  const changes = {
    ...Object.fromEntries(FIELD_KEYS.filter((k) => !cleared[k] && values[k].trim() !== '').map((k) => [k, values[k]])),
    ...Object.fromEntries(FIELD_KEYS.filter((k) => cleared[k]).map((k) => [k, ''])),
  };
  const canApply = who !== '' && confirmed && Object.keys(changes).length > 0 && !busy;

  const apply = async (event) => {
    event.preventDefault();
    if (!canApply || busyRef.current) return;
    busyRef.current = true;
    setBusy(true);
    setMessage(null);
    try {
      const target = people[Number(who)];
      const result = await api.put(`/api/admin/profiles/${target.id}`, { confirm: true, ...changes });
      const names = (result.updated_fields || []).map((k) => TEXT.card.labels[k] || k);
      setMessage({ ok: true, text: names.length ? E.changed(names.join(', ')) : E.nothing });
      setValues(EMPTY);                                 // typed values never stay on the page
      setCleared({});
      setConfirmed(false);
      reload();
    } catch (error) {
      setMessage({ ok: false, text: explain(error) });
    } finally {
      busyRef.current = false;
      setBusy(false);
    }
  };

  return (
    <section className="panel cap admin-edit">
      <h2 className="display section-title">{E.title}</h2>
      <p className="muted small">{E.intro}</p>
      <form onSubmit={apply}>
        <div className="field">
          <label htmlFor="edit-who">{E.who}</label>
          <select id="edit-who" className="input" value={who} onChange={(e) => { setWho(e.target.value); setMessage(null); }}>
            <option value="">{E.pick}</option>
            {people.map((p, i) => <option key={i} value={String(i)}>{p.name}</option>)}
          </select>
        </div>
        {FIELD_KEYS.map((key) => (
          <div className="edit-field" key={key}>
            <Field label={TEXT.card.labels[key]} value={values[key]} limit={limits[key]} readOnly={Boolean(cleared[key])}
              multiline={['likes', 'dislikes', 'addr_line'].includes(key)} counter={['likes', 'dislikes', 'addr_line'].includes(key)}
              autoComplete="off" onChange={(v) => { setValues((s) => ({ ...s, [key]: v })); setMessage(null); }} />
            <label className="check clear">
              <input type="checkbox" checked={Boolean(cleared[key])}
                onChange={(e) => {
                  setCleared((c) => ({ ...c, [key]: e.target.checked }));
                  if (e.target.checked) setValues((s) => ({ ...s, [key]: '' }));
                  setMessage(null);
                }} />
              <span>{E.clear(TEXT.card.labels[key])}</span>
            </label>
          </div>
        ))}
        <label className="check">
          <input type="checkbox" checked={confirmed} onChange={(e) => setConfirmed(e.target.checked)} />
          <span>{E.confirm}</span>
        </label>
        <button type="submit" className="btn block" disabled={!canApply}>{busy ? E.applying : E.apply}</button>
      </form>
      <div role="status" aria-live="polite">
        {message && message.ok ? <p className="status saved">{message.text}</p> : null}
      </div>
      {message && !message.ok ? <p className="status error" role="alert">{message.text}</p> : null}
    </section>
  );
}
