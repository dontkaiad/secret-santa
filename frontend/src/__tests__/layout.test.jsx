import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { describe, expect, it, vi } from 'vitest';
import App from '../App.jsx';
import Giftee from '../screens/Giftee.jsx';
import Home from '../screens/Home.jsx';
import MyCard from '../screens/MyCard.jsx';

// The grid is driven by classes that say how many tiles each side has, so that no
// cell is ever left empty. These tests pin that arithmetic.
const HOME = {
  now: '2026-12-01T10:00:00Z', phase: 'collecting', is_admin: false, event_name: 'Зимний обмен',
  draw_at: null, lock_at: null, gift_deadline: null, budget: '', participants: [],
};
const grid = (container) => container.querySelector('.home-grid');
const tiles = (container) => grid(container).querySelectorAll(':scope > section').length;

describe('Home grid', () => {
  it.each([
    ['title and the draw tile', {}, 'rows-2', 'facts-0', 3],
    ['with a clock', { draw_at: '2026-12-03T10:00:00Z' }, 'rows-3', 'facts-0', 4],
    ['with facts, no clock', { budget: 'до 1500' }, 'rows-3', 'facts-1', 4],
    ['clock and one fact', { draw_at: '2026-12-03T10:00:00Z', budget: 'до 1500' }, 'rows-4', 'facts-1', 5],
    ['clock and two facts', { draw_at: '2026-12-03T10:00:00Z', budget: 'до 1500', gift_deadline: '2026-12-20T09:00:00Z' },
      'rows-4', 'facts-2', 6],
    ['after the draw: no clock', { phase: 'drawn', draw_at: '2026-12-03T10:00:00Z', drawn_at: '2026-12-03T10:05:00Z' },
      'rows-2', 'facts-0', 3],
  ])('%s', (_, extra, rows, facts, count) => {
    const { container } = render(<Home state={{ ...HOME, ...extra }} />);
    expect(grid(container)).toHaveClass(rows, facts);
    expect(tiles(container)).toBe(count);
  });

  it('shows the budget and the deadline only when the organizer set them', () => {
    const { rerender } = render(<Home state={HOME} />);
    expect(screen.queryByText('Бюджет')).toBeNull();
    rerender(<Home state={{ ...HOME, budget: 'до 1500', gift_deadline: '2026-12-20T09:00:00Z' }} />);
    expect(screen.getByText('Бюджет')).toBeInTheDocument();
    expect(screen.getByText('Отправить до')).toBeInTheDocument();
  });
});

describe('the title', () => {
  const title = async (event_name) => {
    const { container } = render(<App api={{ get: async () => ({ ...HOME, event_name }) }} />);
    await screen.findByRole('heading', { level: 1 });
    return container;
  };

  it('is the event name, character for character, as the one h1', async () => {
    const name = 'Укропский Санта 2027';
    const c = await title(name);
    expect(screen.getByRole('heading', { level: 1 })).toHaveTextContent(new RegExp(`^${name}$`));
    expect(screen.getAllByRole('heading', { level: 1 })).toHaveLength(1);
    expect(c.querySelector('h1').textContent).toBe(name);
    expect(c.querySelector('h1')).toHaveClass('display');            // Lobster and gold, like every title
  });

  it('is not trimmed, rebuilt or re-cased', async () => {
    const odd = 'ёлка-ПАЛКА  «№1» & <3';
    const c = await title(odd);
    expect(c.querySelector('h1').textContent).toBe(odd);
  });

  it.each(['', undefined, null])('falls back to «Тайный Санта» when the name is %j', async (value) => {
    const c = await title(value);
    expect(c.querySelector('h1').textContent).toBe('Тайный Санта');
  });

  it('has no second line under it: no caption, no second heading for the event', async () => {
    const c = await title('Зимний обмен');
    expect(c.querySelector('.event-name')).toBeNull();
    expect(c.querySelector('header.top').children).toHaveLength(1);
    expect(screen.queryAllByText('Зимний обмен')).toHaveLength(1);    // once: in the h1
    expect(screen.queryByText('Тайный Санта')).toBeNull();
  });

  it('is text only: markup in the name is never rendered', async () => {
    const evil = '<img src=x onerror=alert(1)>Санта';
    const c = await title(evil);
    expect(c.querySelector('img')).toBeNull();
    expect(c.querySelector('[onerror]')).toBeNull();
    expect(c.querySelector('h1').textContent).toBe(evil);
  });

  it('can be very long: one unbroken word is allowed to break instead of widening the page', async () => {
    const long = 'Супердлиннейшее'.repeat(8);
    const c = await title(long);
    expect(c.querySelector('h1').textContent).toBe(long);
    expect(c.querySelectorAll('[style]')).toHaveLength(0);
  });
});

