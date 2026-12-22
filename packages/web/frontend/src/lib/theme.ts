export type Theme = "system" | "light" | "dark";

const NAME = "taxfill_theme";

// The port changes at every launch and localStorage belongs to one port, so the choice sits in a cookie.
export function readTheme(): Theme {
  const value = new RegExp(`(?:^|; )${NAME}=(light|dark)(?:;|$)`).exec(document.cookie)?.[1];
  return (value as Theme | undefined) ?? "system";
}

export function applyTheme(theme: Theme): void {
  if (theme === "system") delete document.documentElement.dataset.theme;
  else document.documentElement.dataset.theme = theme;
}

export function saveTheme(theme: Theme): void {
  const age = theme === "system" ? 0 : 60 * 60 * 24 * 365;
  document.cookie = `${NAME}=${theme}; Path=/; Max-Age=${age}; SameSite=Strict`;
  applyTheme(theme);
}
