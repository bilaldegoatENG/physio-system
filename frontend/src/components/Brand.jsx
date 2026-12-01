export default function Brand({ className = "" }) {
  return (
    <span className={`brand-lockup ${className}`.trim()}>
      <img className="brand-mark" src="/brand/kinopsis-icon.png" alt="" />
      <span className="brand-name">Kinopsis</span>
    </span>
  );
}
