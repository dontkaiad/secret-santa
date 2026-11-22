// "Check the parcel": a link to the 17track page for a tracking number. The ONLY place the address is written.
// Scheme, host and path always come from this template; the person's text is added after "#nums=" and only
// through encodeURIComponent, so it can never change where the link goes (no "javascript:", no other host).
// Nothing here is requested by the site itself: the page opens only when the person clicks the link.
export const TRACK_URL_TEMPLATE = 'https://t.17track.net/ru#nums=';

export function trackingUrl(tracking) {
  return TRACK_URL_TEMPLATE + encodeURIComponent(String(tracking));
}
