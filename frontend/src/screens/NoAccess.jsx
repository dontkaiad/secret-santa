export default function NoAccess({ title, body }) {
  return (
    <section className="panel center" role="alert">
      <h1 className="display">{title}</h1>
      <p>{body}</p>
    </section>
  );
}
