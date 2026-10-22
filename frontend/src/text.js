// All interface text lives here. Event name, budget and dates come from the API.

export const TEXT = {
  appName: 'Тайный Санта',
  loading: 'Загружаем…',
  tabs: { home: 'Главная', card: 'Карточка', giftee: 'Подопечный', admin: 'Админка' },
  phases: {
    collecting: 'Сбор карточек',
    locked: 'Карточки закрыты',
    drawn: 'Жеребьёвка прошла',
  },
  noAccess: {
    title: 'Тебя нет в списке',
    body: 'У этого аккаунта нет доступа к игре. Напиши организатору, он добавит.',
  },
  loginMissing: {
    title: 'Вход не настроен',
    body: 'Не получилось отправить тебя на страницу входа. Напиши организатору.',
  },
  home: {
    phases: {
      collecting: {
        title: 'Сбор карточек',
        text: 'Пока за окном метёт, заполни карточку: Санте надо знать, чем тебя порадовать.',
      },
      locked: {
        title: 'Карточки закрыты',
        text: 'Тсс… организатор уже греет жребий в ладонях. Скоро всё решится.',
      },
      drawn: {
        title: 'Жеребьёвка прошла',
        text: 'Загляни во вкладку «Подопечный»: там тебя ждёт секрет.',
      },
    },
    timerLabel: 'До жеребьёвки',
    timerDone: 'Вот-вот начнём! Загляни чуть позже.',
    units: { days: 'дн', hours: 'ч', minutes: 'мин', seconds: 'сек' },
    timerAria: (t) => `Осталось: ${t.days} дн ${t.hours} ч ${t.minutes} мин`,
    whoPlays: 'Кто играет',
    readyCount: (ready, total) => `Карточки готовы у ${ready} из ${total}`,
    ready: 'карточка готова',
    notReady: 'ещё в пути',
    me: 'это ты',
  },
  retry: 'Попробовать ещё раз',
  soon: 'Скоро здесь появится содержимое.',
};

const ERRORS = {
  network: 'Нет связи. Проверь интернет и попробуй ещё раз.',
  profiles_locked: 'Карточки уже закрыты. Если нужно что-то поправить, напиши организатору.',
  bad_origin: 'Страница устарела. Обнови её и попробуй снова.',
  unsupported_media_type: 'Страница устарела. Обнови её и попробуй снова.',
  invalid_request: 'Что-то в данных не так. Проверь поля и попробуй ещё раз.',
  not_drawn: 'Жеребьёвка ещё не проведена.',
  already_done: 'Жеребьёвка уже проведена.',
  too_early: 'Жеребьёвку можно провести только после закрытия карточек.',
  not_enough_participants: 'Для жеребьёвки нужно хотя бы три участника.',
  invalid_pinned: 'Настройки жеребьёвки не позволяют её провести. Проверь конфигурацию.',
  no_solution: 'Жеребьёвка с такими настройками невозможна. Проверь конфигурацию.',
  notifications_disabled: 'Уведомления не настроены.',
};

export const GENERIC_ERROR = 'Что-то пошло не так. Попробуй позже.';

// Never shows server messages, ids or codes: only text written here.
export function explain(error) {
  if (error && error.code && ERRORS[error.code]) return ERRORS[error.code];
  return GENERIC_ERROR;
}
