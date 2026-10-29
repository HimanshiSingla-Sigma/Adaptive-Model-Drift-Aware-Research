import React from 'react';

/** Minimal Markdown (headings, bullets, quotes, **bold**, `code`) rendered as React elements; no HTML injection. */
const renderInline = (text: string) =>
  text.split(/(\*\*[^*]+\*\*|`[^`]+`)/g).map((part, i) =>
    part.startsWith('**') && part.endsWith('**') ? (
      <strong key={i} className="text-white">{part.slice(2, -2)}</strong>
    ) : part.startsWith('`') && part.endsWith('`') ? (
      <code key={i} className="text-indigo-300">{part.slice(1, -1)}</code>
    ) : (
      <React.Fragment key={i}>{part}</React.Fragment>
    ),
  );

export const SimpleMarkdown: React.FC<{ text: string }> = ({ text }) => (
  <div className="space-y-1.5">
    {text
      .replace(/\s+(#{1,3} |\*\*[A-Z][^*]*:\*\*|- )/g, '\n$1')
      .split('\n')
      .map((line) => line.trim())
      .filter(Boolean)
      .map((line, i) =>
        line.startsWith('#') ? (
          <div key={i} className="text-sm font-bold text-white pt-1">{renderInline(line.replace(/^#+\s*/, ''))}</div>
        ) : line.startsWith('> ') ? (
          <div key={i} className="text-text-muted italic">{renderInline(line.slice(2).replace(/^\*|\*$/g, ''))}</div>
        ) : line.startsWith('- ') ? (
          <div key={i} className="pl-3">• {renderInline(line.slice(2))}</div>
        ) : (
          <div key={i}>{renderInline(line)}</div>
        ),
      )}
  </div>
);
