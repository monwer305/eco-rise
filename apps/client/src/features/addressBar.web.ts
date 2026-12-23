// Replaces the current history entry with the same path minus its query and hash, keeping the
// router's history state.
export function stripQueryFromAddressBar(): void {
  const { pathname, search, hash } = window.location;
  if (search === "" && hash === "") return;
  window.history.replaceState(window.history.state, "", pathname);
}
