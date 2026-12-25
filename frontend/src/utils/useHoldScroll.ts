import { useCallback, useEffect, useRef } from 'react';

/**
 * Keeps the page still while a filter change swaps the results: loading cards or a short result
 * list make the page shorter, and the browser would then pull a scrolled page (and the sticky
 * filter bar) up. Call hold() before the change; the kept space goes as the user scrolls back up.
 */
export function useHoldScroll() {
  const layoutRef = useRef<HTMLDivElement>(null);
  const held = useRef<number | null>(null);

  const setHeld = useCallback((height: number | null) => {
    held.current = height;
    if (layoutRef.current) layoutRef.current.style.minHeight = height === null ? '' : `${height}px`;
  }, []);

  // The layout height that keeps this scroll position and a full-height filter bar in place:
  // its bottom 40px below the screen, as the bar stops 20px above it and the layout pads 60px.
  const limit = useCallback((height: number) => {
    if (!layoutRef.current || window.scrollY <= 0) return null;
    return Math.min(height, window.innerHeight + 40 - layoutRef.current.getBoundingClientRect().top);
  }, []);

  const hold = useCallback(() => {
    if (layoutRef.current) setHeld(limit(layoutRef.current.offsetHeight));
  }, [limit, setHeld]);

  useEffect(() => {
    const onScroll = () => { if (held.current !== null) setHeld(limit(held.current)); };
    window.addEventListener('scroll', onScroll, { passive: true });
    return () => window.removeEventListener('scroll', onScroll);
  }, [limit, setHeld]);

  return { layoutRef, hold };
}
