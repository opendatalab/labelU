import React from 'react';
import { Helmet, usePageData } from 'rspress/runtime';

const SITE_ORIGIN = 'https://opendatalab.github.io';
const SITE_BASE = '/labelU';
const SITE_URL = `${SITE_ORIGIN}${SITE_BASE}`;
const OG_IMAGE_URL = `${SITE_URL}/og-cover.png`;
const LOGO_URL = `${SITE_URL}/logo.svg`;

const SEGMENT_LABELS: Record<string, { zh: string; en: string }> = {
  guide: { zh: '指南', en: 'Guide' },
  task: { zh: '创建任务', en: 'Create Task' },
  annotation: { zh: '任务标注', en: 'Annotation' },
  schema: { zh: '标注格式', en: 'Schema' },
  global: { zh: '全局工具', en: 'Global Tools' },
  image: { zh: '图片', en: 'Image' },
  video: { zh: '视频', en: 'Video' },
  audio: { zh: '音频', en: 'Audio' },
  'pre-annotation': { zh: '预标注', en: 'Pre-Annotation' },
  jsonl: { zh: 'JSONL', en: 'JSONL' },
  interface: { zh: '类型接口', en: 'Interfaces' },
  playground: { zh: '示例', en: 'Playground' },
};

function normalizeRoute(rawRoute: string): string {
  let route = rawRoute || '/';
  if (route.startsWith(SITE_BASE)) {
    route = route.slice(SITE_BASE.length) || '/';
  }
  route = route.replace(/\.html$/, '').replace(/\/index$/, '/');
  if (!route.startsWith('/')) {
    route = `/${route}`;
  }
  if (route.length > 1 && route.endsWith('/') && route !== '/en/') {
    route = route.slice(0, -1);
  }
  return route;
}

function getBilingualUrls(route: string) {
  const isEnRoute = route === '/en' || route === '/en/' || route.startsWith('/en/');
  let basePath = route;
  if (route === '/en' || route === '/en/') {
    basePath = '/';
  } else if (route.startsWith('/en/')) {
    basePath = route.slice(3);
  }

  const zhUrl = basePath === '/' ? `${SITE_URL}/` : `${SITE_URL}${basePath}`;
  const enUrl = basePath === '/' ? `${SITE_URL}/en/` : `${SITE_URL}/en${basePath}`;

  return {
    basePath,
    isEnRoute,
    zhUrl,
    enUrl,
    canonicalUrl: isEnRoute ? enUrl : zhUrl,
  };
}

