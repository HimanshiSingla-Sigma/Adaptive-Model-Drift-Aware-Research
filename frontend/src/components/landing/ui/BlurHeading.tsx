/**
 * Section heading (not the hero) animated with React Bits Blur Text: words blur in from above when the heading
 * scrolls into view, once. Segments keep the two-tone accent and line breaks. Under prefers-reduced-motion the
 * heading renders as plain text with the same markup and no animation.
 */
import React from 'react';
import { useReducedMotion } from 'motion/react';
import BlurText from '../reactbits/BlurText/BlurText.jsx';

export type HeadingSegment = { text: string; className?: string } | '\n';

export const BlurHeading: React.FC<{ id?: string; className?: string; segments: HeadingSegment[] }> = ({ id, className, segments }) => {
  const reduceMotion = useReducedMotion();
  if (reduceMotion) {
    return (
      <h2 id={id} className={className}>
        {segments.map((s, i) => (s === '\n' ? <br key={i} /> : <span key={i} className={s.className}>{s.text} </span>))}
      </h2>
    );
  }
  return (
    <BlurText
      as="h2"
      id={id}
      className={className}
      segments={segments}
      animateBy="words"
      direction="top"
      delay={90}
      threshold={0.3}
    />
  );
};
