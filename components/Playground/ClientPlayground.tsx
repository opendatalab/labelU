import React, { useEffect, useState } from 'react';
import { useLang } from 'rspress/runtime';

interface ClientPlaygroundProps {
  kind: 'image' | 'video' | 'audio';
}

export const ClientPlayground: React.FC<ClientPlaygroundProps> = ({ kind }) => {
  const lang = useLang();
  const [Component, setComponent] = useState<React.ComponentType | null>(null);

  useEffect(() => {
    let cancelled = false;
    const load = async () => {
      const mod =
        kind === 'image'
          ? await import('./image')
          : kind === 'video'
            ? await import('./video')
            : await import('./audio');
      if (!cancelled) {
        setComponent(() => mod.default);
      }
    };
    load();
    return () => {
      cancelled = true;
    };
  }, [kind]);

  if (!Component) {
    return (
      <div className="flex min-h-[60vh] items-center justify-center text-sm text-slate-500 dark:text-slate-400">
        {lang === 'en' ? 'Loading interactive playground...' : '正在加载交互式标注示例...'}
      </div>
    );
  }

  return <Component />;
};

export default ClientPlayground;
