import { useRef, useState } from 'react';
import ConfirmDialog from '../../components/ConfirmDialog.jsx';
import TypedConfirmDialog from '../../components/TypedConfirmDialog.jsx';
import { explain, TEXT } from '../../text.js';

const D = TEXT.admin.draw;
const M = TEXT.admin.mailing;

export function MailingLine({ status }) {
  if (!status.notifications_enabled) return <p className="muted small">{M.off}</p>;
  return (
    <p className="muted small">
      {M.progress(status.announced, status.participants_total)}
      {status.undelivered_count > 0 ? `, ${M.failed(status.undelivered_count)}` : ''}
    </p>
  );
}

export default function DrawSection({ api, status, reload, watch }) {
  const [step, setStep] = useState('idle');            // idle | typing | incomplete
  const [incomplete, setIncomplete] = useState([]);
  const [busy, setBusy] = useState(false);
  const [result, setResult] = useState(null);
  const busyRef = useRef(false);

  const run = async (force) => {
    if (busyRef.current) return;
    busyRef.current = true;
    setBusy(true);
    setStep('idle');
    setResult(null);
    try {
      await api.post('/api/admin/draw', { force });
      setResult({ kind: 'done', forced: force });
      watch();
    } catch (error) {
      if (!force && error.status === 409 && error.code === 'incomplete_cards') {
        setIncomplete((error.data && error.data.incomplete) || []);
        setStep('incomplete');
      } else {
        setResult({ kind: 'error', message: explain(error) });
      }
    } finally {
      busyRef.current = false;
      setBusy(false);
      reload();
    }
  };

  const canRun = status.can_run_draw && !busy;
  const why = status.draw_done ? D.alreadyDone : (!status.can_run_draw ? D.notYet : null);

  return (
    <section className="panel cap admin-draw">
      <h2 className="display section-title">{D.title}</h2>
      <button type="button" className="btn block" disabled={!canRun} onClick={() => setStep('typing')}>
        {busy ? D.running : D.run}
      </button>
      {why ? <p className="muted small">{why}</p> : null}
      <div role="status" aria-live="polite">
        {result && result.kind === 'done' && status.draw_done ? (
          <>
            <p className="sent-badge">{result.forced ? D.doneForced : D.done}</p>
            <MailingLine status={status} />
          </>
        ) : null}
      </div>
      {result && result.kind === 'error' ? <p className="status error" role="alert">{result.message}</p> : null}

      {step === 'typing' ? (
        <TypedConfirmDialog title={D.dialogTitle} text={D.dialogText} word={D.word}
          confirmLabel={D.confirm} cancelLabel={D.cancel}
          onCancel={() => setStep('idle')} onConfirm={() => run(false)} />
      ) : null}
      {step === 'incomplete' ? (
        <ConfirmDialog
          title={D.forceTitle}
          text={(
            <>
              {D.forceText}
              <ul className="names">{incomplete.map((n, i) => <li key={i}>{n}</li>)}</ul>
            </>
          )}
          cancelLabel={D.forceCancel} confirmLabel={D.forceConfirm}
          onCancel={() => setStep('idle')} onConfirm={() => run(true)} />
      ) : null}
    </section>
  );
}
