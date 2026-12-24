/** Light or dark. The app follows the system until the user chooses with the switch. */
const KEY = 'theme'

export const systemDark = () => window.matchMedia('(prefers-color-scheme: dark)')

export function isDark(): boolean {
  const chosen = document.documentElement.dataset.theme
  return chosen ? chosen === 'dark' : systemDark().matches
}

/** Called before the first render, so the page does not change colour after it shows. */
export function applySavedTheme() {
  try {
    const saved = localStorage.getItem(KEY)
    if (saved === 'light' || saved === 'dark') document.documentElement.dataset.theme = saved
  } catch {
    // Storage can be blocked. The system setting then applies.
  }
}

export function chooseTheme(dark: boolean) {
  const theme = dark ? 'dark' : 'light'
  document.documentElement.dataset.theme = theme
  try {
    localStorage.setItem(KEY, theme)
  } catch {
    // The choice then lasts until the page is reloaded.
  }
}
