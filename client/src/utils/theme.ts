export const THEMES = ['light', 'dark', 'system'] as const;
export type Theme = (typeof THEMES)[number];

const KEY = 'lumi.theme';
const systemIsDark = () => window.matchMedia('(prefers-color-scheme: dark)');

export function loadTheme(): Theme {
  const saved = localStorage.getItem(KEY);
  return THEMES.find((theme) => theme === saved) ?? 'system';
}

export function saveTheme(theme: Theme): void {
  localStorage.setItem(KEY, theme);
  applyTheme();
}

function applyTheme(): void {
  const theme = loadTheme();
  const isDark = theme === 'dark' || (theme === 'system' && systemIsDark().matches);
  document.documentElement.classList.toggle('theme-dark', isDark);
}

/** Applies the saved theme now and whenever the computer changes between light and dark. */
export function startTheme(): void {
  applyTheme();
  systemIsDark().addEventListener('change', applyTheme);
}
