import React, { useState } from 'react';
import { useI18n, useLang, withBase } from 'rspress/runtime';
import SiteFooter from 'theme/components/SiteFooter';

const INSTALL_CMD = 'pip install labelu && labelu';
const ODL_TOOLS_URL = 'https://opendatalab.com/OpenSourceTools?tool=annotation&navbarIsFixed=1';

export const HomePage: React.FC = () => {
  const t = useI18n();
  const lang = useLang();
  const prefix = lang === 'en' ? '/en' : '';
  const href = (path: string) => withBase(`${prefix}${path}`);

  const [copied, setCopied] = useState(false);

  const handleCopy = async () => {
    try {
      if (typeof navigator !== 'undefined' && navigator.clipboard) {
        await navigator.clipboard.writeText(INSTALL_CMD);
        setCopied(true);
        window.setTimeout(() => setCopied(false), 1800);
      }
    } catch {
      setCopied(false);
    }
  };

  const features = [
    {
      key: 'image',
      title: t('featImageTitle'),
      desc: t('featImageDesc'),
      to: href('/playground/image'),
      icon: (
        <svg className="h-[18px] w-[18px]" viewBox="0 0 20 20" fill="none" stroke="currentColor" strokeWidth="1.6">
          <rect x="3" y="3.5" width="14" height="13" rx="2" />
          <rect x="6.5" y="6.5" width="7" height="6" rx="1" strokeDasharray="2.5 1.5" />
          <circle cx="6.5" cy="6.5" r="1.1" fill="currentColor" stroke="none" />
          <circle cx="13.5" cy="12.5" r="1.1" fill="currentColor" stroke="none" />
        </svg>
      ),
    },
    {
      key: 'video',
      title: t('featVideoTitle'),
      desc: t('featVideoDesc'),
      to: href('/playground/video'),
      icon: (
        <svg className="h-[18px] w-[18px]" viewBox="0 0 20 20" fill="none" stroke="currentColor" strokeWidth="1.6">
          <rect x="2.5" y="4" width="15" height="12" rx="2" />
          <path d="M8.5 7.8l4.2 2.2-4.2 2.2V7.8z" fill="currentColor" stroke="none" />
        </svg>
      ),
    },
    {
      key: 'audio',
      title: t('featAudioTitle'),
      desc: t('featAudioDesc'),
      to: href('/playground/audio'),
      icon: (
        <svg
          className="h-[18px] w-[18px]"
          viewBox="0 0 20 20"
          fill="none"
          stroke="currentColor"
          strokeWidth="1.7"
          strokeLinecap="round"
        >
          <path d="M3.5 10v0M6.8 7v6M10 4.5v11M13.2 6.8v6.4M16.5 8.8v2.4" />
        </svg>
      ),
    },
    {
      key: 'ai',
      title: t('featAiTitle'),
      desc: t('featAiDesc'),
      to: href('/guide/annotation/ai-annotation'),
      icon: (
        <svg
          className="h-[18px] w-[18px]"
          viewBox="0 0 20 20"
          fill="none"
          stroke="currentColor"
          strokeWidth="1.5"
          strokeLinecap="round"
          strokeLinejoin="round"
        >
          <rect x="5.5" y="5.5" width="9" height="9" rx="1.5" />
          <rect x="8.2" y="8.2" width="3.6" height="3.6" rx="0.6" />
          <path d="M8 2.8v2.7M12 2.8v2.7M8 14.5v2.7M12 14.5v2.7M2.8 8h2.7M2.8 12h2.7M14.5 8h2.7M14.5 12h2.7" />
        </svg>
      ),
    },
    {
      key: 's3',
      title: t('featS3Title'),
      desc: t('featS3Desc'),
      to: href('/guide/task/datasource'),
      icon: (
        <svg className="h-[18px] w-[18px]" viewBox="0 0 20 20" fill="none" stroke="currentColor" strokeWidth="1.6">
          <ellipse cx="10" cy="5.5" rx="6.2" ry="2.4" />
          <path d="M3.8 5.5v9c0 1.3 2.8 2.4 6.2 2.4s6.2-1.1 6.2-2.4v-9" />
          <path d="M3.8 10c0 1.3 2.8 2.4 6.2 2.4s6.2-1.1 6.2-2.4" />
        </svg>
      ),
    },
    {
      key: 'collab',
      title: t('featCollabTitle'),
      desc: t('featCollabDesc'),
      to: href('/guide/collaboration'),
      icon: (
        <svg className="h-[18px] w-[18px]" viewBox="0 0 20 20" fill="none" stroke="currentColor" strokeWidth="1.6">
          <circle cx="7.5" cy="7" r="2.5" />
          <path d="M3 15.5c0-2.2 2-3.8 4.5-3.8s4.5 1.6 4.5 3.8" strokeLinecap="round" />
          <circle cx="13.8" cy="7.5" r="2" />
          <path d="M13.5 12c1.9.2 3.5 1.5 3.5 3.5" strokeLinecap="round" />
        </svg>
      ),
    },
  ];

  return (
    <div className="flex min-h-[calc(100vh-var(--rp-nav-height))] flex-col bg-white text-slate-900 dark:bg-[#12161f] dark:text-slate-100">
      <main className="flex-1">
        {/* Clean Documentation Hero */}
        <section className="border-b border-slate-200/80 dark:border-slate-800/80">
          <div className="mx-auto max-w-4xl px-5 py-14 text-center sm:px-8 sm:py-16">
            <h1 className="text-4xl font-bold tracking-tight text-[#0d53de] dark:text-[#4096ff] sm:text-5xl">
              LabelU
            </h1>

            <p className="mt-3 text-xl font-semibold text-slate-900 dark:text-slate-100 sm:text-2xl">
              {lang === 'en' ? (
                <>
                  Data Annotation Tool from{' '}
                  <a
                    href={ODL_TOOLS_URL}
                    target="_blank"
                    rel="noreferrer"
                    className="underline decoration-slate-300 underline-offset-4 transition-colors hover:text-[#0d53de] hover:decoration-[#0d53de] dark:decoration-slate-600 dark:hover:text-[#69b1ff]"
                  >
                    OpenDataLab
                  </a>
                </>
              ) : (
                <>
                  <a
                    href={ODL_TOOLS_URL}
                    target="_blank"
                    rel="noreferrer"
                    className="underline decoration-slate-300 underline-offset-4 transition-colors hover:text-[#0d53de] hover:decoration-[#0d53de] dark:decoration-slate-600 dark:hover:text-[#69b1ff]"
                  >
                    OpenDataLab
                  </a>{' '}
                  开源数据标注工具
                </>
              )}
            </p>

            <p className="mx-auto mt-3 max-w-xl text-sm leading-relaxed text-slate-600 dark:text-slate-400 sm:text-base">
              {t('homeTagline')}
            </p>

            {/* Action Buttons */}
            <div className="mt-7 flex flex-wrap items-center justify-center gap-3">
              <a
                href={href('/guide/introduction')}
                className="inline-flex items-center rounded-lg bg-[#0d53de] px-5 py-2.5 text-sm font-medium text-white transition-colors hover:bg-[#3477eb] active:bg-[#0238b8]"
              >
                {t('homeCtaStart')}
              </a>

              <a
                href="https://labelu.shlab.tech/"
                target="_blank"
                rel="noreferrer"
                className="inline-flex items-center rounded-lg border border-slate-300 bg-white px-5 py-2.5 text-sm font-medium text-slate-700 transition-colors hover:border-[#0d53de] hover:text-[#0d53de] dark:border-slate-700 dark:bg-[#181d28] dark:text-slate-200 dark:hover:border-[#4096ff] dark:hover:text-[#69b1ff]"
              >
                {t('onlineDemo')}
              </a>

              <a
                href="https://github.com/opendatalab/labelU"
                target="_blank"
                rel="noreferrer"
                className="inline-flex items-center rounded-lg border border-slate-200 bg-slate-50 px-5 py-2.5 text-sm font-medium text-slate-700 transition-colors hover:border-slate-300 hover:bg-slate-100 dark:border-slate-800 dark:bg-[#181d28]/70 dark:text-slate-300 dark:hover:border-slate-700 dark:hover:text-white"
              >
                GitHub
              </a>
            </div>

            {/* Single-line pip quickstart */}
            <div className="mx-auto mt-6 inline-flex max-w-full items-center gap-3 rounded-lg border border-slate-200 bg-[#f7f9fc] py-1.5 pr-1.5 pl-3.5 dark:border-slate-800 dark:bg-[#181d28]">
              <code className="overflow-x-auto whitespace-nowrap font-mono text-xs text-slate-800 dark:text-slate-200">
                <span className="mr-2 select-none text-[#0d53de] dark:text-[#4096ff]">$</span>
                {INSTALL_CMD}
              </code>
              <button
                type="button"
                onClick={handleCopy}
                className="shrink-0 rounded-md border border-slate-200 bg-white px-2.5 py-1 font-mono text-xs text-slate-600 transition-colors hover:border-[#0d53de] hover:text-[#0d53de] dark:border-slate-700 dark:bg-[#12161f] dark:text-slate-300 dark:hover:border-[#4096ff] dark:hover:text-[#69b1ff]"
              >
                {copied ? t('qsCopied') : t('qsCopy')}
              </button>
            </div>
          </div>
        </section>

        {/* Core Capabilities Grid (6 clean cards) */}
        <section className="mx-auto max-w-6xl px-5 py-12 sm:px-8">
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-3">
            {features.map((item) => (
              <a
                key={item.key}
                href={item.to}
                className="group block rounded-xl border border-slate-200/90 bg-[#f9fbfe] p-5 transition-colors hover:border-[#91caff] hover:bg-white dark:border-slate-800 dark:bg-[#171c26] dark:hover:border-[#4096ff]/50 dark:hover:bg-[#1b2230]"
              >
                <div className="flex items-center gap-2.5">
                  <span className="inline-flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-[#e6f2ff] text-[#0d53de] dark:bg-[#0d53de]/20 dark:text-[#69b1ff]">
                    {item.icon}
                  </span>
                  <h2 className="text-base font-semibold text-slate-900 group-hover:text-[#0d53de] dark:text-white dark:group-hover:text-[#69b1ff]">
                    {item.title}
                  </h2>
                </div>
                <p className="mt-2.5 text-sm leading-relaxed text-slate-600 dark:text-slate-400">
                  {item.desc}
                </p>
              </a>
            ))}
          </div>
        </section>
      </main>

      <SiteFooter />
    </div>
  );
};

export default HomePage;
