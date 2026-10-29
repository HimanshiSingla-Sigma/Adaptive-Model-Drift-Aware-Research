/**
 * Adapted from Aceternity UI "Text Generate Effect" (https://ui.aceternity.com/components/text-generate-effect).
 * Changes for AMDA: renders inline spans inside the caller's heading (so the <h1> stays semantic and the text
 * stays selectable), supports line segments with their own class, declarative motion props instead of a CSS
 * `opacity-0` class (so text can never be left hidden by a missed imperative call), and shows the text
 * immediately when the user prefers reduced motion.
 */
import React from 'react';
import { motion, useReducedMotion } from 'motion/react';

export interface TextSegment {
  text: string;
  className?: string;
  /** Start this segment on a new line */
  breakBefore?: boolean;
}

export const TextGenerateEffect: React.FC<{ segments: TextSegment[]; stagger?: number; duration?: number }> = ({
  segments,
  stagger = 0.09,
  duration = 0.5,
}) => {
  const reduceMotion = useReducedMotion();
  let wordIndex = 0;
  return (
    <>
      {segments.map((seg, s) => (
        <React.Fragment key={s}>
          {seg.breakBefore && <br />}
          <span className={seg.className}>
            {seg.text.split(' ').map((word, w) => {
              const i = wordIndex++;
              return reduceMotion ? (
                <span key={w}>{word} </span>
              ) : (
                <motion.span
                  key={w}
                  initial={{ opacity: 0, filter: 'blur(8px)' }}
                  animate={{ opacity: 1, filter: 'blur(0px)' }}
                  transition={{ duration, delay: i * stagger, ease: 'easeOut' }}
                  className="inline-block"
                >
                  {word}&nbsp;
                </motion.span>
              );
            })}
          </span>
        </React.Fragment>
      ))}
    </>
  );
};
