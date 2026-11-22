import { useEffect, useRef, useState } from 'react';
import { copyText } from '../address.js';
import { trackingUrl } from '../trackingLink.js';
import { TEXT } from '../text.js';

const G = TEXT.giftee;

// The tracking number the giver entered, as plain text (never a link made from it, never markup), a copy button and a link to follow the parcel.
// Shown to the giver (what they entered) and to the receiver (the block "a gift was sent to you").
export default function TrackingLine({ value }) {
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
