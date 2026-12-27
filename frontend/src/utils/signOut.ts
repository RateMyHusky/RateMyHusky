/* Tells the server to end the account's sessions, after this browser has dropped its own token. */

/** Waits before the second and third tries. */
export const RETRY_WAITS_MS = [1000, 3000];
/** How long one try may take. The server may still finish a slower one, so it isn't sent again. */
export const TRY_TIMEOUT_MS = 10_000;

const pause = (ms: number) => new Promise<void>((done) => setTimeout(done, ms));

/** True once the server says the sessions are ended; false when it couldn't be told, so the
 *  account's other devices may still be signed in. Never rejects.
 *  superseded: there is a newer sign-in here, which another try would end too.
 *  onResponse: true when the page is leaving (the maintenance redirect), so there's nothing to say. */
export async function revokeSession(
  url: string,
  token: string,
  { superseded, onResponse, wait = pause }: {
    superseded: () => boolean;
    onResponse: (res: Response) => boolean;
    wait?: (ms: number) => Promise<void>;
  },
): Promise<boolean> {
  for (let i = 0; ; i++) {
    const gaveUp = new AbortController();
    const timer = setTimeout(() => gaveUp.abort(), TRY_TIMEOUT_MS);
    try {
      const res = await fetch(url, {
        method: 'POST',
        headers: { Authorization: `Bearer ${token}` },
        keepalive: true,   // the server still hears about it if the tab closes right away
        signal: gaveUp.signal,
      });
      if (onResponse(res)) return true;
      if (res.ok) {
        // A server from before "revoked" existed answers without it: nothing to retry.
        const body = await res.json() as { revoked?: boolean } | null;
        if (body?.revoked !== false) return true;
      }
    } catch {
      if (gaveUp.signal.aborted) return false;
      // offline or a dropped connection: try again
    } finally {
      clearTimeout(timer);
    }
    if (i >= RETRY_WAITS_MS.length) return false;
    await wait(RETRY_WAITS_MS[i]);
    if (superseded()) return false;
  }
}
