import React from 'react';

interface PerspectiveGridProps {
  pointerOffset?: { x: number; y: number };
}

export const PerspectiveGrid: React.FC<PerspectiveGridProps> = ({ pointerOffset = { x: 0, y: 0 } }) => {
  // Grid intersection crosshairs matching Reference 2 & 3
  const crosshairs = [
    { left: '15%', top: '35%', scale: 0.7, opacity: 0.4 },
    { left: '30%', top: '42%', scale: 0.85, opacity: 0.6 },
    { left: '48%', top: '38%', scale: 0.9, opacity: 0.5 },
    { left: '65%', top: '46%', scale: 1.0, opacity: 0.75 },
    { left: '82%', top: '40%', scale: 0.8, opacity: 0.55 },
    { left: '22%', top: '60%', scale: 1.1, opacity: 0.8 },
    { left: '40%', top: '65%', scale: 1.25, opacity: 0.9 },
    { left: '60%', top: '62%', scale: 1.2, opacity: 0.85 },
    { left: '78%', top: '70%', scale: 1.35, opacity: 0.95 },
    { left: '92%', top: '58%', scale: 1.05, opacity: 0.7 },
  ];

  return (
    <div className="perspective-stage">
      {/* Soft blue-gray atmospheric horizon glow */}
      <div className="perspective-grid-horizon" />

      {/* Receding 3D Floor Grid */}
      <div
        className="perspective-grid-floor"
        style={{
          transform: `rotateX(72deg) translateY(-8%) translate3d(${pointerOffset.x * 20}px, ${
            pointerOffset.y * 15
          }px, 0)`,
          transition: 'transform 0.2s cubic-bezier(0.2, 0, 0.4, 1)',
        }}
      />

      {/* Crosshair markers (+) in 3D Perspective Plane */}
      <div
        className="absolute inset-0 pointer-events-none"
        style={{
          transform: `translate3d(${pointerOffset.x * 12}px, ${pointerOffset.y * 10}px, 0)`,
          transition: 'transform 0.2s cubic-bezier(0.2, 0, 0.4, 1)',
        }}
      >
        {crosshairs.map((c, i) => (
          <div
            key={i}
            className="absolute select-none font-tech-mono font-medium text-[#7C90B2]"
            style={{
              left: c.left,
              top: c.top,
              transform: `scale(${c.scale})`,
              opacity: c.opacity,
            }}
          >
            <svg
              className="w-5 h-5 text-[#869BBB]"
              viewBox="0 0 24 24"
              fill="none"
              stroke="currentColor"
              strokeWidth="1.8"
            >
              <line x1="12" y1="5" x2="12" y2="19" />
              <line x1="5" y1="12" x2="19" y2="12" />
            </svg>
          </div>
        ))}
      </div>
    </div>
  );
};
