import React from 'react';

interface ChapterIndicatorProps {
  currentChapter: number;
  chapterLabel: string;
}

export const ChapterIndicator: React.FC<ChapterIndicatorProps> = ({
  currentChapter,
  chapterLabel,
}) => {
  const formattedNum = currentChapter.toString().padStart(2, '0');

  return (
    <div className="chapter-badge-box">
      <div className="chapter-badge-num">
        {formattedNum}
      </div>
      <div className="chapter-badge-text">
        CHAPTER / {chapterLabel}
      </div>
    </div>
  );
};
