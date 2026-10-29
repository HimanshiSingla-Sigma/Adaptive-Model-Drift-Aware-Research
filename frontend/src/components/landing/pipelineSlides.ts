/**
 * Slide images for the governance-pipeline carousel. React Bits Circular Carousel renders images, so each stage is
 * drawn as a small SVG card (data URI) in the landing palette. The full stage text stays in the page as real text
 * (see ArchitectureDiagram); these images only repeat its title and a short summary.
 */

export interface PipelineStage {
  title: string;
  subtitle: string;
  summary: string;
  badge: string;
  /** lucide icon shapes (24×24 grid), copied from lucide-react (ISC licence) */
  icon: string;
  accent: 'neutral' | 'steel' | 'ice' | 'success';
}

export const ICONS = {
  database: '<ellipse cx="12" cy="5" rx="9" ry="3"/><path d="M3 5V19A9 3 0 0 0 21 19V5"/><path d="M3 12A9 3 0 0 0 21 12"/>',
  activity: '<path d="M22 12h-2.48a2 2 0 0 0-1.93 1.46l-2.35 8.36a.25.25 0 0 1-.48 0L9.24 2.18a.25.25 0 0 0-.48 0l-2.35 8.36A2 2 0 0 1 4.49 12H2"/>',
  gitBranch: '<path d="M15 6a9 9 0 0 0-9 9V3"/><circle cx="18" cy="6" r="3"/><circle cx="6" cy="18" r="3"/>',
  shieldCheck: '<path d="M20 13c0 5-3.5 7.5-7.66 8.95a1 1 0 0 1-.67-.01C7.5 20.5 4 18 4 13V6a1 1 0 0 1 1-1c2 0 4.5-1.2 6.24-2.72a1.17 1.17 0 0 1 1.52 0C14.51 3.81 17 5 19 5a1 1 0 0 1 1 1z"/><path d="m9 12 2 2 4-4"/>',
  award: '<path d="m15.477 12.89 1.515 8.526a.5.5 0 0 1-.81.47l-3.58-2.687a1 1 0 0 0-1.197 0l-3.586 2.686a.5.5 0 0 1-.81-.469l1.514-8.526"/><circle cx="12" cy="8" r="6"/>',
};

const TOKENS = { bg: '#070C10', surface: '#151C21', surface2: '#192D3A', line: '#23313B', ice: '#9BC4DD', steel: '#3B9BD3', text: '#E3EBF2', muted: '#94A1AA', subtle: '#7D8A93' };
const SANS = "Inter, -apple-system, 'Segoe UI', Roboto, Helvetica, Arial, sans-serif";
const MONO = "'SFMono-Regular', Menlo, Consolas, 'Liberation Mono', monospace";

const escapeXml = (s: string) => s.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');

/** Greedy word wrap by character budget (SVG text has no wrapping). */
const wrap = (text: string, perLine: number, maxLines: number): string[] => {
  const lines: string[] = [];
  let line = '';
  for (const word of text.split(/\s+/)) {
    const next = line ? `${line} ${word}` : word;
    if (next.length > perLine && line) {
      lines.push(line);
      line = word;
      if (lines.length === maxLines) break;
    } else {
      line = next;
    }
  }
  if (lines.length < maxLines && line) lines.push(line);
  return lines.slice(0, maxLines);
};

const ACCENT = {
  neutral: { pillBg: TOKENS.surface2, pillText: TOKENS.muted, glow: TOKENS.steel },
  steel: { pillBg: TOKENS.surface2, pillText: TOKENS.steel, glow: TOKENS.steel },
  ice: { pillBg: TOKENS.ice, pillText: TOKENS.bg, glow: TOKENS.ice },
  success: { pillBg: 'rgba(16,185,129,0.18)', pillText: '#6ee7b7', glow: '#10b981' },
};

/** 480×600 card as an SVG data URI. */
export const stageSlide = (stage: PipelineStage, index: number, total: number): string => {
  const a = ACCENT[stage.accent];
  const summary = wrap(stage.summary, 30, 4);
  const badgeWidth = 26 + stage.badge.length * 13.2;
  const svg = `<svg xmlns="http://www.w3.org/2000/svg" width="480" height="600" viewBox="0 0 480 600">
  <defs>
    <linearGradient id="bg" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="${TOKENS.surface2}"/><stop offset="0.55" stop-color="${TOKENS.surface}"/><stop offset="1" stop-color="#10171C"/></linearGradient>
    <radialGradient id="glow" cx="0.2" cy="0" r="0.9"><stop offset="0" stop-color="${a.glow}" stop-opacity="0.22"/><stop offset="1" stop-color="${a.glow}" stop-opacity="0"/></radialGradient>
  </defs>
  <rect x="1" y="1" width="478" height="598" rx="34" fill="url(#bg)" stroke="${TOKENS.line}" stroke-width="2"/>
  <rect x="1" y="1" width="478" height="598" rx="34" fill="url(#glow)"/>
  <rect x="40" y="40" width="76" height="76" rx="22" fill="${TOKENS.bg}" stroke="${TOKENS.line}" stroke-width="2"/>
  <g transform="translate(56 56) scale(1.8333)" fill="none" stroke="${TOKENS.ice}" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">${stage.icon}</g>
  <rect x="${440 - badgeWidth}" y="58" width="${badgeWidth}" height="40" rx="20" fill="${a.pillBg}"/>
  <text x="${440 - badgeWidth / 2}" y="84" text-anchor="middle" font-family="${MONO}" font-size="17" font-weight="700" letter-spacing="1.5" fill="${a.pillText}">${escapeXml(stage.badge)}</text>
  <text x="40" y="196" font-family="${SANS}" font-size="40" font-weight="700" letter-spacing="-0.5" fill="${TOKENS.text}">${escapeXml(stage.title)}</text>
  <text x="40" y="236" font-family="${MONO}" font-size="19" fill="${TOKENS.steel}">${escapeXml(stage.subtitle)}</text>
  ${summary.map((l, i) => `<text x="40" y="${306 + i * 38}" font-family="${SANS}" font-size="25" fill="${TOKENS.muted}">${escapeXml(l)}</text>`).join('\n  ')}
  <line x1="40" y1="520" x2="440" y2="520" stroke="${TOKENS.line}" stroke-width="2"/>
  <text x="40" y="560" font-family="${MONO}" font-size="19" fill="${TOKENS.subtle}">Stage ${String(index + 1).padStart(2, '0')}</text>
  <text x="440" y="560" text-anchor="end" font-family="${MONO}" font-size="19" fill="${TOKENS.subtle}">${index + 1} / ${total}</text>
</svg>`;
  return `data:image/svg+xml;charset=utf-8,${encodeURIComponent(svg)}`;
};
