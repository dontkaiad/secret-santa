import { useRef, useState } from 'react';
import ConfirmDialog from '../../components/ConfirmDialog.jsx';
import TypedConfirmDialog from '../../components/TypedConfirmDialog.jsx';
import { explain, TEXT } from '../../text.js';

const R = TEXT.admin.reset;

export default function ResetSection({ api, status, reload }) {
  const [step, setStep] = useState('idle');            // idle | warn | typing
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState(null);
  const busyRef = useRef(false);

  const reset = async () => {
    if (busyRef.current) return;
    busyRef.current = true;
    setBusy(true);
    setStep('idle');
    try {
      await api.post('/api/admin/reset', { confirm: true });
      setMessage({ ok: true, text: R.done });
    } catch (error) {
      setMessage({ ok: false, text: explain(error) });
    } finally {
      busyRef.current = false;
      setBusy(false);
      reload();
    }
  };

  if (!status.draw_done) {
    return message && message.ok ? (
      <section className="panel"><p className="sent-badge">{message.text}</p></section>
    ) : null;
  }
  return (
    <section className="panel danger-zone admin-reset">
      <h2 className="display section-title">{R.title}</h2>
      <button type="button" className="btn ghost block" disabled={busy} onClick={() => setStep('warn')}>
        {R.button}
      </button>
      {message && !message.ok ? <p className="status error" role="alert">{message.text}</p> : null}

      {step === 'warn' ? (
        <ConfirmDialog
          title={R.dialogTitle}
          text={(
            <>
              {R.always}
              {status.announced > 0 ? <span className="line">{R.announced(status.announced)}</span> : null}
              {status.gifts_sent > 0 ? <span className="line">{R.sent(status.gifts_sent)}</span> : null}
            </>
          )}
          cancelLabel={R.cancel} confirmLabel={R.next}
          onCancel={() => setStep('idle')} onConfirm={() => setStep('typing')} />
      ) : null}
      {step === 'typing' ? (
        <TypedConfirmDialog title={R.typedTitle} text={R.typedText} word={R.word}
          confirmLabel={R.confirm} cancelLabel={R.cancel}
          onCancel={() => setStep('idle')} onConfirm={reset} />
      ) : null}
    </section>
  );
}
