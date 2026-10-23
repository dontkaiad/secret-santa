import { useEffect, useRef, useState } from 'react';
import { changedFields } from '../card.js';
import { explain, TEXT } from '../text.js';
import Field from './Field.jsx';

const L = TEXT.card;
const PENCIL = 'M4 20h4L19 9a2.8 2.8 0 0 0-4-4L4 16zM13.5 6.5l4 4';
const LOCK = 'M7 11V8a5 5 0 0 1 10 0v3M5 11h14v9H5zM12 15v2';

// One point of the card. Shows the value with a pencil; the pencil turns just this
// point into a form with its own Save / Cancel. Only this point's changed fields go
// to the server. The draft lives here, so an error never loses what was typed and
// the other points stay as they are.
export default function CardItem({ id, title, rows, saved, limits, locked, fieldProps = {}, note = '', onSave, onDirty }) {
  const keys = rows.flat();
  const [draft, setDraft] = useState(null);          // null: viewing
  const [status, setStatus] = useState({ kind: 'idle' });
  const dirtyCb = useRef(onDirty);
  dirtyCb.current = onDirty;

  const editing = draft !== null;
  const changes = editing ? changedFields(draft, saved, keys) : {};
  const dirty = Object.keys(changes).length > 0;
  const saving = status.kind === 'saving';

  useEffect(() => { dirtyCb.current(id, dirty); }, [id, dirty]);
  useEffect(() => () => dirtyCb.current(id, false), [id]);

  const open = () => {
    setDraft(Object.fromEntries(keys.map((k) => [k, saved[k]])));
    setStatus({ kind: 'idle' });
  };
  const close = () => { setDraft(null); setStatus({ kind: 'idle' }); };

  const save = async () => {
    setStatus({ kind: 'saving' });
    try {
      await onSave(changes);
      setDraft(null);
      setStatus({ kind: 'saved' });
    } catch (error) {
      setStatus(error.status === 423
        ? { kind: 'error', message: explain({ code: 'profiles_locked' }) }
        : { kind: 'error', message: explain(error) });
    }
  };

  const field = (key) => (
    <Field
      key={key}
      label={L.labels[key]}
      value={draft[key]}
      onChange={(value) => { setDraft((d) => ({ ...d, [key]: value })); setStatus({ kind: 'idle' }); }}
      limit={limits[key]}
      readOnly={locked || saving}
      placeholder={L.placeholders[key]}
      autoFocus={key === keys[0]}
      {...(fieldProps[key] || {})}
    />
  );

  return (
    <section className={`item ${editing ? 'editing' : ''}`} aria-label={title}
      onKeyDown={(e) => { if (editing && e.key === 'Escape' && !saving) { e.stopPropagation(); close(); } }}>
      <div className="item-head">
        <h3 className="item-title">{title}</h3>
        {editing ? null : locked ? (
          <svg className="item-lock" viewBox="0 0 24 24" width="20" height="20" role="img" aria-label={L.closed}>
            <path d={LOCK} fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" />
          </svg>
        ) : (
          <button type="button" className="icon-btn" aria-label={L.edit(title)} onClick={open}>
            <svg viewBox="0 0 24 24" width="20" height="20" aria-hidden="true">
              <path d={PENCIL} fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" />
            </svg>
          </button>
        )}
      </div>

      {editing ? (
        <form onSubmit={(e) => { e.preventDefault(); if (dirty && !locked && !saving) save(); }}>
          {rows.map((row) => (row.length > 1
            ? <div className={`row${row.length}`} key={row.join('-')}>{row.map(field)}</div>
            : field(row[0])))}
          <div className="item-actions">
            {locked ? null : (
              <button type="submit" className="btn" disabled={!dirty || saving}>
                {saving ? L.saving : L.save}
              </button>
            )}
            <button type="button" className="btn ghost" onClick={close} disabled={saving}>{L.cancel}</button>
          </div>
        </form>
      ) : (
        <dl className="item-values">
          {keys.map((k) => (
            <div className="item-row" key={k}>
              {keys.length > 1 ? <dt>{L.labels[k]}</dt> : null}
              <dd className={saved[k] ? '' : 'muted'}>{saved[k] || L.empty}</dd>
            </div>
          ))}
        </dl>
      )}

      {note ? <p className="muted small item-note">{note}</p> : null}

      <p className={`status ${status.kind}`} role="status" aria-live="polite">
        {status.kind === 'saved' ? L.saved : null}
        {status.kind === 'error' ? status.message : null}
      </p>
    </section>
  );
}
