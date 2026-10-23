import { act, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import App from '../App.jsx';
import { ApiError } from '../api.js';
import Admin from '../screens/Admin.jsx';
import { normalizeWord, sameWord } from '../words.js';

const LIMITS = { name: 100, likes: 1000, dislikes: 1000, addr_fio: 200, addr_country: 100,
  addr_city: 100, addr_zip: 20, addr_line: 300, addr_phone: 40 };
const PEOPLE = [
  { id: 1001, name: 'Анна', ready: true }, { id: 1002, name: 'Борис', ready: true },
  { id: 1003, name: 'Вера', ready: false }, { id: 1004, name: 'Глеб', ready: true },
  { id: 1005, name: 'Дина', ready: false },
];
const STATUS = {
  phase: 'locked', draw_done: false, can_run_draw: true, participants_total: 5, participants_ready: 3,
  incomplete: ['Вера', 'Дина'], participants: PEOPLE, limits: LIMITS, announced: 0,
  gifts_sent: 0, gifts_total: 0, notifications_enabled: true, undelivered: [], undelivered_gift_sent: 0,
  undelivered_count: 0, notifications_unconfirmed: 0,
};
const DRAWN = { ...STATUS, phase: 'drawn', draw_done: true, can_run_draw: false, announced: 5, gifts_sent: 2, gifts_total: 5 };
const STATE = { now: '2026-12-01T10:00:00Z', lock_at: '2026-12-01T09:00:00Z', phase: 'locked', is_admin: true,
  event_name: 'Зимний обмен', participants: [] };

// A fake server: GET /api/admin/status returns the current status; posts/puts go to handlers.
function makeApi(status = STATUS, handlers = {}) {
  const api = {
    status: { ...status },
    get: vi.fn(async (path) => {
      if (path === '/api/admin/status') return api.status;
      throw new Error(`unexpected GET ${path}`);
    }),
    post: vi.fn(async (path, body) => (handlers[path] ? handlers[path](body, api) : { ok: true })),
    put: vi.fn(async (path, body) => (handlers[path] ? handlers[path](body, api) : { updated_fields: [] })),
  };
  return api;
}
const FORBIDDEN = /giver|receiver|\bпар(а|ы|у|е|ой|ами|ах)?\b/i;
const bodyText = () => document.body.textContent;
const types = async (el, text) => userEvent.type(el, text);
const openDraw = async () => userEvent.click(await screen.findByRole('button', { name: 'Запустить жеребьёвку' }));

describe('words', () => {
  it.each(['ЖЕРЕБЬЁВКА', 'жеребьёвка', 'Жеребьевка', 'ЖЕРЕБЬЕВКА', '  жеребьевка  '])('accepts %s', (w) => {
    expect(sameWord(w, 'ЖЕРЕБЬЁВКА')).toBe(true);
  });
  it.each(['', 'жеребьёвк', 'жеребьёвкаа', 'жереб ьёвка', 'сброс'])('rejects %s', (w) => {
    expect(sameWord(w, 'ЖЕРЕБЬЁВКА')).toBe(false);
  });
  it('treats сброс in any case the same', () => {
    expect(sameWord('Сброс', 'СБРОС')).toBe(true);
    expect(normalizeWord(' Ёж ')).toBe('еж');
  });
});

describe('Admin: access', () => {
  it('has no tab for non-admins', async () => {
    const api = { get: vi.fn(async () => ({ ...STATE, is_admin: false })) };
    render(<App api={api} />);
    await screen.findByRole('heading', { level: 1, name: 'Зимний обмен' });
    expect(screen.queryByRole('button', { name: 'Админка' })).toBeNull();
  });

  it('has the tab for admins', async () => {
    const api = { get: vi.fn(async (p) => (p === '/api/state' ? STATE : STATUS)), post: vi.fn(), put: vi.fn() };
    render(<App api={api} />);
    await userEvent.click(await screen.findByRole('button', { name: 'Админка' }));
    expect(await screen.findByRole('heading', { name: 'Организатор' })).toBeInTheDocument();
  });

  it('shows only a plain refusal if the server says this is not an admin', async () => {
    const api = { get: vi.fn(async () => { throw new ApiError(403, 'not_admin'); }) };
    render(<Admin state={STATE} api={api} />);
    expect(await screen.findByText('Эта страница только для организатора.')).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Запустить жеребьёвку' })).toBeNull();
  });

  it('retries a failed load in plain words', async () => {
    const api = makeApi();
    api.get.mockRejectedValueOnce(new ApiError(500, 'internal_8841'));
    render(<Admin state={STATE} api={api} />);
    expect(await screen.findByText(/Что-то пошло не так/)).toBeInTheDocument();
    expect(bodyText()).not.toMatch(/8841|internal/);
    await userEvent.click(screen.getByRole('button', { name: 'Попробовать ещё раз' }));
    expect(await screen.findByRole('heading', { name: 'Организатор' })).toBeInTheDocument();
  });
});

describe('Admin: status', () => {
  it('shows phase, counters and the names of unfilled cards', async () => {
    render(<Admin state={STATE} api={makeApi()} />);
    expect(await screen.findByText('Карточки закрыты')).toBeInTheDocument();
    expect(screen.getByText('Жеребьёвка ещё не проводилась')).toBeInTheDocument();
    expect(screen.getByText('Участников: 5 · карточек готово: 3 из 5')).toBeInTheDocument();
    const list = screen.getByText('Карточка не заполнена').nextElementSibling;
    expect(within(list).getAllByRole('listitem').map((li) => li.textContent)).toEqual(['Вера', 'Дина']);
  });

  it('says so when every card is ready', async () => {
    render(<Admin state={STATE} api={makeApi({ ...STATUS, incomplete: [], participants_ready: 5 })} />);
    expect(await screen.findByText('Все карточки готовы ✓')).toBeInTheDocument();
  });

  it('warns loudly when notifications are off', async () => {
    render(<Admin state={STATE} api={makeApi({ ...STATUS, notifications_enabled: false })} />);
    expect(await screen.findByText(/Уведомления выключены: токен бота не задан/)).toBeInTheDocument();
  });

  it('warns when there is no lock time', async () => {
    render(<Admin state={{ ...STATE, lock_at: null }} api={makeApi()} />);
    expect(await screen.findByText(/Замка карточек нет: жеребьёвку можно запустить в любой момент/)).toBeInTheDocument();
  });

  it('has no warnings when everything is configured', async () => {
    render(<Admin state={STATE} api={makeApi()} />);
    await screen.findByRole('heading', { name: 'Организатор' });
    expect(screen.queryByText(/Замка карточек нет|Уведомления выключены/)).toBeNull();
  });

  it('renders names as plain text', async () => {
    const evil = '<img src=x onerror=alert(1)>';
    const { container } = render(<Admin state={STATE} api={makeApi({ ...STATUS, incomplete: [evil],
      participants: [{ id: 1, name: evil, ready: false }],
      undelivered: [{ name: evil, kind: 'draw_done', status: 'blocked' }], undelivered_count: 1 })} />);
    await screen.findByRole('heading', { name: 'Организатор' });
    expect(container.querySelector('img')).toBeNull();
    expect(container.querySelector('[onerror]')).toBeNull();
    expect(container.textContent).toContain(evil);
  });
});

describe('Admin: never shows who gives to whom', () => {
  const states = {
    collecting: { ...STATUS, phase: 'collecting', can_run_draw: false },
    locked: STATUS,
    drawn: DRAWN,
    problems: { ...DRAWN, undelivered: [{ name: 'Вера', kind: 'draw_done', status: 'blocked' }, { name: 'Дина', kind: 'fill_reminder', status: 'failed' }],
      undelivered_gift_sent: 2, undelivered_count: 4, notifications_unconfirmed: 1 },
    off: { ...STATUS, notifications_enabled: false },
  };
  it.each(Object.entries(states))('%s', async (_, status) => {
    const { container } = render(<Admin state={STATE} api={makeApi(status)} />);
    await screen.findByRole('heading', { name: 'Организатор' });
    expect(bodyText()).not.toMatch(FORBIDDEN);
    expect(container.innerHTML).not.toMatch(/100[1-5]/);                      // no ids anywhere in the page
    expect(container.innerHTML).not.toMatch(FORBIDDEN);
  });

  it('also in every dialog, result and error', async () => {
    const api = makeApi(STATUS, {
      '/api/admin/draw': async (body) => {
        if (!body.force) throw new ApiError(409, 'incomplete_cards', { incomplete: ['Вера', 'Дина'], incomplete_count: 2 });
        api.status = DRAWN;
        return { ok: true };
      },
    });
    render(<Admin state={STATE} api={api} />);
    await openDraw();
    expect(bodyText()).not.toMatch(FORBIDDEN);
    await types(screen.getByLabelText(/Введи слово/), 'жеребьевка');
    await userEvent.click(screen.getByRole('button', { name: 'Запустить' }));
    await screen.findByText('Не все карточки заполнены');
    expect(bodyText()).not.toMatch(FORBIDDEN);
    await userEvent.click(screen.getByRole('button', { name: 'Всё равно запустить' }));
    await screen.findByText('Жеребьёвка прошла ✓ (принудительно)');
    expect(bodyText()).not.toMatch(FORBIDDEN);
    await userEvent.click(screen.getByRole('button', { name: 'Сбросить жеребьёвку' }));
    expect(bodyText()).not.toMatch(FORBIDDEN);
  });
});

describe('Admin: running the draw', () => {
  it('is disabled with a reason before the lock, and after it has happened', async () => {
    const { unmount } = render(<Admin state={STATE} api={makeApi({ ...STATUS, phase: 'collecting', can_run_draw: false })} />);
    expect(await screen.findByRole('button', { name: 'Запустить жеребьёвку' })).toBeDisabled();
    expect(screen.getByText('Жеребьёвку можно запустить после закрытия карточек.')).toBeInTheDocument();
    unmount();
    render(<Admin state={STATE} api={makeApi(DRAWN)} />);
    expect(await screen.findByRole('button', { name: 'Запустить жеребьёвку' })).toBeDisabled();
    expect(screen.getByText('Жеребьёвка уже проведена.')).toBeInTheDocument();
  });

  it('needs the word typed: ё/е, case and spaces do not matter, nothing is sent before', async () => {
    const api = makeApi();
    render(<Admin state={STATE} api={api} />);
    await openDraw();
    const go = screen.getByRole('button', { name: 'Запустить' });
    expect(go).toBeDisabled();
    const input = screen.getByLabelText(/Введи слово/);
    await types(input, 'жеребьёвк');
    expect(go).toBeDisabled();
    await types(input, 'а');
    expect(go).toBeEnabled();
    await userEvent.clear(input);
    await types(input, ' ЖЕРЕБЬЕВКА ');
    expect(go).toBeEnabled();
    expect(api.post).not.toHaveBeenCalled();
  });

  it('Escape or "Отмена" sends nothing', async () => {
    const api = makeApi();
    render(<Admin state={STATE} api={api} />);
    await openDraw();
    fireEvent.keyDown(document, { key: 'Escape' });
    expect(screen.queryByRole('dialog')).toBeNull();
    await openDraw();
    await userEvent.click(screen.getByRole('button', { name: 'Отмена' }));
    expect(screen.queryByRole('dialog')).toBeNull();
    expect(api.post).not.toHaveBeenCalled();
  });

  it('a double click (or Enter twice) makes one request, and the result shows no pairs', async () => {
    let release;
    const api = makeApi(STATUS, { '/api/admin/draw': () => new Promise((r) => { release = () => { api.status = DRAWN; r({ ok: true }); }; }) });
    render(<Admin state={STATE} api={api} />);
    await openDraw();
    await types(screen.getByLabelText(/Введи слово/), 'ЖЕРЕБЬЁВКА');
    await userEvent.dblClick(screen.getByRole('button', { name: 'Запустить' }));
    expect(screen.getByRole('button', { name: 'Запускаем…' })).toBeDisabled();
    release();
    expect(await screen.findByText('Жеребьёвка прошла ✓')).toBeInTheDocument();
    expect(api.post.mock.calls.filter(([p]) => p === '/api/admin/draw')).toHaveLength(1);
    expect(api.post).toHaveBeenCalledWith('/api/admin/draw', { force: false });
    expect(screen.getByText(/Сообщения ушли: 5 из 5/)).toBeInTheDocument();
  });

  it('says messages were not sent when notifications are off', async () => {
    const api = makeApi({ ...STATUS, notifications_enabled: false }, { '/api/admin/draw': async (_, a) => { a.status = { ...DRAWN, notifications_enabled: false, announced: 0 }; return { ok: true }; } });
    render(<Admin state={STATE} api={api} />);
    await openDraw();
    await types(screen.getByLabelText(/Введи слово/), 'жеребьевка');
    await userEvent.click(screen.getByRole('button', { name: 'Запустить' }));
    expect(await screen.findByText('Уведомления выключены, сообщения не отправлялись.')).toBeInTheDocument();
  });

  describe('when some cards are not filled in', () => {
    const incompleteThenOk = () => makeApi(STATUS, {
      '/api/admin/draw': async (body, a) => {
        if (!body.force) throw new ApiError(409, 'incomplete_cards', { incomplete: ['Вера', 'Дина'], incomplete_count: 2, message: 'raw server text 77' });
        a.status = DRAWN;
        return { ok: true };
      },
    });
    const start = async () => {
      await openDraw();
      await types(screen.getByLabelText(/Введи слово/), 'жеребьевка');
      await userEvent.click(screen.getByRole('button', { name: 'Запустить' }));
    };

    it('lists the names and asks a second, separate question', async () => {
      const api = incompleteThenOk();
      render(<Admin state={STATE} api={api} />);
      await start();
      const dialog = await screen.findByRole('dialog');
      expect(dialog).toHaveTextContent('Не все карточки заполнены');
      expect(dialog).toHaveTextContent('могут остаться без подопечного');
      expect(within(dialog).getAllByRole('listitem').map((l) => l.textContent)).toEqual(['Вера', 'Дина']);
      expect(bodyText()).not.toMatch(/raw server text|77/);
      expect(api.post).toHaveBeenCalledTimes(1);                                  // only the first, non-forced try so far
      expect(api.post).toHaveBeenLastCalledWith('/api/admin/draw', { force: false });
    });

    it('going back leaves everything untouched', async () => {
      const api = incompleteThenOk();
      render(<Admin state={STATE} api={api} />);
      await start();
      await userEvent.click(await screen.findByRole('button', { name: 'Вернуться' }));
      expect(screen.queryByRole('dialog')).toBeNull();
      expect(api.post).toHaveBeenCalledTimes(1);
      expect(screen.queryByText(/Жеребьёвка прошла/)).toBeNull();
    });

    it('confirming runs it with force, once', async () => {
      const api = incompleteThenOk();
      render(<Admin state={STATE} api={api} />);
      await start();
      await userEvent.dblClick(await screen.findByRole('button', { name: 'Всё равно запустить' }));
      expect(await screen.findByText('Жеребьёвка прошла ✓ (принудительно)')).toBeInTheDocument();
      expect(api.post.mock.calls.map(([, b]) => b.force)).toEqual([false, true]);
    });
  });

  it.each([
    ['too_early', 409, /после закрытия карточек/],
    ['no_solution', 422, /Жеребьёвка с такими настройками невозможна/],
    ['invalid_pinned', 422, /Настройки жеребьёвки не позволяют/],
    ['not_enough_participants', 422, /хотя бы три участника/],
    ['already_done', 409, /уже проведена/],
    ['write_failed', 500, /ничего не изменилось/],
  ])('explains %s in plain words with no codes', async (code, status, words) => {
    const api = makeApi(STATUS, { '/api/admin/draw': async () => { throw new ApiError(status, code, { message: 'RAW 1001:1002' }); } });
    render(<Admin state={STATE} api={api} />);
    await openDraw();
    await types(screen.getByLabelText(/Введи слово/), 'жеребьевка');
    await userEvent.click(screen.getByRole('button', { name: 'Запустить' }));
    expect(await screen.findByRole('alert')).toHaveTextContent(words);
    expect(bodyText()).not.toMatch(new RegExp(`${code}|RAW|1001`));
  });

  it('explains a network failure and lets you try again', async () => {
    let fail = true;
    const api = makeApi(STATUS, { '/api/admin/draw': async (_, a) => { if (fail) throw new ApiError(0, 'network'); a.status = DRAWN; return { ok: true }; } });
    render(<Admin state={STATE} api={api} />);
    await openDraw();
    await types(screen.getByLabelText(/Введи слово/), 'жеребьевка');
    await userEvent.click(screen.getByRole('button', { name: 'Запустить' }));
    expect(await screen.findByText(/Нет связи/)).toBeInTheDocument();
    fail = false;
    await openDraw();
    await types(screen.getByLabelText(/Введи слово/), 'жеребьевка');
    await userEvent.click(screen.getByRole('button', { name: 'Запустить' }));
    expect(await screen.findByText('Жеребьёвка прошла ✓')).toBeInTheDocument();
  });
});

describe('Admin: reset', () => {
  it('is absent before the draw', async () => {
    render(<Admin state={STATE} api={makeApi()} />);
    await screen.findByRole('heading', { name: 'Организатор' });
    expect(screen.queryByRole('button', { name: 'Сбросить жеребьёвку' })).toBeNull();
  });

  it('warns with counts only, then needs a second confirmation with the word', async () => {
    const api = makeApi(DRAWN, { '/api/admin/reset': async (_, a) => { a.status = STATUS; return { ok: true }; } });
    render(<Admin state={STATE} api={api} />);
    await userEvent.click(await screen.findByRole('button', { name: 'Сбросить жеребьёвку' }));
    const first = screen.getByRole('dialog');
    expect(first).toHaveTextContent('Все назначения будут удалены');
    expect(first).toHaveTextContent('получили сообщение «жеребьёвка прошла» (5)');
    expect(first).toHaveTextContent('Уже отметили «отправил»: 2');
    expect(first).not.toHaveTextContent(/Анна|Борис|Вера|Глеб|Дина/);            // a number, never names
    expect(api.post).not.toHaveBeenCalled();

    await userEvent.click(screen.getByRole('button', { name: 'Продолжить' }));
    const second = screen.getByRole('dialog');
    expect(second).toHaveTextContent('Точно сбросить?');
    const go = within(second).getByRole('button', { name: 'Сбросить' });
    expect(go).toBeDisabled();
    await types(within(second).getByLabelText(/Введи слово/), 'сбро');
    expect(go).toBeDisabled();
    await types(within(second).getByLabelText(/Введи слово/), 'с');
    expect(go).toBeEnabled();
    await userEvent.click(go);
    expect(api.post).toHaveBeenCalledTimes(1);
    expect(api.post).toHaveBeenCalledWith('/api/admin/reset', { confirm: true });
    expect(await screen.findByText('Жеребьёвка сброшена. Можно запускать заново.')).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Сбросить жеребьёвку' })).toBeNull();
    expect(screen.queryByText('Жеребьёвка прошла ✓')).toBeNull();                 // no stale result of the old draw
  });

  it('leaves out the counters that are zero', async () => {
    render(<Admin state={STATE} api={makeApi({ ...DRAWN, announced: 0, gifts_sent: 0 })} />);
    await userEvent.click(await screen.findByRole('button', { name: 'Сбросить жеребьёвку' }));
    const dialog = screen.getByRole('dialog');
    expect(dialog).toHaveTextContent('Все назначения будут удалены');
    expect(dialog).not.toHaveTextContent(/получили сообщение|отметили/);
  });

  it('stopping at either step sends nothing', async () => {
    const api = makeApi(DRAWN);
    render(<Admin state={STATE} api={api} />);
    await userEvent.click(await screen.findByRole('button', { name: 'Сбросить жеребьёвку' }));
    await userEvent.click(screen.getByRole('button', { name: 'Не сбрасывать' }));
    await userEvent.click(screen.getByRole('button', { name: 'Сбросить жеребьёвку' }));
    await userEvent.click(screen.getByRole('button', { name: 'Продолжить' }));
    await userEvent.click(screen.getByRole('button', { name: 'Не сбрасывать' }));
    expect(screen.queryByRole('dialog')).toBeNull();
    expect(api.post).not.toHaveBeenCalled();
  });

  it('explains a failure in plain words', async () => {
    const api = makeApi(DRAWN, { '/api/admin/reset': async () => { throw new ApiError(0, 'network'); } });
    render(<Admin state={STATE} api={api} />);
    await userEvent.click(await screen.findByRole('button', { name: 'Сбросить жеребьёвку' }));
    await userEvent.click(screen.getByRole('button', { name: 'Продолжить' }));
    await types(screen.getByLabelText(/Введи слово/), 'СБРОС');
    await userEvent.click(screen.getByRole('button', { name: 'Сбросить' }));
    expect(await screen.findByText(/Нет связи/)).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Сбросить жеребьёвку' })).toBeEnabled();
  });
});

describe('Admin: correcting a card (write-only)', () => {
  const pick = async (name) => userEvent.selectOptions(await screen.findByLabelText('Участник'), name);
  const SECRET = 'сверхсекретное-новое-значение';

  it('loads nothing about anyone and shows empty fields', async () => {
    const api = makeApi(DRAWN);
    render(<Admin state={STATE} api={api} />);
    await pick('Вера');
    for (const label of ['Как тебя зовут', 'Люблю', 'Не люблю', 'ФИО получателя', 'Страна', 'Город', 'Индекс', 'Адрес', 'Телефон']) {
      expect(screen.getByLabelText(label, { exact: true })).toHaveValue('');
    }
    expect(api.get.mock.calls.map(([p]) => p).every((p) => p === '/api/admin/status')).toBe(true);
  });

  it('options carry names only, not ids', async () => {
    const { container } = render(<Admin state={STATE} api={makeApi()} />);
    await screen.findByLabelText('Участник');
    const options = [...container.querySelectorAll('#edit-who option')];
    expect(options.map((o) => o.textContent)).toEqual(['Выбери участника', 'Анна', 'Борис', 'Вера', 'Глеб', 'Дина']);
    expect(options.map((o) => o.value)).toEqual(['', '0', '1', '2', '3', '4']);
  });

  it('needs a person, a value and the checkbox; then sends only the filled fields', async () => {
    const api = makeApi(DRAWN, { '/api/admin/profiles/1003': async () => ({ updated_fields: ['likes', 'addr_zip'] }) });
    render(<Admin state={STATE} api={api} />);
    const apply = await screen.findByRole('button', { name: 'Применить' });
    expect(apply).toBeDisabled();
    await pick('Вера');
    await types(screen.getByLabelText('Люблю', { exact: true }), SECRET);
    await types(screen.getByLabelText('Индекс'), 'SW1A 1AA');
    expect(apply).toBeDisabled();                                                      // not confirmed yet
    await userEvent.click(screen.getByLabelText('Я понимаю, что старые значения будут заменены'));
    expect(apply).toBeEnabled();
    await userEvent.click(apply);
    expect(api.put).toHaveBeenCalledWith('/api/admin/profiles/1003', { confirm: true, likes: SECRET, addr_zip: 'SW1A 1AA' });
    expect(await screen.findByText('Изменено: Люблю, Индекс')).toBeInTheDocument();
  });

  it('sends only the fields that were touched: never the empty ones, never the old values', async () => {
    const api = makeApi(DRAWN, { '/api/admin/profiles/1003': async () => ({ updated_fields: ['addr_city'] }) });
    render(<Admin state={STATE} api={api} />);
    await screen.findByRole('button', { name: 'Применить' });
    await pick('Вера');
    await types(screen.getByLabelText('Город'), 'Новый город');
    await userEvent.click(screen.getByLabelText(/Я понимаю/));
    await userEvent.click(screen.getByRole('button', { name: 'Применить' }));
    const [, body] = api.put.mock.calls[0];
    expect(body).toEqual({ confirm: true, addr_city: 'Новый город' });
    for (const untouched of ['name', 'likes', 'dislikes', 'addr_fio', 'addr_country', 'addr_zip', 'addr_line', 'addr_phone']) {
      expect(body).not.toHaveProperty(untouched);
    }
  });

  it('a blank or whitespace-only field is not sent, it is not a clear', async () => {
    const api = makeApi(DRAWN, { '/api/admin/profiles/1003': async () => ({ updated_fields: ['likes'] }) });
    render(<Admin state={STATE} api={api} />);
    await screen.findByRole('button', { name: 'Применить' });
    await pick('Вера');
    await types(screen.getByLabelText('Люблю', { exact: true }), SECRET);
    await types(screen.getByLabelText('Не люблю', { exact: true }), '   ');
    await userEvent.click(screen.getByLabelText(/Я понимаю/));
    await userEvent.click(screen.getByRole('button', { name: 'Применить' }));
    expect(api.put).toHaveBeenCalledWith('/api/admin/profiles/1003', { confirm: true, likes: SECRET });
  });

  it('wipes a field only when its clear box is ticked, and then sends exactly that field as empty', async () => {
    const api = makeApi(DRAWN, { '/api/admin/profiles/1003': async () => ({ updated_fields: ['dislikes'] }) });
    render(<Admin state={STATE} api={api} />);
    const apply = await screen.findByRole('button', { name: 'Применить' });
    await pick('Вера');
    await userEvent.click(screen.getByLabelText(/Я понимаю/));
    expect(apply).toBeDisabled();                                               // nothing touched yet
    await userEvent.click(screen.getByLabelText('Очистить поле «Не люблю»'));
    expect(screen.getByLabelText('Не люблю', { exact: true })).toHaveAttribute('readonly');
    expect(apply).toBeEnabled();
    await userEvent.click(apply);
    expect(api.put).toHaveBeenCalledWith('/api/admin/profiles/1003', { confirm: true, dislikes: '' });
    await screen.findByText('Изменено: Не люблю');
    expect(screen.getByLabelText('Очистить поле «Не люблю»')).not.toBeChecked();   // the box does not stay ticked
  });

  it('un-ticking the clear box takes the field back out of the request', async () => {
    const api = makeApi(DRAWN, { '/api/admin/profiles/1003': async () => ({ updated_fields: ['likes'] }) });
    render(<Admin state={STATE} api={api} />);
    await screen.findByRole('button', { name: 'Применить' });
    await pick('Вера');
    await userEvent.click(screen.getByLabelText('Очистить поле «Страна»'));
    await userEvent.click(screen.getByLabelText('Очистить поле «Страна»'));
    await types(screen.getByLabelText('Люблю', { exact: true }), SECRET);
    await userEvent.click(screen.getByLabelText(/Я понимаю/));
    await userEvent.click(screen.getByRole('button', { name: 'Применить' }));
    expect(api.put).toHaveBeenCalledWith('/api/admin/profiles/1003', { confirm: true, likes: SECRET });
  });

  it('keeps the typed values out of the page after saving', async () => {
    const api = makeApi(DRAWN, { '/api/admin/profiles/1003': async () => ({ updated_fields: ['likes'] }) });
    const { container } = render(<Admin state={STATE} api={api} />);
    await pick('Вера');
    await types(screen.getByLabelText('Люблю', { exact: true }), SECRET);
    await userEvent.click(screen.getByLabelText(/Я понимаю/));
    await userEvent.click(screen.getByRole('button', { name: 'Применить' }));
    await screen.findByText('Изменено: Люблю');
    expect(container.textContent).not.toContain(SECRET);
    [...container.querySelectorAll('input, textarea')].filter((e) => e.type !== 'checkbox').forEach((e) => expect(e.value).toBe(''));
    expect(screen.getByLabelText(/Я понимаю/)).not.toBeChecked();
    expect(screen.getByRole('button', { name: 'Применить' })).toBeDisabled();
  });

  it('says nothing changed when the server reports no changed fields', async () => {
    const api = makeApi(DRAWN, { '/api/admin/profiles/1001': async () => ({ updated_fields: [] }) });
    render(<Admin state={STATE} api={api} />);
    await pick('Анна');
    await types(screen.getByLabelText('Страна'), 'Страна');
    await userEvent.click(screen.getByLabelText(/Я понимаю/));
    await userEvent.click(screen.getByRole('button', { name: 'Применить' }));
    expect(await screen.findByText('Ничего не изменилось: такие значения уже стояли.')).toBeInTheDocument();
  });

  it('uses the server limits and never policies phone or postcode formats', async () => {
    render(<Admin state={STATE} api={makeApi()} />);
    await screen.findByLabelText('Участник');
    expect(screen.getByLabelText('Индекс')).toHaveAttribute('maxlength', '20');
    expect(screen.getByLabelText('Телефон')).toHaveAttribute('maxlength', '40');
    expect(screen.getByLabelText('Телефон')).not.toHaveAttribute('pattern');
  });

  it.each([
    ['not_found', 404, /Такого участника нет в списке/],
    ['invalid_request', 422, /Что-то в данных не так/],
    ['no_fields', 422, /хотя бы одно новое значение/],
  ])('explains %s in plain words', async (code, status, words) => {
    const api = makeApi(DRAWN, { '/api/admin/profiles/1002': async () => { throw new ApiError(status, code, { fields: ['likes'] }); } });
    render(<Admin state={STATE} api={api} />);
    await pick('Борис');
    await types(screen.getByLabelText('Люблю', { exact: true }), 'x');
    await userEvent.click(screen.getByLabelText(/Я понимаю/));
    await userEvent.click(screen.getByRole('button', { name: 'Применить' }));
    expect(await screen.findByRole('alert')).toHaveTextContent(words);
    expect(bodyText()).not.toContain(code);
  });
});

describe('Admin: notifications', () => {
  const BAD = { ...DRAWN, undelivered_count: 3, undelivered_gift_sent: 2, notifications_unconfirmed: 1,
    undelivered: [{ name: 'Вера', kind: 'draw_done', status: 'blocked' }, { name: 'Дина', kind: 'fill_reminder', status: 'failed' }] };

  it('lists who did not get what, with the reason in plain words', async () => {
    render(<Admin state={STATE} api={makeApi(BAD)} />);
    expect(await screen.findByText('Не дошло: 3')).toBeInTheDocument();
    const rows = screen.getAllByRole('listitem').filter((li) => /Вера|Дина/.test(li.textContent) && li.querySelector('strong'));
    expect(rows[0]).toHaveTextContent('Верасообщение о жеребьёвке · нужно нажать /start у бота');
    expect(rows[1]).toHaveTextContent('Динанапоминание о карточке · сбой при отправке');
    expect(bodyText()).not.toMatch(/blocked|failed|draw_done|fill_reminder|gift_sent/);
  });

  it('shows only a number for the "gift sent" notices, never names', async () => {
    render(<Admin state={STATE} api={makeApi(BAD)} />);
    expect(await screen.findByText(/Не дошло уведомлений «подарок отправлен»: 2/)).toBeInTheDocument();
    expect(screen.getByText('Без ответа: 1')).toBeInTheDocument();
  });

  it('says all is delivered when nothing is wrong', async () => {
    render(<Admin state={STATE} api={makeApi(DRAWN)} />);
    expect(await screen.findByText('Все сообщения дошли ✓')).toBeInTheDocument();
  });

  it('restarts the mailing: idempotent request, plain-words result, no duplicate on double click', async () => {
    const api = makeApi(BAD, { '/api/admin/notify/resend': async () => ({ ok: true }) });
    render(<Admin state={STATE} api={api} />);
    await userEvent.dblClick(await screen.findByRole('button', { name: 'Перезапустить рассылку' }));
    expect(api.post.mock.calls.filter(([p]) => p === '/api/admin/notify/resend')).toHaveLength(1);
    expect(api.post).toHaveBeenCalledWith('/api/admin/notify/resend', { kind: 'draw_done', include_unconfirmed: false });
    expect(await screen.findByText('Рассылка перезапущена, статус обновляется…')).toBeInTheDocument();
  });

  it('offers unconfirmed recipients behind a checkbox that explains the risk', async () => {
    const api = makeApi(BAD);
    render(<Admin state={STATE} api={api} />);
    expect(await screen.findByText(/получит дубль/)).toBeInTheDocument();
    await userEvent.click(screen.getByLabelText('Включая неподтверждённые'));
    await userEvent.click(screen.getByRole('button', { name: 'Перезапустить рассылку' }));
    expect(api.post).toHaveBeenCalledWith('/api/admin/notify/resend', { kind: 'draw_done', include_unconfirmed: true });
  });

  it('can restart the "gift sent" notices when some failed', async () => {
    const api = makeApi(BAD);
    render(<Admin state={STATE} api={api} />);
    await userEvent.click(await screen.findByRole('button', { name: /Перезапустить уведомления «подарок отправлен»/ }));
    expect(api.post).toHaveBeenCalledWith('/api/admin/notify/resend', { kind: 'gift_sent', include_unconfirmed: false });
  });

  it('has no restart button before the draw or when notifications are off', async () => {
    const { unmount } = render(<Admin state={STATE} api={makeApi(STATUS)} />);
    await screen.findByRole('heading', { name: 'Организатор' });
    expect(screen.queryByRole('button', { name: 'Перезапустить рассылку' })).toBeNull();
    unmount();
    render(<Admin state={STATE} api={makeApi({ ...DRAWN, notifications_enabled: false })} />);
    await screen.findByRole('heading', { name: 'Организатор' });
    expect(screen.queryByRole('button', { name: 'Перезапустить рассылку' })).toBeNull();
  });

  it('explains a failure to restart', async () => {
    const api = makeApi(BAD, { '/api/admin/notify/resend': async () => { throw new ApiError(409, 'notifications_disabled'); } });
    render(<Admin state={STATE} api={api} />);
    await userEvent.click(await screen.findByRole('button', { name: 'Перезапустить рассылку' }));
    expect(await screen.findByRole('alert')).toHaveTextContent('Уведомления не настроены.');
  });
});

describe('Admin: counters keep updating while messages go out', () => {
  beforeEach(() => { vi.useFakeTimers({ shouldAdvanceTime: true }); });
  afterEach(() => { vi.useRealTimers(); });

  it('re-reads the status for a while after a draw', async () => {
    const api = makeApi(STATUS, { '/api/admin/draw': async (_, a) => { a.status = { ...DRAWN, announced: 1 }; return { ok: true }; } });
    render(<Admin state={STATE} api={api} pollMs={1000} pollTimes={3} />);
    await openDraw();
    await types(screen.getByLabelText(/Введи слово/), 'жеребьевка');
    await userEvent.click(screen.getByRole('button', { name: 'Запустить' }));
    expect(await screen.findByText(/Сообщения ушли: 1 из 5/)).toBeInTheDocument();
    api.status = { ...DRAWN, announced: 4 };
    await act(async () => { vi.advanceTimersByTime(1100); });
    expect(await screen.findByText(/Сообщения ушли: 4 из 5/)).toBeInTheDocument();
    const reads = api.get.mock.calls.length;
    await act(async () => { vi.advanceTimersByTime(10000); });
    expect(api.get.mock.calls.length - reads).toBeLessThanOrEqual(3);                    // it stops
  });
});
