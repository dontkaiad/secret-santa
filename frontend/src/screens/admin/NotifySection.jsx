import { useRef, useState } from 'react';
import { explain, TEXT } from '../../text.js';

const N = TEXT.admin.notify;

export default function NotifySection({ api, status, reload, watch, watching = false }) {
  const [includeUnconfirmed, setIncludeUnconfirmed] = useState(false);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState(null);
  const busyRef = useRef(false);

  const resend = async (kind) => {
    if (busyRef.current) return;
    busyRef.current = true;
    setBusy(true);
    setMessage(null);
    try {
      await api.post('/api/admin/notify/resend', { kind, include_unconfirmed: includeUnconfirmed });
      setMessage({ ok: true, text: N.started });
      watch();
    } catch (error) {
      setMessage({ ok: false, text: explain(error) });
    } finally {
      busyRef.current = false;
      setBusy(false);
      reload();
    }
  };

  const nothing = status.undelivered_count === 0 && status.notifications_unconfirmed === 0;
  return (
    <section className="panel cap admin-notify">
      <h2 className="display section-title">{N.title}</h2>
      {nothing ? <p className="muted">{N.none}</p> : <p>{N.count(status.undelivered_count)}</p>}

      {status.undelivered.length ? (
        <ul className="issues">
          {status.undelivered.map((u, i) => (
            <li key={i}>
              <strong>{u.name}</strong>
              <span className="muted small">{N.kinds[u.kind] || ''} · {N.reasons[u.status] || ''}</span>
            </li>
          ))}
        </ul>
      ) : null}
      {status.undelivered_gift_sent > 0 ? <p className="muted small">{N.giftSent(status.undelivered_gift_sent)}</p> : null}
      {status.notifications_unconfirmed > 0 ? <p className="muted small">{N.unconfirmed(status.notifications_unconfirmed)}</p> : null}

      {status.notifications_enabled && status.draw_done ? (
        <div className="resend">
          <label className="check">
            <input type="checkbox" checked={includeUnconfirmed} onChange={(e) => setIncludeUnconfirmed(e.target.checked)} />
            <span>{N.includeUnconfirmed}</span>
          </label>
          <p className="muted small">{N.includeHelp}</p>
          <button type="button" className="btn ghost block" disabled={busy || watching} onClick={() => resend('draw_done')}>{N.resend}</button>
          {status.undelivered_gift_sent > 0 ? (
            <button type="button" className="btn ghost block gap" disabled={busy || watching} onClick={() => resend('gift_sent')}>{N.resendGift}</button>
          ) : null}
        </div>
      ) : null}
      <div role="status" aria-live="polite">
        {message && message.ok ? <p className="muted small">{message.text}</p> : null}
      </div>
      {message && !message.ok ? <p className="status error" role="alert">{message.text}</p> : null}
    </section>
  );
}
