export const THEMES = ['light', 'dark', 'contrast', 'system'] as const;
export type Theme = (typeof THEMES)[number];

const KEY = 'lumi.theme';
const systemIsDark = () => window.matchMedia('(prefers-color-scheme: dark)');
const systemWantsContrast = () => window.matchMedia('(prefers-contrast: more)');

export const describeTheme = (theme: Theme): string =>
  theme === 'contrast' ? 'high contrast' : theme;

export function loadTheme(): Theme {
  const saved = localStorage.getItem(KEY);
  return THEMES.find((theme) => theme === saved) ?? 'system';
}

export function saveTheme(theme: Theme): void {
  localStorage.setItem(KEY, theme);
  applyTheme();
}

/** High contrast is the dark look with stronger colours, so it needs both classes. */
function applyTheme(): void {
  const theme = loadTheme();
  const isStrong = theme === 'contrast' || (theme === 'system' && systemWantsContrast().matches);
  const isDark = theme === 'dark' || (theme === 'system' && systemIsDark().matches);
  document.documentElement.classList.toggle('theme-dark', isDark || isStrong);
  document.documentElement.classList.toggle('theme-contrast', isStrong);
}

/** Applies the saved theme now and whenever the computer changes its look. */
export function startTheme(): void {
  applyTheme();
  for (const query of [systemIsDark(), systemWantsContrast()]) {
    query.addEventListener('change', applyTheme);
  }
}
