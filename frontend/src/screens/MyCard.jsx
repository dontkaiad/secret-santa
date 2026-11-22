import { useCallback, useEffect, useRef, useState } from 'react';
import { api as defaultApi } from '../api.js';
import { ADDRESS_KEYS, missingParts, pickCard } from '../card.js';
import CardItem from '../components/CardItem.jsx';
import { formatMoment } from '../format.js';
import { explain, TEXT } from '../text.js';

const L = TEXT.card;

const ABOUT = [
  { id: 'name', rows: [['name']], props: { name: { autoComplete: 'given-name' } } },
  { id: 'likes', rows: [['likes']], props: { likes: { multiline: true, counter: true } } },
  { id: 'dislikes', rows: [['dislikes']], props: { dislikes: { multiline: true, counter: true } } },
];
const ADDRESS = {
  id: 'address',
  rows: [['addr_fio'], ['addr_country', 'addr_city', 'addr_zip'], ['addr_line'], ['addr_phone']],
  props: {
    addr_fio: { autoComplete: 'name' },
    addr_country: { autoComplete: 'country-name', className: 'grow' },
    addr_city: { autoComplete: 'address-level2', className: 'grow' },
    addr_zip: { autoComplete: 'postal-code', className: 'narrow' },
    addr_line: { multiline: true, counter: true, autoComplete: 'street-address' },
    addr_phone: { autoComplete: 'tel', inputMode: 'tel' },
  },
};

export default function MyCard({ state, api = defaultApi, onDirtyChange = () => {} }) {
  const [saved, setSaved] = useState(null);       // what the server has
  const [limits, setLimits] = useState({});
  const [locked, setLocked] = useState(false);
  const [ready, setReady] = useState(false);
  const [dirtyItems, setDirtyItems] = useState({});
  const [loadError, setLoadError] = useState(null);
  const onDirty = useRef(onDirtyChange);
  onDirty.current = onDirtyChange;

  const load = useCallback(async () => {
    setLoadError(null);
    try {
      const card = await api.get('/api/me');
      setSaved(pickCard(card));
      setLimits(card.limits || {});
      setLocked(Boolean(card.locked));
      setReady(Boolean(card.ready));
    } catch (error) {
      setLoadError(explain(error));
    }
  }, [api]);

  useEffect(() => { load(); }, [load]);

  const dirty = Object.values(dirtyItems).some(Boolean);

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

  const markDirty = useCallback((id, value) => {
    setDirtyItems((d) => (Boolean(d[id]) === value ? d : { ...d, [id]: value }));
  }, []);

  if (loadError) {
    return (
      <section className="panel center" role="alert">
        <p>{loadError}</p>
        <button type="button" className="btn" onClick={load}>{TEXT.retry}</button>
      </section>
    );
  }
  if (!saved) return <p className="muted center">{TEXT.loading}</p>;

  // One request per point; the server answers with the whole card.
  const saveItem = async (changes) => {
    try {
      const card = await api.put('/api/me', changes);
      setSaved(pickCard(card));
      setReady(Boolean(card.ready));
    } catch (error) {
      if (error.status === 423) setLocked(true);
      throw error;
    }
  };

  const missing = missingParts(saved, L.labels, L.likesOrDislikes);
  const when = state && state.lock_at ? formatMoment(state.lock_at, { timeZone: state.timezone }) : '';
  const filled = (k) => (saved[k] || '').trim() !== '';
  const steps = [
    ['name', filled('name')],
    ['likes', filled('likes') || filled('dislikes')],
    ['address', ADDRESS_KEYS.every(filled)],
  ];
  const item = (spec, title, note = '') => (
    <CardItem key={spec.id} id={spec.id} title={title} rows={spec.rows} fieldProps={spec.props} note={note}
      saved={saved} limits={limits} locked={locked} onSave={saveItem} onDirty={markDirty} />
  );

  return (
    <div className="bento card-grid">
      <section className="panel cap lit card-head">
        <h2 className="display section-title">{L.title}</h2>
        <ol className="steps" aria-label={L.stepsAria}>
          {steps.map(([key, done]) => (
            <li key={key} className={done ? 'done' : ''}><i aria-hidden="true" />{L.steps[key]}</li>
          ))}
        </ol>
        <p className={ready ? 'readiness ok' : 'readiness'}>
          {missing.length === 0 ? L.ready : L.notReady(missing.join(', '))}
        </p>
      </section>

      {locked ? (
        <section className="notice lock card-note" role="status">
          <strong>🔒 {L.lockedTitle}</strong>
          <p>{when ? L.lockedAt(when) : null} {L.lockedHelp}</p>
        </section>
      ) : (
        <section className="notice hint card-note">
          <strong>{L.hintTitle}</strong>
          <p>{L.hint}</p>
        </section>
      )}

      <div className="card-cols">
        <div className="card-stack">{ABOUT.map((spec) => item(spec, L.labels[spec.id]))}</div>
        {item(ADDRESS, L.addressTitle, L.addressNote)}
      </div>
    </div>
  );
}
