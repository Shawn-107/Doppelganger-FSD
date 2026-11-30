export type IconName = 'wave' | 'wallet' | 'trend' | 'target' | 'shield' | 'upload' | 'more' | 'edit' | 'sparkles' | 'coins' | 'warning' | 'check' | 'reset' | 'layers' | 'search' | 'chevron' | 'home' | 'bolt' | 'bars' | 'piggy' | 'close';
const paths: Record<IconName, React.ReactNode> = {
  wave: <path d="M1 13h4l2-5 3 10 3-16 3 20 3-15 2 8h3" />,
  wallet: <><path d="M20 8V5a2 2 0 0 0-2-2L5 6a3 3 0 0 0-2 3v10a2 2 0 0 0 2 2h15V9H6a3 3 0 0 1-3-3" /><path d="M20 12h-5a2 2 0 0 0 0 4h5M16 14h.01" /></>,
  trend: <><path d="m3 17 6-6 4 4 8-10M15 5h6v6" /></>,
  target: <><circle cx="12" cy="12" r="9" /><circle cx="12" cy="12" r="5" /><path d="m12 12 10-10m-5 0v5h5" /></>,
  shield: <path d="M12 2c3 3 6 3 9 4v6c0 5-5 8-9 10-4-2-9-5-9-10V6c3-1 6-1 9-4Z" />,
  upload: <><path d="M12 16V3m-4 4 4-4 4 4M4 14v6h16v-6" /></>,
  more: <><circle cx="12" cy="5" r="1" /><circle cx="12" cy="12" r="1" /><circle cx="12" cy="19" r="1" /></>,
  edit: <><path d="m15 3 6 6M3 21l2-7L16 3l5 5-11 11-7 2Z" /></>,
  sparkles: <><path d="m12 2 3 7 7 3-7 3-3 7-3-7-7-3 7-3 3-7ZM21 2v4m-2-2h4M3 18v4m-2-2h4" /></>,
  coins: <><ellipse cx="15" cy="5" rx="7" ry="3" /><path d="M8 5v5c0 4 14 4 14 0V5M10 14c5 2 12 0 12-3v5c0 2-5 4-10 3" /><ellipse cx="8" cy="14" rx="7" ry="3" /><path d="M1 14v5c0 4 14 4 14 0v-5M1 18c2 3 12 3 14 0" /></>,
  warning: <><path d="M11 3 1 21h22L13 3h-2Z" /><path d="M12 9v5m0 3v.5" /></>,
  check: <><circle cx="12" cy="12" r="10" /><path d="m7 12 3 3 7-7" /></>,
  reset: <><path d="M3 9a9 9 0 1 1 0 6M3 3v6h6" /></>,
  layers: <><path d="m12 2 10 6-10 6L2 8l10-6Zm-10 11 10 6 10-6M2 18l10 6 10-6" /></>,
  search: <><circle cx="10" cy="10" r="7" /><path d="m15 15 7 7" /></>,
  chevron: <path d="m6 9 6 6 6-6" />,
  home: <><path d="m2 10 10-8 10 8M5 9v13h5v-8h4v8h5V9" /></>,
  bolt: <path d="m13 2-9 12h7l-1 8 10-13h-7l1-7Z" />,
  bars: <><rect x="2" y="14" width="4" height="8" rx="1" /><rect x="10" y="8" width="4" height="14" rx="1" /><rect x="18" y="2" width="4" height="20" rx="1" /></>,
  piggy: <><path d="M5 8 3 3l6 3a11 11 0 0 1 13 6v5h-3l-2 5h-3l-1-3H9l-1 3H5l-1-5-3-2v-5h4m13 0h.01M9 7h6" /><path d="M8 3c3-3 8-1 8 2" /></>,
  close: <path d="m6 6 12 12M6 18 18 6" />,
};
export default function Icon({ name, size = 24, className = '' }: { name: IconName; size?: number; className?: string }) {
  return <svg className={`icon ${className}`} width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">{paths[name]}</svg>;
}
