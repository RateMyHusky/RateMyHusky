import { useCallback, useEffect, useRef, useState, type SetStateAction } from 'react';
import { useLocation, useNavigate, useNavigationType, useSearchParams } from 'react-router-dom';

const FROM_FILTERS = { fromFilters: true };

/** Whether this entry was just written by the filters, not reached by a link or Back/Forward. */
export const isFromFilters = (state: unknown, navType: string) =>
  navType !== 'POP' && !!(state as { fromFilters?: boolean } | null)?.fromFilters;

/**
 * A catalog's filters, kept in the URL so the view is shareable and Back/Forward step through it.
 * setFilters(next, true) adds a history entry (a discrete pick); without it the current entry is
 * replaced, so typing and slider drags aren't a keystroke-by-keystroke Back.
 *
 * On Back/Forward or a link the URL wins: until that entry has been loaded into `filters`, they
 * still describe the page being left, and writing them would undo the navigation. The first page
 * load counts too, so an odd URL such as ?sort=bogus is left as typed until the first change.
 *
 * leaveTo gives the URL to go to when the filters no longer fit the page's path (a department page
 * whose department was changed), or null to stay.
 */
export function useUrlFilters<F extends object>(
  parse: (sp: URLSearchParams) => F,
  build: (filters: F) => URLSearchParams,
  leaveTo?: (filters: F) => string | null,
) {
  const [searchParams, setSearchParams] = useSearchParams();
  const navigate = useNavigate();
  const navType = useNavigationType();
  const { key: locationKey, state } = useLocation();
  const ownEntry = isFromFilters(state, navType);
  const pushNext = useRef(false);
  const loadedKey = useRef<string | null>(null);   // the history entry that filters already match or have moved on from
  const [filters, setFilterState] = useState<F>(() => parse(searchParams));

  useEffect(() => {
    const push = pushNext.current;
    pushNext.current = false;
    if (ownEntry) loadedKey.current = locationKey;
    if (loadedKey.current !== locationKey) return;
    const elsewhere = leaveTo?.(filters);
    if (elsewhere) {
      navigate(elsewhere, { replace: !push, state: FROM_FILTERS });
      return;
    }
    const next = build(filters);
    if (next.toString() !== searchParams.toString()) {
      setSearchParams(next, { replace: !push, state: FROM_FILTERS });
    }
  }, [filters, searchParams, setSearchParams, navigate, ownEntry, locationKey, build, leaveTo]);

  // Keep in-memory filters synced when the URL changes externally (Back/Forward, shared links).
  useEffect(() => {
    if (loadedKey.current === locationKey) return;
    loadedKey.current = locationKey;
    const fromUrl = parse(searchParams);
    setFilterState(prev =>
      (Object.keys(fromUrl) as (keyof F)[]).every(k => prev[k] === fromUrl[k]) ? prev : fromUrl);
  }, [searchParams, locationKey, parse]);

  const setFilters = useCallback((next: SetStateAction<F>, push = false) => {
    if (push) pushNext.current = true;
    setFilterState(next);
  }, []);

  return { filters, setFilters, searchParams };
}
