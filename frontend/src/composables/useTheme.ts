import { ref, onMounted } from 'vue';

const THEME_KEY = 'cryptoquant-theme';
const STORAGE_KEY = 'cryptoquant-theme-preferred';

export type Theme = 'dark' | 'light';

const theme = ref<Theme>('dark');
let initialized = false;

function applyTheme(t: Theme) {
  theme.value = t;
  document.documentElement.setAttribute('data-theme', t);
  try {
    localStorage.setItem(STORAGE_KEY, t);
  } catch { /* localStorage may be unavailable */ }
}

function getPreferredTheme(): Theme {
  try {
    const stored = localStorage.getItem(STORAGE_KEY);
    if (stored === 'light' || stored === 'dark') return stored;
  } catch { /* localStorage may be unavailable */ }
  return 'dark';
}

export function useTheme() {
  if (!initialized) {
    theme.value = getPreferredTheme();
    initialized = true;
  }

  function toggleTheme() {
    applyTheme(theme.value === 'dark' ? 'light' : 'dark');
  }

  function setTheme(t: Theme) {
    applyTheme(t);
  }

  return { theme, toggleTheme, setTheme };
}

// Auto-apply on module load (before Vue mounts) to prevent flash
(function initTheme() {
  const preferred = getPreferredTheme();
  document.documentElement.setAttribute('data-theme', preferred);
})();
