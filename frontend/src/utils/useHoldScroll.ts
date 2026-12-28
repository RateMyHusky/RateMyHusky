import { useCallback, useEffect, useLayoutEffect, useRef } from 'react';

const TOP_GAP = 88;       // where the sticky filter bar sits, just below the navbar
const MIN_VISIBLE = 150;  // less of the results than this on screen looks like an empty page

/**
 * Keeps the page still while a filter change swaps the results: loading cards or a short result
 * list make the page shorter, and the browser would then pull a scrolled page (and the sticky
 * filter bar) up. Call hold() before the change; the kept space goes as the user scrolls back up.
 * If the new results end up above the screen, it scrolls up to them once they load.
 */
export function useHoldScroll(loading: boolean) {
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

  useLayoutEffect(() => {
    if (loading || held.current === null) return;
    const results = layoutRef.current?.querySelector('.catalog-grid, .catalog-list, .catalog-empty');
    if (!results) return;
    const { top, bottom } = results.getBoundingClientRect();
    if (top < TOP_GAP && bottom < TOP_GAP + MIN_VISIBLE) window.scrollBy(0, top - TOP_GAP);
  }, [loading]);

  return { layoutRef, hold };
}
