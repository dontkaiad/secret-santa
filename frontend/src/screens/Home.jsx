import Countdown from '../components/Countdown.jsx';
import ParticipantList from '../components/ParticipantList.jsx';
import PhaseBanner from '../components/PhaseBanner.jsx';
import { formatMoment } from '../format.js';
import { TEXT } from '../text.js';

export default function Home({ state }) {
  const people = state.participants || [];
  const ready = people.filter((p) => p.ready).length;
  const hasClock = Boolean(state.draw_at) && state.phase !== 'drawn';
  const facts = [
    state.budget ? [TEXT.home.budget, state.budget, ''] : null,
    state.gift_deadline ? [TEXT.home.deadline, formatMoment(state.gift_deadline), ' date'] : null,
  ].filter(Boolean);
  // The tiles on the left (title, clock, facts) set how many rows the list of players spans,
  // so the grid never has an empty cell.
  const rows = 1 + (hasClock ? 1 : 0) + (facts.length ? 1 : 0);
  return (
    <div className={`bento home-grid rows-${rows} facts-${facts.length}`}>
      <PhaseBanner phase={state.phase} />
      <section className="panel cap windows-tile">
        <h2 className="display section-title">{TEXT.home.whoPlays}</h2>
        <p className="muted small">{TEXT.home.readyCount(ready, people.length)}</p>
        <ParticipantList participants={people} />
      </section>
      {hasClock ? <Countdown serverNow={state.now} target={state.draw_at} /> : null}
      {facts.map(([title, value, extra]) => (
        <section className="panel fact-tile" key={title}>
          <h2 className="tile-title">{title}</h2>
          <p className={`fact-big${extra}`}>{value}</p>
        </section>
      ))}
    </div>
  );
}
