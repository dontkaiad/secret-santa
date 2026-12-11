import { useCallback, useEffect, useState } from 'react';
import { api as defaultApi } from '../api.js';
import { formatMoment } from '../format.js';
import { TEXT } from '../text.js';
import PickupLine from './PickupLine.jsx';
import TrackingLine from './TrackingLine.jsx';

const I = TEXT.incoming;

// "A gift was sent to you": what GET /api/gift says about the gift that is coming to THIS person, and nothing
// about who sends it. Shown only when the server says sent === true. Before that there is no block at all,
// not even a "not yet": it renders nothing, and it does not even ask before the draw.
export default function IncomingGift({ state, api = defaultApi }) {
  const [gift, setGift] = useState(null);
  const drawn = state && state.phase === 'drawn';

  const load = useCallback(async () => {
    try {
      setGift(await api.get('/api/gift'));
    } catch {
      setGift(null);                                   // a failed quiet refresh shows nothing new
    }
  }, [api]);

  useEffect(() => {
    if (!drawn) return undefined;
    load();
    const onVisible = () => { if (!document.hidden) load(); };
    document.addEventListener('visibilitychange', onVisible);
    return () => document.removeEventListener('visibilitychange', onVisible);
  }, [drawn, load]);

  if (!drawn || !gift || gift.sent !== true) return null;
  const when = gift.sent_at ? formatMoment(gift.sent_at, { timeZone: state.timezone }) : '';
  return (
    <section className="panel cap lit center incoming" aria-labelledby="incoming-title">
      <h2 id="incoming-title" className="display section-title">{I.title}</h2>
      {when ? <p className="muted">{I.sentAt(when)}</p> : null}
      {gift.tracking ? <TrackingLine value={gift.tracking} /> : <p>{I.noTracking}</p>}
      {gift.pickup ? <PickupLine value={gift.pickup} /> : null}
    </section>
  );
}
