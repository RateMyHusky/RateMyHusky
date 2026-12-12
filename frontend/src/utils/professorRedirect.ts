// Where to send a professor page that loaded under a different slug than the one typed
// (an old or merged-away slug resolves to the survivor's page). null when no redirect is needed.
export function professorRedirect(typedSlug: string, loadedSlug: string, search: string, hash: string): string | null {
  return typedSlug === loadedSlug ? null : `/professors/${loadedSlug}${search}${hash}`;
}
