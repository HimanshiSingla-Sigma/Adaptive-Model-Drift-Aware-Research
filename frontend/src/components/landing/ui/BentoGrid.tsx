/**
 * Adapted from Aceternity UI "Bento Grid" (https://ui.aceternity.com/components/bento-grid).
 * Changes for AMDA: rows grow with their content (no fixed 18rem rows that can clip text), lucide icons instead
 * of @tabler/icons-react, AMDA palette, and an optional pointer spotlight.
 *
 * The spotlight replaces Aceternity "Card Spotlight", which pulls in three.js and @react-three/fiber. It is a
 * CSS radial gradient positioned through CSS variables written directly on the element (no React re-render),
 * active only for fine pointers, and purely decorative: no content depends on hover.
 */
import React, { useRef } from 'react';
import { cn } from './cn';

export const BentoGrid: React.FC<{ className?: string; children?: React.ReactNode }> = ({ className, children }) => (
  <div className={cn('mx-auto grid max-w-7xl grid-cols-1 gap-4 md:grid-cols-3', className)}>{children}</div>
);

export const BentoGridItem: React.FC<{
  className?: string;
  title: React.ReactNode;
  description: React.ReactNode;
  header?: React.ReactNode;
  icon?: React.ReactNode;
  spotlight?: boolean;
}> = ({ className, title, description, header, icon, spotlight = false }) => {
  const ref = useRef<HTMLDivElement>(null);

  const onPointerMove = (e: React.PointerEvent<HTMLDivElement>) => {
    if (!spotlight || e.pointerType !== 'mouse' || !ref.current) return;
    const rect = ref.current.getBoundingClientRect();
    ref.current.style.setProperty('--spot-x', `${e.clientX - rect.left}px`);
    ref.current.style.setProperty('--spot-y', `${e.clientY - rect.top}px`);
  };

  return (
    <div
      ref={ref}
      onPointerMove={onPointerMove}
      className={cn(
        'group/bento relative flex flex-col justify-between gap-4 overflow-hidden rounded-2xl border border-amda-line bg-amda-surface p-5 transition duration-200 hover:border-amda-steel/40',
        className,
      )}
    >
      {spotlight && (
        <div
          aria-hidden="true"
          className="pointer-events-none absolute inset-0 opacity-0 transition-opacity duration-300 group-hover/bento:opacity-100 [background:radial-gradient(320px_circle_at_var(--spot-x,50%)_var(--spot-y,50%),rgba(155,196,221,0.10),transparent_70%)]"
        />
      )}
      {header}
      <div className="relative">
        {icon}
        <h3 className="mt-3 mb-1.5 font-editorial text-base font-bold text-amda-text">{title}</h3>
        <div className="text-sm leading-relaxed text-amda-muted">{description}</div>
      </div>
    </div>
  );
};
