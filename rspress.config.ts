import * as path from 'path';
import { defineConfig } from 'rspress/config';
import { pluginGoogleAnalytics } from 'rsbuild-plugin-google-analytics';
import { pluginPreview } from '@rspress/plugin-preview';

export default defineConfig({
  root: path.join(__dirname, 'docs'),
  title: 'LabelU',
  lang: 'zh',
  base: '/labelU/',
  description:
    'LabelU is a comprehensive open-source multimodal data annotation platform for image, video, and audio datasets with AI auto-annotation, S3 data sources, and real-time team collaboration.',
  icon: '/logo.svg',
  logoText: 'LabelU',
  logo: {
    light: '/logo.svg',
    dark: '/logo.svg',
  },
  plugins: [pluginPreview()],
  builderConfig: {
    plugins: [pluginGoogleAnalytics({ id: 'G-VZ82VW0WEH' })],
    source: {
      alias: {
        components: path.join(__dirname, 'components'),
        theme: path.join(__dirname, 'theme'),
        '@en': path.join(__dirname, 'docs/en'),
        '@zh': path.join(__dirname, 'docs/zh'),
      },
    },
  },
  route: {
    cleanUrls: true,
  },
  globalStyles: path.join(__dirname, 'styles/index.css'),
  themeConfig: {
    locales: [
      {
        lang: 'en',
        label: 'English',
        title: 'LabelU',
        outlineTitle: 'On this page',
        prevPageText: 'Previous',
        nextPageText: 'Next',
        description:
          'LabelU is a comprehensive open-source multimodal data annotation platform for image, video, and audio datasets with AI auto-annotation, S3 data sources, and real-time team collaboration.',
        editLink: {
          docRepoBaseUrl: 'https://github.com/opendatalab/labelU/tree/website/docs',
          text: 'Edit this page on GitHub',
        },
      },
      {
        lang: 'zh',
        label: '简体中文',
        title: 'LabelU',
        outlineTitle: '目录',
        prevPageText: '上一页',
        nextPageText: '下一页',
        description:
          'LabelU 是一款开源的多模态数据标注平台，覆盖图像、视频与音频标注、AI 自动标注、S3 数据源直连与多人协同标注，助力高质量模型训练数据生产。',
        editLink: {
          docRepoBaseUrl: 'https://github.com/opendatalab/labelU/tree/website/docs',
          text: '在 GitHub 上编辑此页',
        },
      },
    ],
    socialLinks: [
      {
        icon: {
          svg: `<span class="lu-nav-pill">
            <span>LabelU-Kit</span>
            <svg viewBox="0 0 16 16" width="12" height="12" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
              <path d="M6.5 3.5H12.5V9.5" />
              <path d="M12.5 3.5L5.5 10.5" />
            </svg>
          </span>`,
        },
        mode: 'link',
        content: 'https://github.com/opendatalab/labelU-kit#readme',
      },
      {
        icon: 'github',
        mode: 'link',
        content: 'https://github.com/opendatalab/labelU',
      },
    ],
  },
});
