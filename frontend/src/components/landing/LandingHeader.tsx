import React, { useState, useEffect } from 'react';
import { ArrowRight, Layers, LogIn, ChevronRight } from 'lucide-react';
import { motion } from 'motion/react';

interface LandingHeaderProps {
  onOpenAuth: () => void;
  onEnterPlatform: () => void;
  hasActiveSession?: boolean;
}

export const LandingHeader: React.FC<LandingHeaderProps> = ({
  onOpenAuth,
  onEnterPlatform,
  hasActiveSession,
}) => {
  const [isScrolled, setIsScrolled] = useState(false);

  useEffect(() => {
    const handleScroll = () => {
      setIsScrolled(window.scrollY > 24);
    };
    window.addEventListener('scroll', handleScroll, { passive: true });
    return () => window.removeEventListener('scroll', handleScroll);
  }, []);

  const scrollToSection = (id: string) => {
    const element = document.getElementById(id);
    if (element) {
      element.scrollIntoView({ behavior: window.matchMedia('(prefers-reduced-motion: reduce)').matches ? 'auto' : 'smooth' });
    }
  };

  return (
    <motion.header
      initial={{ opacity: 0, y: -12 }}
      animate={{ opacity: 1, y: 0 }}
      transition={{ duration: 0.45, ease: 'easeOut' }}
      className={`fixed top-0 left-0 right-0 z-50 transition-all duration-300 ${
        isScrolled
          ? 'bg-amda-bg/85 backdrop-blur-md border-b border-[#23313B] py-3.5 shadow-sm'
          : 'bg-transparent py-5'
      }`}
    >
      <div className="max-w-7xl mx-auto px-4 sm:px-8 flex items-center justify-between gap-3">
        {/* Left: Geometric AMDA Logo & Wordmark */}
        <div
          onClick={() => window.scrollTo({ top: 0, behavior: 'smooth' })}
          className="flex items-center gap-3 cursor-pointer group select-none"
        >
          {/* Custom Minimal Geometric Symbol inspired by Reference */}
          <div className="relative w-8 h-8 rounded-lg bg-amda-steel flex items-center justify-center shadow-md shadow-amda-steel/30 group-hover:shadow-lg group-hover:shadow-amda-steel/45 transition duration-200">
            <svg
              className="w-4 h-4 text-white"
              viewBox="0 0 24 24"
              fill="none"
              stroke="currentColor"
              strokeWidth="2.4"
              strokeLinecap="round"
              strokeLinejoin="round"
            >
              <polygon points="12 2 2 22 22 22" />
              <line x1="12" y1="2" x2="12" y2="22" stroke="rgba(255,255,255,0.7)" strokeWidth="1.6" />
              <line x1="7" y1="12" x2="17" y2="12" stroke="rgba(255,255,255,0.8)" strokeWidth="1.8" />
            </svg>
          </div>
          <div className="flex items-center gap-2">
            <span className="font-editorial font-bold text-lg text-amda-text tracking-tight">
              AMDA
            </span>
            <span className="hidden sm:inline-block font-tech-mono text-[10px] uppercase font-semibold text-amda-muted tracking-wider px-1.5 py-0.5 rounded bg-[#192D3A] border border-[#23313B]">
              MLOps
            </span>
          </div>
        </div>

        {/* Center / Right: Navigation & Action CTAs */}
        <div className="flex items-center gap-3 sm:gap-8">
          <nav className="hidden md:flex items-center gap-6 text-xs font-semibold text-amda-muted">
            <button
              onClick={() => scrollToSection('chapter-capabilities')}
              className="hover:text-amda-text transition flex items-center gap-1"
            >
              <span>Product</span>
              <span className="text-[10px] text-amda-steel">+</span>
            </button>
            <button
              onClick={() => scrollToSection('chapter-architecture')}
              className="hover:text-amda-text transition flex items-center gap-1"
            >
              <span>Architecture</span>
              <span className="text-[10px] text-amda-steel">+</span>
            </button>
            <button
              onClick={() => scrollToSection('chapter-research')}
              className="hover:text-amda-text transition flex items-center gap-1"
            >
              <span>Research</span>
              <span className="text-[10px] text-amda-steel">+</span>
            </button>
          </nav>

          <div className="flex items-center gap-1.5 sm:gap-3">
            <button
              onClick={onOpenAuth}
              aria-label={hasActiveSession ? 'Account' : 'Sign in'}
              className="text-xs font-semibold text-amda-text hover:text-amda-ice px-3 py-2 rounded-lg transition flex items-center gap-1.5"
            >
              <LogIn size={13} className="text-amda-muted" />
              <span className="hidden sm:inline">{hasActiveSession ? 'Account' : 'Sign in'}</span>
            </button>

            <button
              onClick={onEnterPlatform}
              className="bg-amda-ice hover:bg-[#b7d6e9] text-amda-bg whitespace-nowrap text-xs font-bold px-3 sm:px-4 py-2.5 rounded-xl shadow-md shadow-amda-steel/30 hover:shadow-lg hover:shadow-amda-steel/45 transition duration-150 flex items-center gap-2 group"
            >
              <span>{hasActiveSession ? 'Open Studio' : 'Get started'}</span>
              <ArrowRight
                size={13}
                className="group-hover:translate-x-0.5 transition-transform"
              />
            </button>
          </div>
        </div>
      </div>
    </motion.header>
  );
};
