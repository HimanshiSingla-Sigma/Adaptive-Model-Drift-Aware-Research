/**
 * Adapted from Aceternity UI "Container Scroll Animation" (https://ui.aceternity.com/components/container-scroll-animation).
 * Changes for AMDA: shorter scroll track (the original is 60-80rem tall), flat composition on narrow screens and
 * under prefers-reduced-motion (no rotation / scale), AMDA palette, responsive card height instead of a fixed
 * one so content is never clipped, typed props.
 */
import React, { useEffect, useRef, useState } from 'react';
import { motion, useReducedMotion, useScroll, useTransform, type MotionValue } from 'motion/react';

export const ContainerScroll: React.FC<{ titleComponent: React.ReactNode; children: React.ReactNode }> = ({
  titleComponent,
  children,
}) => {
  const containerRef = useRef<HTMLDivElement>(null);
  const { scrollYProgress } = useScroll({ target: containerRef, offset: ['start end', 'end start'] });
  const reduceMotion = useReducedMotion();
  const [isMobile, setIsMobile] = useState(false);

  useEffect(() => {
    const check = () => setIsMobile(window.innerWidth <= 768);
    check();
    window.addEventListener('resize', check);
    return () => window.removeEventListener('resize', check);
  }, []);

  const flat = isMobile || !!reduceMotion;
  // Rotation settles at the middle of the track and stays flat afterwards
  const rotate = useTransform(scrollYProgress, [0.05, 0.45], flat ? [0, 0] : [20, 0]);
  // Scales up to 1 (the original scales down from 1.05, which pushes the card outside its container)
  const scale = useTransform(scrollYProgress, [0.05, 0.45], flat ? [1, 1] : [0.94, 1]);
  const translate = useTransform(scrollYProgress, [0.05, 0.45], flat ? [0, 0] : [0, -60]);

  return (
    <div ref={containerRef} className="relative flex items-center justify-center px-4 py-16 md:px-12 md:py-24">
      <div className="w-full" style={{ perspective: flat ? undefined : '1000px' }}>
        <motion.div style={{ translateY: translate }} className="mx-auto max-w-4xl text-center">
          {titleComponent}
        </motion.div>
        <Card rotate={rotate} scale={scale}>
          {children}
        </Card>
      </div>
    </div>
  );
};

const Card: React.FC<{ rotate: MotionValue<number>; scale: MotionValue<number>; children: React.ReactNode }> = ({
  rotate,
  scale,
  children,
}) => (
  <motion.div
    style={{
      rotateX: rotate,
      scale,
      boxShadow: '0 9px 20px #0000004a, 0 37px 37px #00000042, 0 84px 50px #00000026, 0 149px 60px #0000000a',
    }}
    className="mx-auto mt-10 w-full max-w-5xl rounded-[28px] border border-amda-line bg-amda-surface p-2 md:p-4"
  >
    <div className="w-full overflow-hidden rounded-2xl bg-amda-bg">{children}</div>
  </motion.div>
);
