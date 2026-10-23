import { TEXT } from '../text.js';

const ICON = {
  collecting: 'M12 3l2.4 5.6 6 .5-4.6 4 1.4 5.9L12 15.9 6.8 19l1.4-5.9-4.6-4 6-.5z',
  locked: 'M7 11V8a5 5 0 0 1 10 0v3M5 11h14v9H5zM12 15v2',
  drawn: 'M4 9h16v4H4zM6 13h12v7H6zM12 9v11M12 9c-2 0-4-1-4-3s3-2 4 1c1-3 4-3 4-1s-2 3-4 3',
};

export default function PhaseBanner({ phase }) {
  const copy = TEXT.home.phases[phase] || TEXT.home.phases.collecting;
  return (
    <section className={`panel cap lit phase hero phase-${phase}`}>
      <svg className="phase-icon" viewBox="0 0 24 24" width="30" height="30" aria-hidden="true">
        <path d={ICON[phase] || ICON.collecting} fill="none" stroke="currentColor" strokeWidth="1.6"
          strokeLinecap="round" strokeLinejoin="round" />
      </svg>
      <h2 className="display phase-title">{copy.title}</h2>
      <p className="phase-text">{copy.text}</p>
    </section>
  );
}
