import Countdown from '../components/Countdown.jsx';
import ParticipantList from '../components/ParticipantList.jsx';
import PhaseBanner from '../components/PhaseBanner.jsx';
import { formatMoment } from '../format.js';
import { TEXT } from '../text.js';

export default function Home({ state }) {
  const people = state.participants || [];
  const ready = people.filter((p) => p.ready).length;
  const drawn = state.phase === 'drawn';
  const hasClock = Boolean(state.draw_at) && !drawn;
  const D = TEXT.home.draw;
  // Planned: the organizer starts the draw by hand, so the date is a plan, not a promise.
  const moment = drawn ? state.drawn_at : state.draw_at;
  const zone = { timeZone: state.timezone };
  const when = moment ? formatMoment(moment, zone) : '';           // '' for a missing or broken moment
  const drawLine = drawn ? when : (when ? D.planned(when) : D.noDate);
  const facts = [
    state.budget ? [TEXT.home.budget, state.budget, ''] : null,
    state.gift_deadline ? [TEXT.home.deadline, formatMoment(state.gift_deadline, zone), ' date'] : null,
  ].filter(Boolean);
  // The tiles on the left (title, clock, the draw, facts) set how many rows the list of players
  // spans, so the grid never has an empty cell.
  const rows = 2 + (hasClock ? 1 : 0) + (facts.length ? 1 : 0);
  return (
    <div className={`bento home-grid rows-${rows} facts-${facts.length}`}>
      <PhaseBanner phase={state.phase} />
      <section className="panel cap windows-tile">
        <h2 className="display section-title">{TEXT.home.whoPlays}</h2>
        <p className="muted small">{TEXT.home.readyCount(ready, people.length)}</p>
        <ParticipantList participants={people} />
      </section>
      {hasClock ? <Countdown serverNow={state.now} target={state.draw_at} /> : null}
      <section className={`panel draw-tile${drawn ? ' done' : ''}`}>
        <h2 className="fact-big">{drawn ? D.done : D.pending}</h2>
        {drawLine ? <p className="draw-when">{drawLine}</p> : null}
      </section>
      {facts.map(([title, value, extra]) => (
        <section className="panel fact-tile" key={title}>
          <h2 className="tile-title">{title}</h2>
          <p className={`fact-big${extra}`}>{value}</p>
        </section>
      ))}
    </div>
  );
}
