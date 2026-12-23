/** The sign-in a page belongs to. Its CSRF cookie is made at sign-in, kept for the session and removed at sign-out,
 * and every tab sees it. So a tab can notice, without asking the server, that somebody signed out or in elsewhere. */
export function csrf(cookies: string = document.cookie): string {
  const value = cookies.split("; ").find(item => item.startsWith("ragdev_csrf="));
  return decodeURIComponent(value?.slice("ragdev_csrf=".length) ?? "");
}

export type SessionChange = "same" | "ended" | "another";

export const sessionChange = (mine: string, now: string): SessionChange =>
  now === mine ? "same" : now ? "another" : "ended";

export const PAGES = {ask: "/", documents: "/documents", admin: "/admin"} as const;
export type Page = keyof typeof PAGES;

/** The page an address names. Only administrators have the last one. */
export function pageAt(path: string, admin: boolean): Page {
  if (path === PAGES.documents) return "documents";
  return path === PAGES.admin && admin ? "admin" : "ask";
}

export const signInLink = (path: string) => path === "/" ? "/login" : `/login?return_to=${encodeURIComponent(path)}`;
