interface BrandMarkProps {
  className?: string;
}

export function BrandMark({ className = "h-7 w-7" }: BrandMarkProps) {
  return (
    <svg
      viewBox="0 0 28 28"
      fill="none"
      xmlns="http://www.w3.org/2000/svg"
      className={className}
      aria-hidden="true"
    >
      <defs>
        <linearGradient id="bwBadgeAccent" x1="0" y1="0" x2="28" y2="28" gradientUnits="userSpaceOnUse">
          <stop offset="0%" stopColor="#151515" />
          <stop offset="100%" stopColor="#262629" />
        </linearGradient>
      </defs>
      <rect x="2" y="2" width="24" height="24" rx="6" fill="url(#bwBadgeAccent)" />
      {/* Geometric B monogram */}
      <path
        d="M9.5 8.25H14.5C16.433 8.25 18 9.55 18 11.15C18 12.25 17.25 13.18 16.15 13.62C17.55 14.02 18.5 15.12 18.5 16.5C18.5 18.3 16.88 19.75 14.8 19.75H9.5V8.25Z"
        stroke="#FFFFFF"
        strokeWidth="1.9"
        strokeLinejoin="round"
      />
      <path d="M9.5 13.85H15.6" stroke="#FFFFFF" strokeWidth="1.9" strokeLinecap="round" />
      {/* Subtle warm-amber corner accent dot */}
      <circle cx="21" cy="7" r="1.6" fill="#F59E0B" />
    </svg>
  );
}
