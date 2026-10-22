import { useEffect, useMemo, useState } from 'react';

// "Now" as the server sees it. The offset is taken when the state arrives, so a
// wrong clock on the phone does not move the countdown. The tick re-renders once
// a second and again when the tab becomes visible.
export function useServerClock(serverNow) {
  const offset = useMemo(() => {
    const parsed = Date.parse(serverNow);
    return Number.isNaN(parsed) ? 0 : parsed - Date.now();
  }, [serverNow]);
  const [, tick] = useState(0);
  useEffect(() => {
    const bump = () => tick((n) => n + 1);
    const timer = setInterval(bump, 1000);
    document.addEventListener('visibilitychange', bump);
    return () => {
      clearInterval(timer);
      document.removeEventListener('visibilitychange', bump);
    };
  }, []);
  return () => Date.now() + offset;
}
