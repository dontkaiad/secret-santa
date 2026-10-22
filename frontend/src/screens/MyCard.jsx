import { useCallback, useEffect, useRef, useState } from 'react';
import { api as defaultApi } from '../api.js';
import { changedFields, FIELD_KEYS, missingParts, pickCard } from '../card.js';
import Field from '../components/Field.jsx';
import { formatMoment } from '../format.js';
import { explain, TEXT } from '../text.js';

const L = TEXT.card;

export default function MyCard({ state, api = defaultApi, onDirtyChange = () => {} }) {
  const [saved, setSaved] = useState(null);       // what the server has
  const [values, setValues] = useState(null);     // what is in the form
  const [limits, setLimits] = useState({});
  const [locked, setLocked] = useState(false);
  const [lockedByServer, setLockedByServer] = useState(false);
  const [ready, setReady] = useState(false);
  const [status, setStatus] = useState({ kind: 'idle' });
  const [loadError, setLoadError] = useState(null);
  const onDirty = useRef(onDirtyChange);
  onDirty.current = onDirtyChange;

  const load = useCallback(async () => {
    setLoadError(null);
    try {
      const card = await api.get('/api/me');
      setSaved(pickCard(card));
      setValues(pickCard(card));
      setLimits(card.limits || {});
      setLocked(Boolean(card.locked));
      setReady(Boolean(card.ready));
    } catch (error) {
      setLoadError(explain(error));
    }
  }, [api]);

  useEffect(() => { load(); }, [load]);

  const dirty = Boolean(values && saved && FIELD_KEYS.some((k) => values[k] !== saved[k]));

  // Tell the shell (it guards tab switches) and the browser (reload / close).
  useEffect(() => { onDirty.current(dirty); }, [dirty]);
  useEffect(() => () => onDirty.current(false), []);
  useEffect(() => {
    if (!dirty) return undefined;
    const warn = (event) => {
      event.preventDefault();
      event.returnValue = '';
    };
    window.addEventListener('beforeunload', warn);
    return () => window.removeEventListener('beforeunload', warn);
  }, [dirty]);

  if (loadError) {
    return (
      <section className="panel center" role="alert">
        <p>{loadError}</p>
        <button type="button" className="btn" onClick={load}>{TEXT.retry}</button>
      </section>
    );
  }
  if (!values) return <p className="muted center">{TEXT.loading}</p>;

  const edit = (key) => (value) => {
    setValues((v) => ({ ...v, [key]: value }));
    setStatus({ kind: 'idle' });
  };
  const field = (key, extra = {}) => (
    <Field
      key={key}
      label={L.labels[key]}
      value={values[key]}
      onChange={edit(key)}
      limit={limits[key]}
      readOnly={locked || status.kind === 'saving'}
      placeholder={L.placeholders[key]}
      {...extra}
    />
  );

  const save = async () => {
    setStatus({ kind: 'saving' });
    try {
      const card = await api.put('/api/me', changedFields(values, saved));
      setSaved(pickCard(card));
      setValues(pickCard(card));
      setReady(Boolean(card.ready));
      setStatus({ kind: 'saved' });
    } catch (error) {
      if (error.status === 423) {
        setLocked(true);
        setLockedByServer(true);
        setStatus({ kind: 'idle' });
      } else {
        setStatus({ kind: 'error', message: explain(error) });
      }
    }
  };

  const missing = missingParts(values, L.labels, L.likesOrDislikes);
  const when = state && state.lock_at ? formatMoment(state.lock_at) : '';

  return (
    <>
      {locked ? (
        <section className="notice lock" role="status">
          <strong>🔒 {L.lockedTitle}</strong>
          <p>{when ? L.lockedAt(when) : null} {L.lockedHelp}</p>
          {lockedByServer && dirty ? <p className="muted small">{explain({ code: 'profiles_locked' })}</p> : null}
        </section>
      ) : (
        <section className="notice hint">
          <strong>{L.hintTitle}</strong>
          <p>{L.hint}</p>
        </section>
      )}

      <form className="panel cap" onSubmit={(e) => { e.preventDefault(); if (dirty && !locked) save(); }}>
        <h2 className="display section-title">{L.sectionAbout}</h2>
        {field('name', { autoComplete: 'given-name' })}
        {field('likes', { multiline: true, counter: true })}
        {field('dislikes', { multiline: true, counter: true })}

        <h2 className="display section-title spaced">{L.sectionAddress}</h2>
        <p className="muted small">{L.addressNote}</p>
        {field('addr_fio', { autoComplete: 'name' })}
        {field('addr_country', { autoComplete: 'country-name' })}
        <div className="row2">
          {field('addr_city', { autoComplete: 'address-level2', className: 'grow' })}
          {field('addr_zip', { autoComplete: 'postal-code', className: 'narrow' })}
        </div>
        {field('addr_line', { multiline: true, counter: true, autoComplete: 'street-address' })}
        {field('addr_phone', { autoComplete: 'tel', inputMode: 'tel' })}

        {locked ? null : (
          <div className="form-footer">
            <p className={ready && !dirty ? 'readiness ok' : 'readiness'}>
              {missing.length === 0 ? L.ready : L.notReady(missing.join(', '))}
            </p>
            <button type="submit" className="btn block" disabled={!dirty || status.kind === 'saving'}>
              {status.kind === 'saving' ? L.saving : L.save}
            </button>
            <p className={`status ${status.kind}`} role="status" aria-live="polite">
              {status.kind === 'saved' ? L.saved : null}
              {status.kind === 'error' ? status.message : null}
            </p>
          </div>
        )}
      </form>
    </>
  );
}
