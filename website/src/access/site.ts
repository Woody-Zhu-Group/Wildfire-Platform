// A project on Pages has one static entry point. Query routes survive a reload,
// leaving the fragment available for invitation links and console tabs.
export const gateway = import.meta.env?.VITE_PAGES_GATEWAY || ""
export const credentials: RequestCredentials = gateway ? "include" : "same-origin"

export function sitePath(path: string) {
  if (!gateway) return path
  const base = import.meta.env.BASE_URL
  return path === "/" ? base : base + "?view=" + encodeURIComponent(path.slice(1))
}

export function currentPath() {
  if (!gateway) return location.pathname
  return "/" + (new URLSearchParams(location.search).get("view") || "")
}

// Only the public project address belongs in the static build.
export const contactEmail = import.meta.env?.VITE_CONTACT_EMAIL || ""
