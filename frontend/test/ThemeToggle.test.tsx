/** @vitest-environment jsdom */
import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';
import { render, screen, fireEvent, cleanup } from '@testing-library/react';
import { ThemeToggle } from '../src/components/ThemeToggle';
import { THEME_STORAGE_KEY, getStoredTheme, initTheme } from '../src/theme';

function mockOsDark(dark: boolean) {
  window.matchMedia = vi.fn().mockImplementation((query: string) => ({
    matches: dark && query.includes('dark'),
    media: query,
    addEventListener: vi.fn(),
    removeEventListener: vi.fn(),
  })) as unknown as typeof window.matchMedia;
}

const root = () => document.documentElement.getAttribute('data-theme');

describe('ThemeToggle', () => {
  beforeEach(() => {
    window.localStorage.clear();
    document.documentElement.removeAttribute('data-theme');
  });
  afterEach(() => {
    cleanup();
    vi.restoreAllMocks();
  });

  it('defaults to light when the OS prefers light', () => {
    mockOsDark(false);
    render(<ThemeToggle />);
    expect(root()).toBe('light');
    expect(screen.getByRole('button', { name: 'Switch to dark theme' })).toBeTruthy();
  });

  it('defaults to dark when the OS prefers dark', () => {
    mockOsDark(true);
    render(<ThemeToggle />);
    expect(root()).toBe('dark');
    expect(screen.getByRole('button', { name: 'Switch to light theme' })).toBeTruthy();
  });

  it('switches theme and persists the choice', () => {
    mockOsDark(false);
    render(<ThemeToggle />);
    fireEvent.click(screen.getByRole('button', { name: 'Switch to dark theme' }));
    expect(root()).toBe('dark');
    expect(window.localStorage.getItem(THEME_STORAGE_KEY)).toBe('dark');
    fireEvent.click(screen.getByRole('button', { name: 'Switch to light theme' }));
    expect(root()).toBe('light');
    expect(getStoredTheme()).toBe('light');
  });

  it('a stored choice overrides the OS preference', () => {
    mockOsDark(true);
    window.localStorage.setItem(THEME_STORAGE_KEY, 'light');
    initTheme();
    expect(root()).toBe('light');
    render(<ThemeToggle />);
    expect(screen.getByRole('button', { name: 'Switch to dark theme' })).toBeTruthy();
  });

  it('ignores invalid stored values', () => {
    mockOsDark(false);
    window.localStorage.setItem(THEME_STORAGE_KEY, 'purple');
    expect(getStoredTheme()).toBeNull();
  });

  it('still toggles when localStorage throws', () => {
    mockOsDark(false);
    vi.spyOn(Storage.prototype, 'getItem').mockImplementation(() => { throw new Error('blocked'); });
    vi.spyOn(Storage.prototype, 'setItem').mockImplementation(() => { throw new Error('blocked'); });
    render(<ThemeToggle />);
    fireEvent.click(screen.getByRole('button', { name: 'Switch to dark theme' }));
    expect(root()).toBe('dark');
  });
});
