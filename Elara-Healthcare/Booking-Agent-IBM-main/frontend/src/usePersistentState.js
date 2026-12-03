import { useCallback, useState } from 'react';

// useState that survives a page refresh (stored in localStorage). `allowed`
// guards against a stale or tampered stored value.
export function usePersistentState(key, initial, allowed) {
  const [value, setValue] = useState(() => {
    try {
      const stored = localStorage.getItem(key);
      if (stored !== null && (!allowed || allowed.includes(stored))) return stored;
    } catch {
      // storage unavailable (private mode etc.) - fall back to the default
    }
    return initial;
  });

  const update = useCallback(
    (next) => {
      setValue((prev) => {
        const resolved = typeof next === 'function' ? next(prev) : next;
        try {
          localStorage.setItem(key, resolved);
        } catch {
          // ignore storage errors
        }
        return resolved;
      });
    },
    [key]
  );

  return [value, update];
}
