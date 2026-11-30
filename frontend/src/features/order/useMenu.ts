import { useEffect, useState } from 'react';
import type { LoadState, MenuItem } from './types';

export function useMenu() {
  const [items, setItems] = useState<MenuItem[]>([]);
  const [loadState, setLoadState] = useState<LoadState>('loading');
  const [retryKey, setRetryKey] = useState(0);

  useEffect(() => {
    const controller = new AbortController();
    setLoadState('loading');
    fetch('/api/menus', { signal: controller.signal })
      .then((response) => { if (!response.ok) throw new Error('menu unavailable'); return response.json(); })
      .then((data: { items: MenuItem[] }) => {
        if (!Array.isArray(data.items) || !data.items.length || data.items.some((item) => !item.id || !item.name || !Array.isArray(item.categories))) throw new Error('invalid menu data');
        setItems(data.items); setLoadState('ready');
      })
      .catch((error) => { if (error.name !== 'AbortError') { setItems([]); setLoadState('error'); } });
    return () => controller.abort();
  }, [retryKey]);
  return { items, loadState, retry: () => setRetryKey((key) => key + 1) };
}
