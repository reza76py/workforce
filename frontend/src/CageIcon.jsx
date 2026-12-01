export function CageIcon({ size = 18, spinning = false }) {
  return (
    <svg
      className={spinning ? "cage-icon cage-spin" : "cage-icon"}
      width={size} height={size} viewBox="0 0 24 24"
      fill="none" stroke="currentColor"
      strokeLinecap="round" strokeLinejoin="round"
      aria-hidden="true" focusable="false"
    >
      <path d="M15 5 L19 3 L19 17 L15 19 Z" fill="currentColor" fillOpacity="0.12" strokeWidth="1.2" />
      <path d="M5 5 L9 3 L19 3 L15 5 Z" fill="currentColor" fillOpacity="0.12" strokeWidth="1.2" />
      <rect x="5" y="5" width="10" height="14" rx="0.6" strokeWidth="1.6" />
      <path d="M8.3 5v14M11.7 5v14M5 9.7h10M5 14.3h10M17 4v14" strokeWidth="0.9" opacity="0.8" />
      <circle cx="6.5" cy="21" r="1.3" fill="currentColor" strokeWidth="0" />
      <circle cx="13.5" cy="21" r="1.3" fill="currentColor" strokeWidth="0" />
      <circle cx="18.5" cy="19" r="1.1" fill="currentColor" strokeWidth="0" />
    </svg>
  );
}

const MAX_LANE_ICONS = 9;
export function LaneCages({ count, running = 0 }) {
  const shown = Math.min(count, MAX_LANE_ICONS);
  return (
    <span className="lane-cages" aria-hidden="true">
      {Array.from({ length: shown }, (_, i) => (
        <CageIcon key={i} size={13} spinning={i < running} />
      ))}
      {count > shown && <span className="lane-more">+{count - shown}</span>}
    </span>
  );
}
