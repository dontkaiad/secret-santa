import { render, screen, waitFor } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';
import App from '../App.jsx';
import { ApiError, goToLogin } from '../api.js';
import { explain, GENERIC_ERROR } from '../text.js';

const STATE = {
  now: '2026-12-01T10:00:00Z', phase: 'collecting', is_admin: false, event_name: 'Зимний обмен',
  participants: [],
};
const fakeApi = (impl) => ({ get: vi.fn(impl) });

describe('App shell', () => {
  it('sends an unauthenticated visitor to the login page', async () => {
    const redirect = vi.fn(() => true);
    const api = fakeApi(async () => { throw new ApiError(401, 'unauthorized', { login_url: 'https://login.example.test/' }); });
    render(<App api={api} redirect={redirect} />);
    await waitFor(() => expect(redirect).toHaveBeenCalledWith('https://login.example.test/'));
  });

  it('says login is not configured when the server gave no usable login url', async () => {
    const api = fakeApi(async () => { throw new ApiError(401, 'unauthorized', { login_url: '' }); });
    render(<App api={api} redirect={() => false} />);
    expect(await screen.findByText('Вход не настроен')).toBeInTheDocument();
  });

  it('shows the not-on-the-list page on 403 and nothing else', async () => {
    const api = fakeApi(async () => { throw new ApiError(403, 'no_access'); });
    render(<App api={api} />);
    expect(await screen.findByText('Тебя нет в списке')).toBeInTheDocument();
    expect(screen.queryByRole('navigation')).toBeNull();
  });

  it('shows a plain-words error with a retry on other failures', async () => {
    const api = fakeApi(async () => { throw new ApiError(500, 'something_internal_7788'); });
    render(<App api={api} />);
    expect(await screen.findByText(GENERIC_ERROR)).toBeInTheDocument();
    expect(screen.queryByText(/7788|internal/)).toBeNull();
    expect(screen.getByRole('button', { name: 'Попробовать ещё раз' })).toBeInTheDocument();
  });

  it('renders the event name from the server and hides the admin tab for non-admins', async () => {
    render(<App api={fakeApi(async () => STATE)} />);
    expect(await screen.findByRole('heading', { level: 1, name: 'Зимний обмен' })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Главная' })).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Админка' })).toBeNull();
    await waitFor(() => expect(document.title).toContain('Зимний обмен'));     // set by an effect, after the render
  });

  it('shows the admin tab for admins', async () => {
    render(<App api={fakeApi(async () => ({ ...STATE, is_admin: true }))} />);
    expect(await screen.findByRole('button', { name: 'Админка' })).toBeInTheDocument();
  });
});

describe('goToLogin', () => {
  it('appends where to come back to', () => {
    const assign = vi.fn();
    expect(goToLogin('https://login.example.test/', 'https://santa.example.test/x', assign)).toBe(true);
    expect(assign).toHaveBeenCalledWith('https://login.example.test/?next=https%3A%2F%2Fsanta.example.test%2Fx');
  });

  it.each(['javascript:alert(1)', 'data:text/html,hi', 'not a url', '', undefined])(
    'refuses %s', (url) => {
      const assign = vi.fn();
      expect(goToLogin(url, 'https://santa.example.test/', assign)).toBe(false);
      expect(assign).not.toHaveBeenCalled();
    });
});

describe('explain', () => {
  it('maps known codes and hides unknown ones', () => {
    expect(explain({ code: 'profiles_locked' })).toMatch(/закрыты/);
    expect(explain({ code: 'whatever_42' })).toBe(GENERIC_ERROR);
    expect(explain(null)).toBe(GENERIC_ERROR);
  });
});
