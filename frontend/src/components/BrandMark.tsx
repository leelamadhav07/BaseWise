interface BrandMarkProps {
  className?: string;
}

export function BrandMark({ className = "h-6 w-6" }: BrandMarkProps) {
  return (
    <svg
      viewBox="0 0 28 28"
      fill="none"
      xmlns="http://www.w3.org/2000/svg"
      className={className}
      aria-hidden="true"
    >
      <rect
        x="2"
        y="2"
        width="24"
        height="24"
        rx="6"
        fill="#0F172A"
        stroke="#1E293B"
        strokeWidth="1.5"
      />
      <path
        d="M8.5 9.5H19.5M8.5 14H16.5M8.5 18.5H19.5"
        stroke="#38BDF8"
        strokeWidth="1.75"
        strokeLinecap="round"
      />
      <circle cx="19.5" cy="14" r="1.75" fill="#0284C7" stroke="#E0F2FE" strokeWidth="1" />
    </svg>
  );
}
