/**
 * Adapted from Magic UI "Shimmer Button" (https://magicui.design/docs/components/shimmer-button, MIT).
 * Changes for AMDA: relative `cn` import, AMDA defaults (dark steel background, icy shimmer), visible focus
 * ring. The shimmer keyframes live in src/landing.css and stop under prefers-reduced-motion.
 */
import React, { type ComponentPropsWithoutRef, type CSSProperties } from 'react';
import { cn } from './cn';

export interface ShimmerButtonProps extends ComponentPropsWithoutRef<'button'> {
  shimmerColor?: string;
  shimmerSize?: string;
  borderRadius?: string;
  shimmerDuration?: string;
  background?: string;
}

export const ShimmerButton = React.forwardRef<HTMLButtonElement, ShimmerButtonProps>(
  (
    {
      shimmerColor = '#9BC4DD',
      shimmerSize = '0.06em',
      shimmerDuration = '3s',
      borderRadius = '14px',
      background = 'linear-gradient(135deg, #1d4a66 0%, #12303f 100%)',
      className,
      children,
      ...props
    },
    ref,
  ) => (
    <button
      style={
        {
          '--spread': '90deg',
          '--shimmer-color': shimmerColor,
          '--radius': borderRadius,
          '--speed': shimmerDuration,
          '--cut': shimmerSize,
          '--bg': background,
        } as CSSProperties
      }
      className={cn(
        'group relative z-0 flex cursor-pointer items-center justify-center overflow-hidden [border-radius:var(--radius)] border border-white/10 px-6 py-3 whitespace-nowrap text-amda-text [background:var(--bg)]',
        'transform-gpu transition-transform duration-300 ease-in-out active:translate-y-px',
        'focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-amda-ice',
        className,
      )}
      ref={ref}
      {...props}
    >
      <div aria-hidden="true" className="-z-30 blur-[2px] @container-[size] absolute inset-0 overflow-visible">
        <div className="animate-shimmer-slide absolute inset-0 aspect-[1] h-[100cqh] rounded-none [mask:none]">
          <div className="animate-spin-around absolute -inset-full w-auto [translate:0_0] rotate-0 [background:conic-gradient(from_calc(270deg-(var(--spread)*0.5)),transparent_0,var(--shimmer-color)_var(--spread),transparent_var(--spread))]" />
        </div>
      </div>
      {children}
      <div
        aria-hidden="true"
        className="absolute inset-0 size-full [border-radius:var(--radius)] shadow-[inset_0_-8px_10px_#ffffff14] transform-gpu transition-all duration-300 ease-in-out group-hover:shadow-[inset_0_-6px_10px_#ffffff2a] group-active:shadow-[inset_0_-10px_10px_#ffffff2a]"
      />
      <div aria-hidden="true" className="absolute inset-(--cut) -z-20 [border-radius:var(--radius)] [background:var(--bg)]" />
    </button>
  ),
);

ShimmerButton.displayName = 'ShimmerButton';
