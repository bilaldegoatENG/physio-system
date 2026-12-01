export default function Brand({ className = "" }) {
  return (
    <picture className={`brand-logo ${className}`.trim()}>
      <source srcSet="/brand/kinopsis-logo-dark.png" media="(prefers-color-scheme: dark)" />
      <img src="/brand/kinopsis-logo-light.png" alt="Kinopsis — See every movement. Restore every motion." />
    </picture>
  );
}
