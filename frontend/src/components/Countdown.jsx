import { useServerClock } from '../hooks/useServerClock.js';
import { TEXT } from '../text.js';

const pad = (n) => String(n).padStart(2, '0');

export function split(ms) {
  const total = Math.max(0, Math.floor(ms / 1000));
  return {
    days: Math.floor(total / 86400),
    hours: Math.floor((total % 86400) / 3600),
    minutes: Math.floor((total % 3600) / 60),
    seconds: total % 60,
  };
}

// A scoreboard: big glowing digits on dark plates. Counts down to `target`
// from the SERVER's clock (see useServerClock).
export default function Countdown({ serverNow, target }) {
  const now = useServerClock(serverNow);
  const remaining = Date.parse(target) - now();
  if (Number.isNaN(remaining)) return null;
  if (remaining <= 0) {
    return (
      <section className="panel board-panel center">
        <p className="board-label">{TEXT.home.timerLabel}</p>
        <p className="board-done">{TEXT.home.timerDone}</p>
      </section>
    );
  }
  const t = split(remaining);
  const cells = [
    [t.days, TEXT.home.units.days],
    [t.hours, TEXT.home.units.hours],
    [t.minutes, TEXT.home.units.minutes],
    [t.seconds, TEXT.home.units.seconds],
  ];
  return (
    <section className="panel board-panel center">
      <p className="board-label">{TEXT.home.timerLabel}</p>
      <div className="board" role="timer" aria-label={TEXT.home.timerAria(t)}>
        {cells.map(([value, unit]) => (
          <div className="cell" key={unit}>
            <span className="num">{pad(value)}</span>
            <span className="unit">{unit}</span>
          </div>
        ))}
      </div>
    </section>
  );
}
