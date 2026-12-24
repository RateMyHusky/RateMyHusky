// Loads the wheel pool once and shares it. A failed or too-small load is
// forgotten, so the next call tries again.
export function createPoolLoader<T>(fetchPool: () => Promise<T[]>, minSize: number): () => Promise<T[]> {
  let request: Promise<T[]> | null = null;
  return () => {
    if (request) return request;
    const current = fetchPool().then((pool) => {
      if (pool.length < minSize) throw new Error('pool too small');
      return pool;
    });
    request = current;
    current.catch(() => { request = null; });
    return current;
  };
}

// Fisher-Yates: every order equally likely, unlike sort(() => Math.random() - 0.5)
export function shuffle<T>(items: T[]): T[] {
  const out = [...items];
  for (let i = out.length - 1; i > 0; i--) {
    const j = Math.floor(Math.random() * (i + 1));
    [out[i], out[j]] = [out[j], out[i]];
  }
  return out;
}
