import { render, screen } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { formatMoment } from '../format.js';
import Giftee from '../screens/Giftee.jsx';
import Home from '../screens/Home.jsx';
import MyCard from '../screens/MyCard.jsx';

// Every date on the site is shown in the zone the server names (Moscow by default), whatever
// zone the viewer's browser is in. Node honours a changed process.env.TZ at once, so these
// tests really run "in" another browser zone; the first assertion of each proves it took effect.
const BROWSER_ZONES = ['UTC', 'America/New_York', 'Asia/Tokyo'];
const ORIGINAL_TZ = process.env.TZ;
const inBrowserZone = (zone) => {
  process.env.TZ = zone;
  expect(Intl.DateTimeFormat().resolvedOptions().timeZone).toBe(zone);
};
afterEach(() => {
  if (ORIGINAL_TZ === undefined) delete process.env.TZ; else process.env.TZ = ORIGINAL_TZ;
});

const PLAN = '2026-12-02T12:00:00Z';       // 15:00 in Moscow
const DONE = '2026-12-03T09:30:00Z';       // 12:30 in Moscow
const DEADLINE = '2026-12-20T20:30:00Z';   // 23:30 in Moscow, still the same day there
const SENT = '2026-12-20T21:30:00Z';       // 00:30 on the NEXT day in Moscow: the date must follow the zone too
const STATE = {
  now: '2026-12-01T10:00:00Z', phase: 'collecting', is_admin: false, event_name: 'Зимний обмен',
  draw_at: PLAN, drawn_at: null, lock_at: PLAN, gift_deadline: DEADLINE, budget: '', participants: [],
};
const CARD = {
  drawn: true, assigned: true, name: 'Вера', card_ready: true, likes: 'чай', dislikes: '',
  address: { fio: 'Имя', country: 'Страна', city: 'Город', zip: '1', line: 'улица', phone: '1' },
  budget: '', gift_deadline: DEADLINE, gift_status: 'sent', sent_at: SENT,
};
const MY_CARD = { name: 'Борис', likes: 'чай', dislikes: '', addr_fio: 'Б', addr_country: 'С', addr_city: 'Г',
  addr_zip: '1', addr_line: 'у', addr_phone: '1', ready: true, locked: true, limits: {} };
const cardApi = (data) => ({ get: vi.fn(async () => data), post: vi.fn() });
const myCardApi = () => ({ get: vi.fn(async () => MY_CARD), put: vi.fn() });

describe.each(BROWSER_ZONES)('with the browser in %s', (zone) => {
  it('the draw tile (planned) and the deadline tile show Moscow time', () => {
    inBrowserZone(zone);
    const { container } = render(<Home state={STATE} />);
    expect(container.querySelector('.draw-when').textContent).toBe('Планируется: 2 декабря 2026 г. в 15:00 МСК');
    expect(container.querySelector('.fact-big.date').textContent).toBe('20 декабря 2026 г. в 23:30 МСК');
  });

  it('the draw tile (done) shows the Moscow time of the draw', () => {
    inBrowserZone(zone);
    const { container } = render(<Home state={{ ...STATE, phase: 'drawn', drawn_at: DONE }} />);
    expect(container.querySelector('.draw-when').textContent).toBe('3 декабря 2026 г. в 12:30 МСК');
  });

  it('the card lock shows Moscow time', async () => {
    inBrowserZone(zone);
    render(<MyCard state={STATE} api={myCardApi()} />);
    expect(await screen.findByText(/С 2 декабря 2026 г\. в 15:00 МСК править карточку нельзя\./)).toBeInTheDocument();
  });

  it('the gift deadline and the "marked as sent" moment show Moscow time, date included', async () => {
    inBrowserZone(zone);
    render(<Giftee state={STATE} api={cardApi(CARD)} />);
    expect(await screen.findByText('20 декабря 2026 г. в 23:30 МСК')).toBeInTheDocument();
    expect(screen.getByText('Отмечено 21 декабря 2026 г. в 00:30 МСК')).toBeInTheDocument();
  });

  it('formatMoment itself gives one answer', () => {
    inBrowserZone(zone);
    expect(formatMoment(PLAN)).toBe('2 декабря 2026 г. в 15:00 МСК');
  });
});

describe('the zone label', () => {
  it('is "МСК" for Europe/Moscow, named or by default', () => {
    expect(formatMoment(PLAN, { timeZone: 'Europe/Moscow' })).toMatch(/15:00 МСК$/);
    expect(formatMoment(PLAN)).toMatch(/15:00 МСК$/);
    expect(formatMoment(PLAN, { timeZone: undefined })).toMatch(/15:00 МСК$/);
  });

  it('is the short Intl name for any other zone, and the time moves with it', () => {
    expect(formatMoment(PLAN, { timeZone: 'Asia/Tokyo' })).toBe('2 декабря 2026 г. в 21:00 GMT+9');
    expect(formatMoment(PLAN, { timeZone: 'UTC' })).toBe('2 декабря 2026 г. в 12:00 UTC');
    expect(formatMoment(PLAN, { timeZone: 'Asia/Tokyo' })).not.toMatch(/МСК/);
  });

  it('follows state.timezone on every screen (DISPLAY_TIMEZONE=Asia/Tokyo)', async () => {
    const tokyo = { ...STATE, timezone: 'Asia/Tokyo' };
    const { container, unmount } = render(<Home state={tokyo} />);
    expect(container.querySelector('.draw-when').textContent).toBe('Планируется: 2 декабря 2026 г. в 21:00 GMT+9');
    unmount();
    render(<Giftee state={tokyo} api={cardApi(CARD)} />);
    expect(await screen.findByText('21 декабря 2026 г. в 05:30 GMT+9')).toBeInTheDocument();
    expect(screen.getByText('Отмечено 21 декабря 2026 г. в 06:30 GMT+9')).toBeInTheDocument();
  });

  it('an unknown zone name falls back to Moscow instead of breaking the page', () => {
    expect(formatMoment(PLAN, { timeZone: 'Nope/Zone' })).toBe('2 декабря 2026 г. в 15:00 МСК');
    const { container } = render(<Home state={{ ...STATE, timezone: 'Nope/Zone' }} />);
    expect(container.querySelector('.draw-when').textContent).toBe('Планируется: 2 декабря 2026 г. в 15:00 МСК');
  });

  it('a missing or broken moment stays an empty string', () => {
    expect(formatMoment('garbage')).toBe('');
    expect(formatMoment('', { timeZone: 'Asia/Tokyo' })).toBe('');
  });
});
