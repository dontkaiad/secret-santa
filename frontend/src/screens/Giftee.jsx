import { useCallback, useEffect, useRef, useState } from 'react';
import { api as defaultApi } from '../api.js';
import { copyText, formatAddress } from '../address.js';
import ConfirmDialog from '../components/ConfirmDialog.jsx';
import { formatMoment } from '../format.js';
import { trackingUrl } from '../trackingLink.js';
import { explain, TEXT } from '../text.js';

const G = TEXT.giftee;
const TRACKING_MAX = 120;       // the server's limit (TRACKING_MAX in app/routes/public.py)

// The tracking number the giver entered, as plain text (never a link, never markup) with a copy button.
function TrackingLine({ value }) {
  const [copy, setCopy] = useState('idle');           // idle | copied | manual
  const manualRef = useRef(null);
  useEffect(() => {
    if (copy === 'manual' && manualRef.current) manualRef.current.select();
    if (copy !== 'copied') return undefined;
    const timer = setTimeout(() => setCopy('idle'), 3000);
    return () => clearTimeout(timer);
  }, [copy]);
  return (
    <div className="tracking">
      <p className="tracking-line">{`${G.trackingLine} ${value}`}</p>
      <a className="btn" href={trackingUrl(value)} target="_blank" rel="noopener noreferrer">{G.checkParcel}</a>
      <p className="muted small">{G.checkParcelNote}</p>
      <button type="button" className="btn ghost" onClick={async () => setCopy(await copyText(value))}>
        {G.copyTracking}
      </button>
      <p className="status copied" role="status" aria-live="polite">{copy === 'copied' ? G.copied : null}</p>
      {copy === 'manual' ? (
        <input ref={manualRef} className="input" readOnly value={value} aria-label={G.copyManualTitle}
          onFocus={(e) => e.target.select()} />
      ) : null}
    </div>
  );
}

