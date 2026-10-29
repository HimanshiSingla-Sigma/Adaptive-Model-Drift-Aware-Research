/**
 * Adapted from Aceternity UI "Timeline" (https://ui.aceternity.com/components/timeline).
 * Changes for AMDA: heading/description are props (the original hard-codes demo copy), the beam height follows
 * content resizes (ResizeObserver instead of a one-off measurement), sticky offset clears the fixed header,
 * semantic <ol>, AMDA palette, and under prefers-reduced-motion the beam is drawn fully without scroll linkage.
 * The Tracing Beam component was not added: this beam already provides the scroll-traced line.
 */
import React, { useEffect, useRef, useState } from 'react';
import { motion, useReducedMotion, useScroll, useTransform } from 'motion/react';

export interface TimelineEntry {
  title: string;
  step: string;
  content: React.ReactNode;
}

export const Timeline: React.FC<{ data: TimelineEntry[]; heading: React.ReactNode; description: React.ReactNode }> = ({
  data,
  heading,
  description,
}) => {
  const ref = useRef<HTMLOListElement>(null);
  const containerRef = useRef<HTMLDivElement>(null);
  const [height, setHeight] = useState(0);
  const reduceMotion = useReducedMotion();

  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    const observer = new ResizeObserver(() => setHeight(el.getBoundingClientRect().height));
    observer.observe(el);
    return () => observer.disconnect();
  }, []);

  const { scrollYProgress } = useScroll({ target: containerRef, offset: ['start 10%', 'end 50%'] });
  const heightTransform = useTransform(scrollYProgress, [0, 1], [0, height]);
  const opacityTransform = useTransform(scrollYProgress, [0, 0.1], [0, 1]);

  return (
    <div className="w-full md:px-10" ref={containerRef}>
      <div className="mx-auto max-w-7xl px-6 pt-4 pb-6 sm:px-8 lg:px-10">
        {heading}
        {description}
      </div>

      <ol ref={ref} className="relative mx-auto max-w-7xl pb-24 sm:pb-28">
        {data.map((item) => (
          <li key={item.title} className="flex justify-start pt-10 md:gap-10 md:pt-20">
            <div className="sticky top-28 z-10 flex max-w-xs flex-col items-center self-start md:w-full md:flex-row lg:max-w-sm">
              <div className="absolute left-3 flex h-10 w-10 items-center justify-center rounded-full bg-amda-bg" aria-hidden="true">
                <div className="h-4 w-4 rounded-full border border-amda-steel/60 bg-amda-surface-2 p-2" />
              </div>
              <h3 className="hidden md:block md:pl-20 font-editorial text-3xl font-bold text-amda-muted lg:text-4xl">
                <span className="block font-tech-mono text-xs font-semibold tracking-widest text-amda-steel">{item.step}</span>
                {item.title}
              </h3>
            </div>
            <div className="relative w-full pr-4 pl-20 md:pl-4">
              <h3 className="mb-4 block text-left font-editorial text-2xl font-bold text-amda-muted md:hidden">
                <span className="block font-tech-mono text-xs font-semibold tracking-widest text-amda-steel">{item.step}</span>
                {item.title}
              </h3>
              {item.content}
            </div>
          </li>
        ))}
        <div
          aria-hidden="true"
          style={{ height: `${height}px` }}
          className="absolute top-0 left-8 w-[2px] overflow-hidden bg-[linear-gradient(to_bottom,transparent_0%,#23313B_10%,#23313B_90%,transparent_100%)]"
        >
          <motion.div
            style={reduceMotion ? { height: '100%' } : { height: heightTransform, opacity: opacityTransform }}
            className="absolute inset-x-0 top-0 w-[2px] rounded-full bg-gradient-to-t from-amda-ice via-amda-steel to-transparent"
          />
        </div>
      </ol>
    </div>
  );
};
