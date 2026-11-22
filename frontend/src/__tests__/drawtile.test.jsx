import { render, screen } from '@testing-library/react';
import { describe, expect, it } from 'vitest';
import { formatMoment } from '../format.js';
import Home from '../screens/Home.jsx';

const STATE = {
  now: '2026-12-01T10:00:00Z', phase: 'collecting', is_admin: false, event_name: 'Зимний обмен',
  draw_at: null, drawn_at: null, lock_at: null, gift_deadline: null, budget: '', participants: [],
};
const tile = (container) => container.querySelector('.draw-tile');

describe('the draw tile on the home screen', () => {
  it('before the draw, with a date: not done yet, and the date is only planned', () => {
    const { container } = render(<Home state={{ ...STATE, draw_at: '2026-12-02T12:00:00Z' }} />);
    expect(screen.getByRole('heading', { name: 'Жеребьёвка: ещё не проводилась' })).toBeInTheDocument();
    expect(tile(container)).toHaveTextContent(`Планируется: ${formatMoment('2026-12-02T12:00:00Z')}`);
    expect(tile(container)).not.toHaveClass('done');
    expect(tile(container).textContent).not.toMatch(/будет/);
  });

  it('before the draw, without a date', () => {
    const { container } = render(<Home state={STATE} />);
    expect(screen.getByRole('heading', { name: 'Жеребьёвка: ещё не проводилась' })).toBeInTheDocument();
    expect(tile(container)).toHaveTextContent('Дата пока не назначена');
    expect(tile(container).textContent).not.toMatch(/Планируется/);
  });

  it('after the draw: done, with the moment it happened and not the planned one', () => {
    const { container } = render(<Home state={{ ...STATE, phase: 'drawn', draw_at: '2026-12-02T12:00:00Z',
      drawn_at: '2026-12-03T09:30:00Z' }} />);
    expect(screen.getByRole('heading', { name: 'Жеребьёвка: проведена' })).toBeInTheDocument();
    expect(tile(container)).toHaveClass('done');
    expect(tile(container)).toHaveTextContent(formatMoment('2026-12-03T09:30:00Z'));
    expect(tile(container).textContent).not.toMatch(/Планируется|ещё не проводилась|Дата пока/);
    expect(screen.queryByRole('timer')).toBeNull();
  });

  it('after the draw with no recorded moment: just "done", no invented date', () => {
    const { container } = render(<Home state={{ ...STATE, phase: 'drawn' }} />);
    expect(screen.getByRole('heading', { name: 'Жеребьёвка: проведена' })).toBeInTheDocument();
    expect(container.querySelector('.draw-when')).toBeNull();
  });

  it('shows the moments in the site zone (Moscow by default) and names it', () => {
    expect(formatMoment('2026-12-03T09:30:00Z')).toMatch(/3 декабря 2026.*12:30 МСК/);
    expect(formatMoment('2026-12-03T09:30:00Z', { timeZone: 'UTC' })).toMatch(/3 декабря 2026.*09:30.*UTC/);
    expect(formatMoment('2026-12-03T09:30:00Z', { timeZone: 'Asia/Tokyo' })).toMatch(/18:30/);
    const { container } = render(<Home state={{ ...STATE, phase: 'drawn', drawn_at: '2026-12-03T09:30:00Z' }} />);
    expect(tile(container).querySelector('.draw-when').textContent).toBe(formatMoment('2026-12-03T09:30:00Z'));
  });

  it('is plain text: markup in a date field is never rendered', () => {
    const evil = '<img src=x onerror=alert(1)>';
    const { container } = render(<Home state={{ ...STATE, phase: 'drawn', drawn_at: evil, draw_at: evil }} />);
    expect(container.querySelector('img')).toBeNull();
    expect(container.querySelector('[onerror]')).toBeNull();
    expect(container.innerHTML).not.toContain('<img');
  });

  it('is the same for everyone: no admin-only data is read from the state', () => {
    const { container: a } = render(<Home state={{ ...STATE, draw_at: '2026-12-02T12:00:00Z', is_admin: true }} />);
    const { container: b } = render(<Home state={{ ...STATE, draw_at: '2026-12-02T12:00:00Z', is_admin: false }} />);
    expect(tile(a).textContent).toBe(tile(b).textContent);
  });
});
