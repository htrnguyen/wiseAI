/** Compact monochrome social-platform icons (aria-hidden decorative SVGs). */
interface IconProps {
  size?: number;
  className?: string;
}

export function FacebookIcon({ size = 14, className }: IconProps) {
  return (
    <svg width={size} height={size} viewBox="0 0 24 24" fill="currentColor" className={className} aria-hidden="true">
      <path d="M13.5 22v-8h2.7l.4-3.1h-3.1V8.9c0-.9.3-1.5 1.6-1.5h1.6V4.6c-.3 0-1.3-.1-2.4-.1-2.4 0-4 1.5-4 4.1v2.3H7.6V14h2.7v8h3.2Z" />
    </svg>
  );
}

export function InstagramIcon({ size = 14, className }: IconProps) {
  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="2"
      strokeLinecap="round"
      strokeLinejoin="round"
      className={className}
      aria-hidden="true"
    >
      <rect x="3" y="3" width="18" height="18" rx="5" />
      <circle cx="12" cy="12" r="4" />
      <circle cx="17.5" cy="6.5" r="0.8" fill="currentColor" stroke="none" />
    </svg>
  );
}

export function ThreadsIcon({ size = 14, className }: IconProps) {
  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.9"
      strokeLinecap="round"
      strokeLinejoin="round"
      className={className}
      aria-hidden="true"
    >
      <path d="M16.7 11.4c-.2-2.6-1.9-4.1-4.6-4.1-2.2 0-3.8 1-4.5 2.5" />
      <path d="M15.4 13.4c-1-.7-2.2-1-3.6-1-2.1 0-3.4 1-3.4 2.3 0 1.3 1.2 2.1 3 2.1 2.2 0 3.7-1.4 4-3.4.2-1.2.1-2.6-.1-3.8" />
      <path d="M15.4 13.4c1.3.7 2.1 1.7 2.1 3.1 0 2.5-2.2 4.5-5.5 4.5-4.4 0-7.5-3.2-7.5-9S7.6 3 12 3c4.2 0 7.1 2.7 7.5 7.4" />
    </svg>
  );
}

export function TikTokIcon({ size = 14, className }: IconProps) {
  return (
    <svg width={size} height={size} viewBox="0 0 24 24" fill="currentColor" className={className} aria-hidden="true">
      <path d="M15.6 3c.3 2.1 1.6 3.7 3.8 4v2.9a7.1 7.1 0 0 1-3.7-1.1v6.4a5.6 5.6 0 1 1-5.6-5.6c.4 0 .8 0 1.1.1v3a2.7 2.7 0 1 0 1.6 2.5V3h2.8Z" />
    </svg>
  );
}

export function ReelsIcon({ size = 14, className }: IconProps) {
  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="2"
      strokeLinecap="round"
      strokeLinejoin="round"
      className={className}
      aria-hidden="true"
    >
      <rect x="3" y="3" width="18" height="18" rx="5" />
      <path d="M3 9h18M9 3l3 6M15 3l3 6" />
      <path d="M10.5 12.8l4.5 2.4-4.5 2.4v-4.8Z" fill="currentColor" stroke="none" />
    </svg>
  );
}

export function ShortsIcon({ size = 14, className }: IconProps) {
  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="2"
      strokeLinecap="round"
      strokeLinejoin="round"
      className={className}
      aria-hidden="true"
    >
      <path d="M14.8 3.6c1.9-1 4.2-.2 5.1 1.7.9 1.9.1 4.2-1.8 5.1l-1.9 1 1.3.7c1.9 1 2.6 3.3 1.7 5.2-.9 1.9-3.2 2.7-5.1 1.7l-4.9-2.5c-1.9-1-2.6-3.3-1.7-5.2.3-.7.9-1.2 1.5-1.6l1.8-.9-1.2-.6c-1.9-1-2.7-3.3-1.7-5.2.9-1.9 3.2-2.6 5.1-1.7Z" />
      <path d="M10.5 9.8l4.5 2.2-4.5 2.2V9.8Z" fill="currentColor" stroke="none" />
    </svg>
  );
}
