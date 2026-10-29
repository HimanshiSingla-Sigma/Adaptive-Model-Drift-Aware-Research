/**
 * A box with a React Bits Star Border: a small light travels around the box's own edge. Star Border is built as a
 * button, so here it renders as a plain block (no padding, background or font changes) and its border track is
 * transparent; the wrapped box keeps its own styling. 2D canvas, pauses off-screen, holds still under
 * prefers-reduced-motion (built into the component).
 */
import React from 'react';
import StarBorder from '../reactbits/StarBorder/StarBorder.jsx';

export const StarBox: React.FC<{ radius: number; duration?: number; className?: string; children: React.ReactNode }> = ({
  radius,
  duration = 6,
  className,
  children,
}) => (
  <StarBorder
    as="div"
    className={`amda-star-box${className ? ` ${className}` : ''}`}
    radius={radius}
    color="#9BC4DD"
    trailColor="#3B9BD3"
    thickness={1.2}
    glow={0.55}
    trailLength={0.35}
    duration={duration}
    hover="lap"
    clickPulse={false}
    backgroundColor="transparent"
    textColor="inherit"
    borderColor="transparent"
  >
    {children}
  </StarBorder>
);
