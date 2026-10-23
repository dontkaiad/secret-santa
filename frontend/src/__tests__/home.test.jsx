import { act, render, screen, within } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import App from '../App.jsx';
import Garland, { garlandGeometry } from '../components/Garland.jsx';
import { split } from '../components/Countdown.jsx';
import Home from '../screens/Home.jsx';

const BASE = {
  now: '2026-12-01T10:00:00Z', phase: 'collecting', is_admin: false, event_name: 'Зимний обмен',
  draw_at: null, lock_at: null, gift_deadline: null, budget: '', participants: [],
};

describe('Home', () => {
  it('shows the phase in words', () => {
    render(<Home state={{ ...BASE, phase: 'locked' }} />);
    expect(screen.getByRole('heading', { name: 'Карточки закрыты' })).toBeInTheDocument();
  });

  it('has no timer when no draw time is configured', () => {
    render(<Home state={BASE} />);
    expect(screen.queryByRole('timer')).toBeNull();
  });

  it('has no timer once the draw has happened', () => {
    render(<Home state={{ ...BASE, phase: 'drawn', draw_at: '2026-12-02T10:00:00Z' }} />);
    expect(screen.queryByRole('timer')).toBeNull();
  });

  it('lists participants with readiness and counts them', () => {
    const participants = [
      { name: 'Анна', ready: true, is_me: false },
      { name: 'Борис', ready: false, is_me: true },
    ];
    render(<Home state={{ ...BASE, participants }} />);
    expect(screen.getByText('Карточки готовы у 1 из 2')).toBeInTheDocument();
    const list = screen.getByRole('list');
    expect(within(list).getAllByRole('listitem')).toHaveLength(2);
    expect(within(list).getByText('карточка готова')).toBeInTheDocument();
    expect(within(list).getByText('это ты')).toBeInTheDocument();
  });

  it('renders names as plain text, never as markup', () => {
    const evil = '<img src=x onerror=alert(1)>';
    const { container } = render(<Home state={{ ...BASE, participants: [{ name: evil, ready: true, is_me: false }] }} />);
    expect(screen.getByText(evil, { exact: false })).toBeInTheDocument();
    expect(container.querySelector('img')).toBeNull();
  });
});

describe('Countdown follows the server clock, not the phone', () => {
  beforeEach(() => { vi.useFakeTimers(); });
  afterEach(() => { vi.useRealTimers(); });

  it.each([
    ['phone is hours ahead', '2026-12-01T18:00:00Z'],
    ['phone is a day behind', '2026-11-30T10:00:00Z'],
    ['phone is right', '2026-12-01T10:00:00Z'],
  ])('%s', (_, phoneNow) => {
    vi.setSystemTime(new Date(phoneNow));
    const state = { ...BASE, draw_at: '2026-12-03T14:17:33Z' };   // server: 2d 4h 17m 33s away
    render(<Home state={state} />);
    const board = screen.getByRole('timer');
    expect(board).toHaveTextContent('02дн04ч17мин33сек');
  });

  it('keeps counting down every second', () => {
    vi.setSystemTime(new Date('2026-12-01T10:00:00Z'));
    render(<Home state={{ ...BASE, draw_at: '2026-12-01T10:01:00Z' }} />);
    expect(screen.getByRole('timer')).toHaveTextContent('00дн00ч01мин00сек');
    act(() => { vi.advanceTimersByTime(5000); });
    expect(screen.getByRole('timer')).toHaveTextContent('00дн00ч00мин55сек');
  });

  it('says it is about to start when the time has passed', () => {
    vi.setSystemTime(new Date('2026-12-01T10:00:00Z'));
    render(<Home state={{ ...BASE, draw_at: '2026-12-01T09:00:00Z' }} />);
    expect(screen.queryByRole('timer')).toBeNull();
    expect(screen.getByText(/Вот-вот начнём/)).toBeInTheDocument();
  });

  it('splits milliseconds into parts', () => {
    expect(split(((2 * 24 + 4) * 3600 + 17 * 60 + 33) * 1000)).toEqual({ days: 2, hours: 4, minutes: 17, seconds: 33 });
    expect(split(-5000)).toEqual({ days: 0, hours: 0, minutes: 0, seconds: 0 });
  });
});

describe('Garland', () => {
  it('puts every bulb inside the screen and fills any width', () => {
    for (const width of [320, 360, 768, 1440]) {
      const rows = [
        { y: 4, sag: 22, segment: 100, offset: 0, bulbs: 3, scale: 1 },
        { y: 30, sag: 15, segment: 76, offset: -34, bulbs: 2, scale: 0.78 },
      ];
      for (const row of rows) {
        const { d, bulbs } = garlandGeometry(width, row);
        expect(d.startsWith('M')).toBe(true);
        expect(bulbs.length).toBeGreaterThan(width / 120);
        for (const b of bulbs) {
          expect(b.x).toBeGreaterThan(-10);
          expect(b.x).toBeLessThan(width + 10);
          expect(b.y).toBeGreaterThanOrEqual(row.y);
          expect(b.y).toBeLessThanOrEqual(row.y + row.sag + 0.01);   // sags downward, never above the wire ends
        }
      }
    }
  });

  it('is decorative and carries no inline styles', () => {
    const { container } = render(<Garland />);
    const svg = container.querySelector('svg');
    expect(svg).toHaveAttribute('aria-hidden', 'true');
    expect(container.querySelectorAll('[style]')).toHaveLength(0);
  });
});

describe('the whole app under a strict CSP', () => {
  it('renders without a single inline style attribute', async () => {
    const api = { get: async () => ({ ...BASE, draw_at: '2026-12-03T10:00:00Z', is_admin: true,
      participants: [{ name: 'Анна', ready: true, is_me: true }] }) };
    const { container } = render(<App api={api} />);
    await screen.findByRole('heading', { level: 1, name: 'Зимний обмен' });
    expect(container.querySelectorAll('[style]')).toHaveLength(0);
  });
});
