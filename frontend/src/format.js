// Moments arrive from the API in UTC; show them in the viewer's own timezone,
// with the zone named, because friends live in different ones.
export function formatMoment(iso, { locale = 'ru-RU', timeZone } = {}) {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return '';
  return new Intl.DateTimeFormat(locale, {
    day: 'numeric', month: 'long', year: 'numeric', hour: '2-digit', minute: '2-digit',
    timeZoneName: 'short', timeZone,
  }).format(date);
}
