// Night sky: gradient, a dusting of tiny stars (CSS) and a few bright ones that twinkle.
export default function Sky() {
  return (
    <div className="sky" aria-hidden="true">
      <div className="dust dust1" />
      <div className="dust dust2" />
      {Array.from({ length: 9 }, (_, i) => (
        <i key={i} className={`star s${i}`} />
      ))}
    </div>
  );
}
