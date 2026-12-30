/**
 * DreamSpace small mark: the D of the full logo (public/logo.svg) without the room details, for small sizes.
 * A terracotta wall, a brown curve and the ground line. On dark backgrounds, set --mark-wall, --mark-curve
 * and --mark-ground in CSS. public/favicon.svg has the same drawing. The landing, login and projects pages
 * have space for the picture with the room in it (public/logo-picture.svg).
 */
export function LogoMark({ size = 28, className = '', title = 'DreamSpace AI' }) {
  return (
    <svg width={size} height={size} viewBox="425 111 300 300" role="img" aria-label={title} className={className}>
      <path style={{ fill: 'var(--mark-ground, #ae895c)' }} d="M430 386C476 368 524 361 573 361C624 361 672 368 720 388C672 380 624 379 573 379C524 379 476 378 430 386Z" />
      <path style={{ fill: 'var(--mark-wall, #99481d)' }} d="M448 133.5L503.3 160.5V344.5C484 345 466 346.5 448 350.5Z" />
      <path style={{ fill: 'var(--mark-curve, #3d220f)' }} d="M471 137.3H571C601 137 630 144.5 652 160.5C684 184 702.5 219 702.5 260C702.5 299 686 330 656 356.5L603 349.5C643 337 660.5 314 660.5 258C660.5 232 658 213 640 200C607 177 554 165 510 155C497 151 486 145 471 137.3Z" />
    </svg>
  )
}

/** Mark + name, as used in the app header. */
export default function Logo({ size = 34 }) {
  return (
    <span className="brand">
      <LogoMark size={size} className="brand-mark" title="" />
      <span className="brand-name">DreamSpace <span className="brand-ai">AI</span></span>
    </span>
  )
}
