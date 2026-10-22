import { TEXT } from '../text.js';

// Names come from the server and are rendered as plain text only.
export default function ParticipantList({ participants }) {
  return (
    <ul className="people">
      {participants.map((p, i) => (
        <li key={i} className={p.ready ? 'person ready' : 'person'}>
          <span className="avatar" aria-hidden="true">{(p.name || '?').trim().charAt(0).toUpperCase()}</span>
          <span className="who">
            {p.name}
            {p.is_me ? <em className="me">{TEXT.home.me}</em> : null}
          </span>
          <span className="chip">{p.ready ? TEXT.home.ready : TEXT.home.notReady}</span>
        </li>
      ))}
    </ul>
  );
}
