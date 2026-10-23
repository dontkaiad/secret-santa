import { useCallback, useEffect, useRef, useState } from 'react';
import { api as defaultApi } from '../api.js';
import { explain, TEXT } from '../text.js';
import DrawSection from './admin/DrawSection.jsx';
import EditCardSection from './admin/EditCardSection.jsx';
import NotifySection from './admin/NotifySection.jsx';
import ResetSection from './admin/ResetSection.jsx';

const A = TEXT.admin;

// Organizer page. Everything here is counts, names and settings: nothing about who
// gives to whom is ever received, so nothing can be shown.
export default function Admin({ state, api = defaultApi, pollMs = 1500, pollTimes = 8 }) {
  const [status, setStatus] = useState(null);
  const [error, setError] = useState(null);
  const [watching, setWatching] = useState(false);   // counters are being re-read after a mailing
  const timer = useRef(null);

  const load = useCallback(async () => {
    try {
      setStatus(await api.get('/api/admin/status'));
      setError(null);
    } catch (e) {
      setError(explain(e));
    }
  }, [api]);

  useEffect(() => { load(); }, [load]);
  useEffect(() => {
    const onVisible = () => { if (!document.hidden) load(); };
    document.addEventListener('visibilitychange', onVisible);
    return () => document.removeEventListener('visibilitychange', onVisible);
  }, [load]);
  useEffect(() => () => clearInterval(timer.current), []);

  // Messages go out in the background: look at the counters again for a little while.
  const watch = useCallback(() => {
    clearInterval(timer.current);
    setWatching(true);
    let n = 0;
    timer.current = setInterval(() => {
      n += 1;
      load();
      if (n >= pollTimes) {
        clearInterval(timer.current);
        setWatching(false);
      }
    }, pollMs);
  }, [load, pollMs, pollTimes]);

  if (!status) {
    return error ? (
      <section className="panel center" role="alert">
        <p>{error}</p>
        <button type="button" className="btn" onClick={load}>{TEXT.retry}</button>
      </section>
    ) : <p className="muted center">{TEXT.loading}</p>;
  }

  const phaseTitle = TEXT.home.phases[status.phase]?.title || '';
  return (
    <div className="bento admin-grid">
      {!status.notifications_enabled ? <section className="notice warn" role="alert">{A.notificationsOff}</section> : null}
      {!state || !state.lock_at ? <section className="notice warn" role="alert">{A.noLock}</section> : null}

      <section className="panel cap lit admin-head">
        <h2 className="display section-title">{A.title}</h2>
        <p className="phase-line"><strong>{phaseTitle}</strong></p>
        <p>{status.draw_done ? A.drawState.done : A.drawState.notYet}</p>
        <p className="muted">{A.counters(status.participants_total, status.participants_ready)}</p>
        <h3 className="mini-title">{A.incompleteTitle}</h3>
        {status.incomplete.length ? (
          <ul className="names">{status.incomplete.map((n, i) => <li key={i}>{n}</li>)}</ul>
        ) : <p className="muted">{A.allReady}</p>}
      </section>

      <DrawSection api={api} status={status} reload={load} watch={watch} />
      <NotifySection api={api} status={status} reload={load} watch={watch} watching={watching} />
      <EditCardSection api={api} status={status} reload={load} />
      <ResetSection api={api} status={status} reload={load} />
    </div>
  );
}
