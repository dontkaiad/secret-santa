// Moments arrive from the API in UTC and are shown in ONE zone for everybody: the one the server
// names in `state.timezone` (DISPLAY_TIMEZONE, Europe/Moscow by default), never the viewer's own.
// The zone is named next to the time: "МСК" for Moscow, the short Intl name for any other.
export const DEFAULT_TIME_ZONE = 'Europe/Moscow';

const isMoscow = (zone) => String(zone).toLowerCase() === DEFAULT_TIME_ZONE.toLowerCase();

const FORMAT = {
  day: 'numeric', month: 'long', year: 'numeric', hour: '2-digit', minute: '2-digit',
  timeZoneName: 'short',
};

// `timeZone` is always passed explicitly to Intl: an undefined one would mean "the browser's".
// An unknown name (an old browser without the zone) falls back to Moscow instead of breaking the page.
function formatter(locale, timeZone) {
  try {
    return new Intl.DateTimeFormat(locale, { ...FORMAT, timeZone });
  } catch {
    return null;
  }
}

export function formatMoment(iso, { locale = 'ru-RU', timeZone } = {}) {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return '';
  let zone = timeZone || DEFAULT_TIME_ZONE;
  let intl = formatter(locale, zone);
  if (!intl) {
    zone = DEFAULT_TIME_ZONE;
    intl = formatter(locale, zone);
  }
  return intl.formatToParts(date)
    .map((part) => (part.type === 'timeZoneName' && isMoscow(zone) ? 'МСК' : part.value))
    .join('')
    .replace(/[\u202f\u00a0]/g, ' ');   // some ICU builds put a narrow no-break space in the literals
}
