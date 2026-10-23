import Countdown from '../components/Countdown.jsx';
import ParticipantList from '../components/ParticipantList.jsx';
import PhaseBanner from '../components/PhaseBanner.jsx';
import { formatMoment } from '../format.js';
import { TEXT } from '../text.js';

export default function Home({ state }) {
  const people = state.participants || [];
  const ready = people.filter((p) => p.ready).length;
  return (
    <div className="bento home-grid">
      <PhaseBanner phase={state.phase} />
      <section className="panel cap windows-tile">
        <h2 className="display section-title">{TEXT.home.whoPlays}</h2>
        <p className="muted small">{TEXT.home.readyCount(ready, people.length)}</p>
        <ParticipantList participants={people} />
      </section>
      {state.draw_at && state.phase !== 'drawn' ? (
        <Countdown serverNow={state.now} target={state.draw_at} />
      ) : null}
      {state.budget ? (
        <section className="panel fact-tile">
          <h2 className="tile-title">{TEXT.home.budget}</h2>
          <p className="fact-big">{state.budget}</p>
        </section>
      ) : null}
      {state.gift_deadline ? (
        <section className="panel fact-tile">
          <h2 className="tile-title">{TEXT.home.deadline}</h2>
          <p className="fact-big date">{formatMoment(state.gift_deadline)}</p>
        </section>
      ) : null}
    </div>
  );
}
