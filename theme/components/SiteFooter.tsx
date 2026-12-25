import React from 'react';
import { useI18n } from 'rspress/runtime';

export const SiteFooter: React.FC = () => {
  const t = useI18n();

  return (
    <footer className="border-t border-slate-200/80 bg-white text-xs text-slate-500 dark:border-slate-800 dark:bg-[#12161f] dark:text-slate-400">
      <div className="mx-auto flex max-w-6xl flex-col items-center justify-between gap-3 px-5 py-6 sm:flex-row sm:px-8">
        <div>Powered by OpenDataLab · Apache-2.0</div>
        <div className="flex flex-wrap items-center gap-x-5 gap-y-1">
          <a
            href="https://opendatalab.com/OpenSourceTools?tool=annotation&navbarIsFixed=1"
            target="_blank"
            rel="noreferrer"
            className="transition-colors hover:text-[#0d53de] dark:hover:text-[#69b1ff]"
          >
            {t('footerLinkOdlTools')}
          </a>
          <a
            href="https://labelu.shlab.tech/"
            target="_blank"
            rel="noreferrer"
            className="transition-colors hover:text-[#0d53de] dark:hover:text-[#69b1ff]"
          >
            {t('onlineDemo')}
          </a>
          <a
            href="https://github.com/opendatalab/labelU-kit"
            target="_blank"
            rel="noreferrer"
            className="transition-colors hover:text-[#0d53de] dark:hover:text-[#69b1ff]"
          >
            LabelU-Kit
          </a>
          <a
            href="https://github.com/opendatalab/labelU"
            target="_blank"
            rel="noreferrer"
            className="transition-colors hover:text-[#0d53de] dark:hover:text-[#69b1ff]"
          >
            GitHub
          </a>
        </div>
      </div>
    </footer>
  );
};

export default SiteFooter;