const GIFTEE = {
  drawn: true, assigned: true, name: 'Вера', likes: 'чай', dislikes: 'лакрица', card_ready: true,
  address: { fio: 'Имя', country: 'Страна', city: 'Город', zip: '000', line: 'Улица 1', phone: '+0' },
  budget: 'до 1500', gift_deadline: '2026-12-20T09:00:00Z', gift_status: 'pending',
};
const giftee = async (data) => {
  const api = { get: vi.fn(async () => data), post: vi.fn() };
  const view = render(<Giftee api={api} />);
  await screen.findByRole('heading', { name: 'Вера' });
  return view.container.querySelector('.giftee-grid');
};

describe('Giftee grid', () => {
  it('keeps the budget tile and the send tile in one stack beside the address', async () => {
    const g = await giftee(GIFTEE);
    expect(g).toHaveClass('facts-2');
    expect(g).not.toHaveClass('no-address');
    const stack = g.querySelector(':scope > .side-stack');
    expect(stack.querySelectorAll(':scope > section')).toHaveLength(2);
  });

  it('lets the single fact take the whole row', async () => {
    expect(await giftee({ ...GIFTEE, dislikes: '' })).toHaveClass('facts-1');
  });

  it('puts the side tiles in a row when there is no address yet', async () => {
    const g = await giftee({ ...GIFTEE, address: { fio: '', country: '', city: '', zip: '', line: '', phone: '' }, card_ready: false });
    expect(g).toHaveClass('no-address');
  });
});

describe('My card layout', () => {
  const LIMITS = { name: 100, likes: 1000, dislikes: 1000, addr_fio: 200, addr_country: 100, addr_city: 100,
    addr_zip: 20, addr_line: 300, addr_phone: 40 };
  const CARD = { name: 'Борис', likes: 'чай', dislikes: '', addr_fio: 'Имя', addr_country: 'Страна', addr_city: 'Город',
    addr_zip: '000', addr_line: 'Улица 1', addr_phone: '+0', ready: true, locked: false, limits: LIMITS };
  const STATE = { now: '2026-12-01T10:00:00Z', lock_at: '2026-12-02T12:00:00Z' };
  const open = async () => {
    const api = { get: vi.fn(async () => CARD), put: vi.fn() };
    const view = render(<MyCard state={STATE} api={api} />);
    await screen.findByText('Борис');
    return view.container;
  };

  it('has a header on the whole width, then a stack of three tiles beside one address tile', async () => {
    const c = await open();
    const grid2 = c.querySelector('.card-grid');
    expect(grid2.querySelector(':scope > .card-head')).not.toBeNull();
    expect(grid2.querySelector(':scope > .card-note')).not.toBeNull();
    const cols = grid2.querySelector(':scope > .card-cols');
    expect(cols.querySelectorAll(':scope > .card-stack > .item')).toHaveLength(3);
    expect(cols.querySelectorAll(':scope > .item')).toHaveLength(1);              // the address
    expect(cols.querySelector(':scope > .item')).toHaveTextContent('Адрес увидит только тот');
  });

  it('lays the address fields out as: full name, country + city + postcode, address, phone', async () => {
    const c = await open();
    await userEvent.click(screen.getByRole('button', { name: 'Изменить: Адрес получателя' }));
    const form = c.querySelector('.card-cols > .item form');
    const rows = [...form.children].filter((el) => el.matches('.field, .row3'));
    expect(rows.map((el) => (el.matches('.row3') ? el.querySelectorAll('input').length : 1))).toEqual([1, 3, 1, 1]);
    const row3 = form.querySelector('.row3');
    expect([...row3.querySelectorAll('label')].map((l) => l.textContent)).toEqual(['Страна', 'Город', 'Индекс']);
  });
});
