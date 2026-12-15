import React from 'react';
import { Moon, Sun } from 'lucide-react';
import { useTheme } from '../theme';

/** Light/dark switch. Shows the icon of the theme you will switch TO. */
export const ThemeToggle: React.FC<{ className?: string }> = ({ className = 'topbar-icon' }) => {
  const { theme, toggle } = useTheme();
  const label = theme === 'dark' ? 'Switch to light theme' : 'Switch to dark theme';
  return (
    <button type="button" className={className} onClick={toggle} title={label} aria-label={label}>
      {theme === 'dark' ? <Sun size={15} /> : <Moon size={15} />}
    </button>
  );
};