// Everything here comes from GET /api/giftee: the caller's own giftee, nothing
// else. Who gives to the caller is never known to the page. All values are
// rendered as text.
export default function Giftee({ api = defaultApi, state }) {
  const zone = { timeZone: state && state.timezone };      // dates are shown in the site's zone
  const [data, setData] = useState(null);
  const [loadError, setLoadError] = useState(null);
  const [confirming, setConfirming] = useState(false);
  const [sending, setSending] = useState(false);
  const [sendError, setSendError] = useState(null);
  const [tracking, setTracking] = useState('');       // typed in the confirm dialog; kept if the send fails
  const [copy, setCopy] = useState('idle');           // idle | copied | manual
  const sendingRef = useRef(false);
  const manualRef = useRef(null);

  const load = useCallback(async () => {
    try {
      setData(await api.get('/api/giftee'));
      setLoadError(null);
    } catch (error) {
      setLoadError(explain(error));
    }
  }, [api]);

  // On opening the screen, and whenever the tab comes back to the front: the
  // organizer may have corrected the card in the meantime.
  useEffect(() => { load(); }, [load]);
  useEffect(() => {
    const onVisible = () => { if (!document.hidden) load(); };
    document.addEventListener('visibilitychange', onVisible);
    return () => document.removeEventListener('visibilitychange', onVisible);
  }, [load]);

  useEffect(() => {
    if (copy === 'manual' && manualRef.current) manualRef.current.select();
    if (copy !== 'copied') return undefined;
    const timer = setTimeout(() => setCopy('idle'), 3000);
    return () => clearTimeout(timer);
  }, [copy]);

  if (!data) {
    return loadError ? (
      <section className="panel center" role="alert">
        <p>{loadError}</p>
        <button type="button" className="btn" onClick={load}>{TEXT.retry}</button>
      </section>
    ) : <p className="muted center">{TEXT.loading}</p>;
  }

  if (!data.drawn) {
    return (
      <section className="panel cap lit center">
        <h2 className="display section-title">{G.earlyTitle}</h2>
        <p>{G.earlyText}</p>
      </section>
    );
  }
  if (!data.assigned) {
    return (
      <section className="panel cap center">
        <h2 className="display section-title">{G.notAssignedTitle}</h2>
        <p>{G.notAssignedText}</p>
      </section>
    );
  }

  const address = formatAddress(data.address);
  const facts = [
    ['likes', G.likes, data.likes],
    ['dislikes', G.dislikes, data.dislikes],
  ].filter(([, , value]) => (value || '').trim() !== '');
  const isSent = data.gift_status === 'sent';

  const doCopy = async () => setCopy(await copyText(address));

  const markSent = async () => {
    if (sendingRef.current) return;
    sendingRef.current = true;
    setConfirming(false);
    setSending(true);
    setSendError(null);
    try {
      const value = tracking.trim();
      const result = await api.post('/api/giftee/sent', value ? { tracking: value } : {});
      setData((d) => ({ ...d, gift_status: result.gift_status, sent_at: result.sent_at,
        tracking: result.tracking || null }));
    } catch (error) {
      const fields = error && error.data && error.data.fields;
      setSendError(Array.isArray(fields) && fields.includes('tracking') ? G.trackingInvalid : explain(error));
    } finally {
      sendingRef.current = false;
      setSending(false);
    }
  };

  return (
    <>
      <div className={`bento giftee-grid facts-${facts.length}${address ? '' : ' no-address'}`}>
        <section className="panel cap lit hero reveal">
          <p className="muted small">{G.heading}</p>
          <h2 className="display giftee-name">{data.name}</h2>
          {data.card_ready ? null : <p className="notice warn" role="status">{G.notFilled}</p>}
          {!address && !data.card_ready ? <p className="muted small">{G.noAddress}</p> : null}
        </section>

        {facts.map(([key, title, value]) => (
          <section className="panel fact fact-tile" key={key}>
            <h3>{title}</h3>
            <p className="pre">{value}</p>
          </section>
        ))}

        {address ? (
          <section className="panel fact address-tile">
            <h3>{G.address}</h3>
            <p className="pre address-block">{address}</p>
            <button type="button" className="btn ghost" onClick={doCopy}>{G.copy}</button>
            <p className="status copied" role="status" aria-live="polite">{copy === 'copied' ? G.copied : null}</p>
            {copy === 'manual' ? (
              <div className="manual-copy">
                <p className="muted small">{G.copyManualText}</p>
                <textarea ref={manualRef} className="input" readOnly rows={Math.max(3, address.split('\n').length)}
                  value={address} aria-label={G.copyManualTitle} onFocus={(e) => e.target.select()} />
              </div>
            ) : null}
          </section>
        ) : null}

        <div className="side-stack">
          {data.budget || data.gift_deadline ? (
            <section className="panel terms-tile">
              <dl className="terms">
                {data.budget ? (<><dt>{G.budget}</dt><dd>{data.budget}</dd></>) : null}
                {data.gift_deadline ? (<><dt>{G.deadline}</dt><dd>{formatMoment(data.gift_deadline, zone)}</dd></>) : null}
              </dl>
            </section>
          ) : null}

          <section className="panel cap center cta-tile">
            {isSent ? (
              <>
                <p className="sent-badge">{G.sent}</p>
                {data.sent_at ? <p className="muted small">{G.sentAt(formatMoment(data.sent_at, zone))}</p> : null}
                {data.tracking ? <TrackingLine value={data.tracking} /> : null}
                <p>{G.sentThanks}</p>
              </>
            ) : (
              <>
                <button type="button" className="btn block" disabled={sending} onClick={() => setConfirming(true)}>
                  {sending ? G.sending : G.send}
                </button>
                <p className="status error" role="alert">{sendError}</p>
              </>
            )}
          </section>
        </div>
      </div>

      {confirming ? (
        <ConfirmDialog
          title={G.confirmTitle}
          text={G.confirmText}
          cancelLabel={G.confirmNo}
          confirmLabel={G.confirmYes}
          onCancel={() => setConfirming(false)}
          onConfirm={markSent}
        >
          <div className="field">
            <label htmlFor="tracking">{G.trackingLabel}</label>
            <input id="tracking" className="input" type="text" value={tracking} maxLength={TRACKING_MAX}
              autoComplete="off" autoCapitalize="off" spellCheck={false} aria-describedby="tracking-hint"
              onChange={(e) => setTracking(e.target.value)} />
            <p id="tracking-hint" className="muted small">{G.trackingHint}</p>
          </div>
        </ConfirmDialog>
      ) : null}
    </>
  );
}
