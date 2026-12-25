import React, { useEffect, useState } from 'react';
import { createPortal } from 'react-dom';

interface ActiveImage {
  src: string;
  alt: string;
}

export const ImageLightbox: React.FC = () => {
  const [active, setActive] = useState<ActiveImage | null>(null);

  useEffect(() => {
    const handleClick = (event: MouseEvent) => {
      const target = event.target as HTMLElement | null;
      if (!target || target.tagName !== 'IMG') return;

      const img = target as HTMLImageElement;
      if (!img.closest('.rspress-doc')) return;
      if (img.hasAttribute('data-no-lightbox') || img.closest('a, button')) return;
      if (img.naturalWidth < 64 && img.naturalHeight < 64) return;

      event.preventDefault();
      setActive({
        src: img.currentSrc || img.src,
        alt: img.alt || '',
      });
    };

    document.addEventListener('click', handleClick);
    return () => document.removeEventListener('click', handleClick);
  }, []);

  useEffect(() => {
    if (!active) return;

    const handleKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape') {
        setActive(null);
      }
    };

    const previousOverflow = document.body.style.overflow;
    document.body.style.overflow = 'hidden';
    window.addEventListener('keydown', handleKeyDown);

    return () => {
      document.body.style.overflow = previousOverflow;
      window.removeEventListener('keydown', handleKeyDown);
    };
  }, [active]);

  if (!active || typeof document === 'undefined') {
    return null;
  }

  return createPortal(
    <div
      role="dialog"
      aria-modal="true"
      aria-label={active.alt || 'Image preview'}
      onClick={() => setActive(null)}
      className="fixed inset-0 z-[9999] flex flex-col items-center justify-center bg-black/80 p-4 backdrop-blur-sm sm:p-8"
    >
      <div className="mb-3 flex w-full max-w-6xl items-center justify-between gap-4 text-xs text-slate-200">
        <span className="max-w-[75vw] truncate">{active.alt}</span>
        <button
          type="button"
          onClick={() => setActive(null)}
          aria-label="Close preview"
          className="inline-flex h-8 w-8 shrink-0 items-center justify-center rounded-md bg-white/10 text-slate-100 transition-colors hover:bg-white/20"
        >
          <svg className="h-4 w-4" viewBox="0 0 16 16" fill="none" stroke="currentColor" strokeWidth="1.6">
            <path d="M4 4l8 8M12 4l-8 8" strokeLinecap="round" />
          </svg>
        </button>
      </div>

      <img
        src={active.src}
        alt={active.alt}
        onClick={(e) => e.stopPropagation()}
        className="max-h-[84vh] max-w-[92vw] cursor-zoom-out rounded-lg bg-white object-contain shadow-2xl"
      />
    </div>,
    document.body,
  );
};

export default ImageLightbox;
