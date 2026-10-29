import React, { Suspense, lazy, useEffect, useState } from 'react';

const Particles = lazy(() => import('./reactbits/Particles/Particles.jsx'));

const useMedia = (query: string) => {
  const [matches, setMatches] = useState(() => (typeof window !== 'undefined' ? window.matchMedia(query).matches : false));
  useEffect(() => {
    const mql = window.matchMedia(query);
    const update = () => setMatches(mql.matches);
    mql.addEventListener('change', update);
    return () => mql.removeEventListener('change', update);
  }, [query]);
  return matches;
};

/**
 * The authenticated dashboard's only background effect: React Bits Particles, mounted once by the app shell
 * (the sign-in screen reuses it with a lighter, denser setting).
 * Fixed behind all content, never receives pointer events, no hover or click effects, fewer particles on small
 * screens, paused when the user prefers reduced motion. If WebGL2 is unavailable the plain token background shows.
 */
export const AppBackground: React.FC<{ className?: string; opacity?: number; density?: number }> = ({
  className = 'amda-app-background',
  opacity = 0.35,
  density = 1,
}) => {
  const reduceMotion = useMedia('(prefers-reduced-motion: reduce)');
  const small = useMedia('(max-width: 767px)');
  return (
    <div className={className} aria-hidden="true">
      <Suspense fallback={null}>
        <Particles
          particleCount={Math.round((small ? 50 : 90) * density)}
          particleSpread={10}
          speed={0.05}
          particleColors={['#9BC4DD', '#3B9BD3']}
          particleBaseSize={80}
          sizeRandomness={0.8}
          alphaParticles
          moveParticlesOnHover={false}
          hoverEffect="parallax"
          clickBurst={false}
          intro={false}
          opacity={opacity}
          pixelRatio={Math.min(1.5, typeof window !== 'undefined' ? window.devicePixelRatio || 1 : 1)}
          paused={reduceMotion}
        />
      </Suspense>
    </div>
  );
};
