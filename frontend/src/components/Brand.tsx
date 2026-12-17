import Link from "next/link";

export function BrandMark({ size = 30 }: { size?: number }) {
  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 32 32"
      fill="none"
      aria-hidden="true"
      className="brand-mark"
    >
      <rect x="1" y="1" width="30" height="30" rx="8" stroke="currentColor" strokeWidth="1.5" />
      <path
        d="M8 22.5L16 9.5L24 22.5"
        stroke="currentColor"
        strokeWidth="1.9"
        strokeLinecap="round"
        strokeLinejoin="round"
      />
      <circle cx="16" cy="9.5" r="2.7" fill="var(--rust)" />
      <circle cx="8" cy="22.5" r="1.9" fill="currentColor" />
      <circle cx="24" cy="22.5" r="1.9" fill="currentColor" />
    </svg>
  );
}

export function BrandCore({ subtitle = true }: { subtitle?: boolean }) {
  return (
    <span className="brand-core">
      <BrandMark />
      <span className="brand-text">
        <span className="brand-name">Relay</span>
        {subtitle ? <span className="brand-sub">Freight intake</span> : null}
      </span>
    </span>
  );
}

export function BrandLink({ subtitle = true }: { subtitle?: boolean }) {
  return (
    <Link href="/" className="brand" aria-label="Relay — intake desk">
      <BrandCore subtitle={subtitle} />
    </Link>
  );
}