export const SeoHead: React.FC = () => {
  const { page, siteData } = usePageData();
  const lang = page.lang === 'en' ? 'en' : 'zh';
  const isEn = lang === 'en';
  const is404 = page.pageType === '404';

  const normalizedRoute = normalizeRoute(page.routePath);
  const { basePath, zhUrl, enUrl, canonicalUrl } = getBilingualUrls(normalizedRoute);
  const isHome = basePath === '/';

  const frontmatter = (page.frontmatter ?? {}) as {
    title?: string;
    description?: string;
    keywords?: string;
  };

  const localeConfig = (siteData.themeConfig?.locales ?? []).find((l) => l.lang === lang);
  const fallbackDesc =
    localeConfig?.description ||
    (isEn
      ? 'LabelU is an open-source multimodal data annotation platform for image, video, and audio datasets with AI auto-annotation, S3 data sources, and team collaboration.'
      : 'LabelU 是一款开源多模态数据标注平台，覆盖图像、视频与音频标注、AI 自动标注、S3 数据源直连与多人协同标注。');

  const rawTitle = frontmatter.title || page.title || 'LabelU';
  const fullTitle = isHome
    ? frontmatter.title ||
      (isEn
        ? 'LabelU - Open-Source Multimodal Data Annotation Platform'
        : 'LabelU - 开源多模态数据标注平台')
    : rawTitle.includes('LabelU')
      ? rawTitle
      : `${rawTitle} - LabelU`;

  const description = frontmatter.description || fallbackDesc;
  const keywords =
    frontmatter.keywords ||
    (isEn
      ? 'LabelU, OpenDataLab, data annotation tool, multimodal annotation, image annotation, video annotation, audio annotation, AI auto-annotation, SAM 3, Florence-2, COCO, YOLO, S3'
      : 'LabelU, OpenDataLab, 数据标注工具, 多模态标注, 图像标注, 视频标注, 音频标注, AI 自动标注, SAM 3, Florence-2, COCO, YOLO, S3 数据源');

  const publisherOrg = {
    '@type': 'Organization',
    name: 'OpenDataLab',
    url: 'https://opendatalab.com/',
    logo: {
      '@type': 'ImageObject',
      url: LOGO_URL,
    },
    sameAs: [
      'https://opendatalab.com/',
      'https://opendatalab.com/OpenSourceTools?tool=annotation&navbarIsFixed=1',
      'https://github.com/opendatalab/labelU',
      'https://github.com/opendatalab/labelU-kit',
    ],
  };

  const homeJsonLd = [
    {
      '@context': 'https://schema.org',
      '@type': 'SoftwareApplication',
      name: 'LabelU',
      alternateName: 'OpenDataLab LabelU',
      applicationCategory: 'DeveloperApplication',
      operatingSystem: 'Linux, macOS, Windows',
      url: canonicalUrl,
      image: OG_IMAGE_URL,
      description,
      inLanguage: isEn ? 'en' : 'zh-Hans',
      isAccessibleForFree: true,
      license: 'https://github.com/opendatalab/labelU/blob/main/LICENSE',
      codeRepository: 'https://github.com/opendatalab/labelU',
      downloadUrl: 'https://pypi.org/project/labelu/',
      offers: {
        '@type': 'Offer',
        price: '0',
        priceCurrency: 'USD',
      },
      featureList: isEn
        ? [
            'Image annotation: 2D bounding box, polygon, polyline, keypoint, 3D cuboid, relation, global tag & text',
            'Video annotation: timeline segmentation, timestamps, classification, text description',
            'Audio annotation: waveform segmentation, timestamps, classification, transcription',
            'AI auto-annotation with SAM 3, Florence-2, GroundingDINO + SAM ViT-B, or custom HTTP model servers',
            'Direct AWS S3 / MinIO data source import and JSON / JSONL pre-annotation loading',
            'Multi-user collaboration with WebSocket sample locking and SQLite / MySQL backends',
            'Async dataset export in 9 formats: JSON, COCO, YOLO, Mask PNG, Pascal VOC, LabelMe, XML, CSV, TFRecord',
          ]
        : [
            '图像标注：2D 拉框、多边形、多段线、关键点、立体框、关联关系与全局标签/文本',
            '视频标注：片段分割、时间戳标记、视频分类与文本描述',
            '音频标注：波形片段分割、时间戳标记、音频分类与文本转写',
            'AI 自动标注：支持 SAM 3、Florence-2、GroundingDINO + SAM ViT-B 及自定义 HTTP 模型服务',
            'S3 数据源直连（AWS S3 / MinIO）与 JSON / JSONL 预标注一键导入',
            '多人协同标注与 WebSocket 实时样本锁，支持 SQLite 与 MySQL',
            '异步导出 9 种主流格式：JSON、COCO、YOLO、Mask PNG、Pascal VOC、LabelMe、XML、CSV、TFRecord',
          ],
      author: publisherOrg,
      publisher: publisherOrg,
    },
    {
      '@context': 'https://schema.org',
      '@type': 'WebSite',
      name: isEn ? 'LabelU Documentation' : 'LabelU 官方文档',
      url: SITE_URL + '/',
      inLanguage: ['zh-Hans', 'en'],
      publisher: publisherOrg,
    },
  ];

  const segments = basePath.split('/').filter(Boolean);
  const breadcrumbItems = [
    {
      '@type': 'ListItem',
      position: 1,
      name: isEn ? 'Home' : '首页',
      item: isEn ? `${SITE_URL}/en/` : `${SITE_URL}/`,
    },
    ...segments.map((seg, idx) => {
      const isLast = idx === segments.length - 1;
      const labelEntry = SEGMENT_LABELS[seg];
      const name = isLast
        ? rawTitle
        : labelEntry
          ? isEn
            ? labelEntry.en
            : labelEntry.zh
          : seg;
      const partial = `/${segments.slice(0, idx + 1).join('/')}`;
      const itemUrl = isEn ? `${SITE_URL}/en${partial}` : `${SITE_URL}${partial}`;
      return {
        '@type': 'ListItem',
        position: idx + 2,
        name,
        item: itemUrl,
      };
    }),
  ];

  const docJsonLd = [
    {
      '@context': 'https://schema.org',
      '@type': 'TechArticle',
      headline: rawTitle,
      description,
      url: canonicalUrl,
      inLanguage: isEn ? 'en' : 'zh-Hans',
      image: OG_IMAGE_URL,
      author: publisherOrg,
      publisher: publisherOrg,
      mainEntityOfPage: {
        '@type': 'WebPage',
        '@id': canonicalUrl,
      },
      isPartOf: {
        '@type': 'WebSite',
        name: isEn ? 'LabelU Documentation' : 'LabelU 官方文档',
        url: `${SITE_URL}/`,
      },
    },
    {
      '@context': 'https://schema.org',
      '@type': 'BreadcrumbList',
      itemListElement: breadcrumbItems,
    },
  ];

  const jsonLdList = is404 ? [] : isHome ? homeJsonLd : docJsonLd;

  return (
    <Helmet>
      <html lang={isEn ? 'en' : 'zh-Hans'} />
      <title>{fullTitle}</title>
      <meta name="description" content={description} />
      <meta name="keywords" content={keywords} />
      <meta name="robots" content={is404 ? 'noindex, nofollow' : 'index, follow'} />

      {!is404 && <link rel="canonical" href={canonicalUrl} />}
      {!is404 && <link rel="alternate" hrefLang="zh-Hans" href={zhUrl} />}
      {!is404 && <link rel="alternate" hrefLang="en" href={enUrl} />}
      {!is404 && <link rel="alternate" hrefLang="x-default" href={enUrl} />}
      <link rel="alternate" type="text/plain" title="LLMs Index" href={`${SITE_URL}/llms.txt`} />

      {/* Open Graph */}
      <meta property="og:site_name" content="LabelU" />
      <meta property="og:type" content={isHome ? 'website' : 'article'} />
      <meta property="og:title" content={fullTitle} />
      <meta property="og:description" content={description} />
      {!is404 && <meta property="og:url" content={canonicalUrl} />}
      <meta property="og:image" content={OG_IMAGE_URL} />
      <meta property="og:image:width" content="1200" />
      <meta property="og:image:height" content="630" />
      <meta property="og:locale" content={isEn ? 'en_US' : 'zh_CN'} />
      <meta property="og:locale:alternate" content={isEn ? 'zh_CN' : 'en_US'} />

      {/* Twitter Card */}
      <meta name="twitter:card" content="summary_large_image" />
      <meta name="twitter:title" content={fullTitle} />
      <meta name="twitter:description" content={description} />
      <meta name="twitter:image" content={OG_IMAGE_URL} />

      {/* JSON-LD Structured Data */}
      {jsonLdList.map((schema, idx) => (
        <script key={idx} type="application/ld+json">
          {JSON.stringify(schema)}
        </script>
      ))}
    </Helmet>
  );
};

export default SeoHead;
