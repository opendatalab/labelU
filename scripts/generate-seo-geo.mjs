import fs from 'node:fs';
import path from 'node:path';
import { execSync } from 'node:child_process';
import { fileURLToPath } from 'node:url';

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const ROOT = path.resolve(__dirname, '..');
const DOCS_DIR = path.join(ROOT, 'docs');
const BUILD_DIR = path.join(ROOT, 'doc_build');

const SITE_URL = 'https://opendatalab.github.io/labelU';
const TODAY = new Date().toISOString().slice(0, 10);

function getGitLastMod(filePath) {
  try {
    const out = execSync(`git log -1 --format=%cs -- "${filePath}"`, {
      cwd: ROOT,
      stdio: ['ignore', 'pipe', 'ignore'],
    })
      .toString()
      .trim();
    return out || TODAY;
  } catch {
    return TODAY;
  }
}

function parseFrontmatter(raw) {
  const match = raw.match(/^---\r?\n([\s\S]*?)\r?\n---\r?\n?/);
  if (!match) {
    return { frontmatter: {}, body: raw };
  }
  const fmBlock = match[1];
  const body = raw.slice(match[0].length);
  const frontmatter = {};
  for (const line of fmBlock.split(/\r?\n/)) {
    const idx = line.indexOf(':');
    if (idx <= 0) continue;
    const key = line.slice(0, idx).trim();
    let val = line.slice(idx + 1).trim();
    if ((val.startsWith('"') && val.endsWith('"')) || (val.startsWith("'") && val.endsWith("'"))) {
      val = val.slice(1, -1).replace(/\\"/g, '"');
    }
    frontmatter[key] = val;
  }
  return { frontmatter, body };
}

function extractH1(body) {
  const m = body.match(/^#\s+(.+)$/m);
  return m ? m[1].trim() : '';
}

function schemaToMarkdownTable(schemaJson, isEn) {
  if (!schemaJson || !schemaJson.properties) return '';
  const headers = isEn
    ? '| Field | Type | Required | Default | Description |'
    : '| 字段 | 类型 | 必填 | 默认值 | 描述 |';
  const sep = '| --- | --- | --- | --- | --- |';
  const rows = [];
  const reqSet = new Set(schemaJson.required || []);

  const formatType = (prop) => {
    if (!prop) return 'unknown';
    if (prop.$ref) return prop.$ref.split('/').pop();
    if (Array.isArray(prop.type)) return prop.type.join(' \\| ');
    if (prop.type === 'array' && prop.items) {
      const inner = prop.items.$ref
        ? prop.items.$ref.split('/').pop()
        : Array.isArray(prop.items.type)
          ? prop.items.type.join(' \\| ')
          : prop.items.type || 'object';
      return `array<${inner}>`;
    }
    return prop.type || 'object';
  };

  for (const [key, prop] of Object.entries(schemaJson.properties)) {
    const req = reqSet.has(key) ? (isEn ? 'Yes' : '是') : isEn ? 'No' : '否';
    const def = prop.default !== undefined ? `\`${String(prop.default)}\`` : '-';
    const desc = String(prop.description || '').replace(/\r?\n/g, ' ').replace(/\|/g, '\\|');
    rows.push(`| \`${key}\` | \`${formatType(prop)}\` | ${req} | ${def} | ${desc} |`);
  }

  return [headers, sep, ...rows].join('\n');
}

function mdxToCleanMarkdown(filePath, raw, isEn) {
  const { frontmatter, body } = parseFrontmatter(raw);
  const dir = path.dirname(filePath);

  // Detect imported JSON schema if present
  const schemaImportMatch = body.match(/import\s+(\w+)\s+from\s+['"](.+?-schema\.json)['"]/);
  let schemaMd = '';
  if (schemaImportMatch) {
    const schemaPath = path.resolve(dir, schemaImportMatch[2]);
    if (fs.existsSync(schemaPath)) {
      try {
        const parsed = JSON.parse(fs.readFileSync(schemaPath, 'utf8'));
        schemaMd = schemaToMarkdownTable(parsed, isEn);
      } catch {
        schemaMd = '';
      }
    }
  }

  let cleaned = body
    // Remove ESM import lines
    .replace(/^import\s+.*?;?\s*$/gm, '')
    // Replace JsonSchemaTable component with real Markdown table
    .replace(/<JsonSchemaTable\b[^>]*\/>/g, schemaMd)
    // Unwrap <Tabs> and convert <Tab label="..."> to clean headings
    .replace(/<\/?Tabs\b[^>]*>/g, '')
    .replace(/<Tab\b[^>]*label=["']([^"']+)["'][^>]*>/g, '\n#### $1\n')
    .replace(/<\/Tab>/g, '\n')
    // Convert Rspress directives :::tip Title ... ::: into blockquotes
    .replace(/^:::(tip|info|note|warning|danger)(?:[ \t]+([^\n]*))?\s*$/gm, (_, kind, title) => {
      const label = title ? `${kind.toUpperCase()}: ${title.trim()}` : kind.toUpperCase();
      return `\n> **${label}**\n>`;
    })
    .replace(/^:::\s*$/gm, '\n')
    // Remove self-closing custom components like <HomePage /> or <ClientPlayground />
    .replace(/^<(?:HomePage|ClientPlayground)\b[^>]*\/>\s*$/gm, '')
    // Normalize excessive blank lines
    .replace(/\n{3,}/g, '\n\n')
    .trim();

  const title = frontmatter.title || extractH1(cleaned);
  return { title, description: frontmatter.description || '', markdown: cleaned };
}

function walkOrderedDocs(lang) {
  const langDir = path.join(DOCS_DIR, lang);
  const results = [];

  function walkDir(dir, relPrefix = '') {
    const metaPath = path.join(dir, '_meta.json');
    const seen = new Set();

    if (fs.existsSync(metaPath)) {
      try {
        const meta = JSON.parse(fs.readFileSync(metaPath, 'utf8'));
        if (Array.isArray(meta)) {
          for (const item of meta) {
            if (item.type === 'file' && item.name) {
              const mdxPath = path.join(dir, `${item.name}.mdx`);
              if (fs.existsSync(mdxPath)) {
                seen.add(`${item.name}.mdx`);
                results.push({
                  lang,
                  relPath: path.posix.join(relPrefix, `${item.name}.mdx`),
                  filePath: mdxPath,
                });
              }
            } else if (item.type === 'dir' && item.name) {
              const subDir = path.join(dir, item.name);
              if (fs.existsSync(subDir)) {
                seen.add(item.name);
                walkDir(subDir, path.posix.join(relPrefix, item.name));
              }
            }
          }
        }
      } catch {
        // Fallback to filesystem traversal below
      }
    }

    const entries = fs.readdirSync(dir, { withFileTypes: true }).sort((a, b) => a.name.localeCompare(b.name));
    for (const entry of entries) {
      if (entry.name.startsWith('_') || seen.has(entry.name)) continue;
      const full = path.join(dir, entry.name);
      if (entry.isDirectory()) {
        walkDir(full, path.posix.join(relPrefix, entry.name));
      } else if (entry.name.endsWith('.mdx')) {
        results.push({
          lang,
          relPath: path.posix.join(relPrefix, entry.name),
          filePath: full,
        });
      }
    }
  }

  // Homepage first, then guide, schema, playground
  const homePath = path.join(langDir, 'index.mdx');
  if (fs.existsSync(homePath)) {
    results.push({ lang, relPath: 'index.mdx', filePath: homePath });
  }
  for (const section of ['guide', 'schema', 'playground']) {
    const secDir = path.join(langDir, section);
    if (fs.existsSync(secDir)) {
      walkDir(secDir, section);
    }
  }

  return results;
}

function relToRoute(lang, relPath) {
  const clean = relPath.replace(/\.mdx$/, '');
  const basePath = clean === 'index' ? '/' : `/${clean}`;
  const zhUrl = basePath === '/' ? `${SITE_URL}/` : `${SITE_URL}${basePath}`;
  const enUrl = basePath === '/' ? `${SITE_URL}/en/` : `${SITE_URL}/en${basePath}`;
  const url = lang === 'en' ? enUrl : zhUrl;
  const mdRel = `${lang}/${clean}.md`;
  const mdUrl = `${SITE_URL}/md/${mdRel}`;
  return { basePath, zhUrl, enUrl, url, mdRel, mdUrl };
}

function xmlEscape(str) {
  return str
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&apos;');
}

function main() {
  if (!fs.existsSync(BUILD_DIR)) {
    throw new Error(`Build directory not found: ${BUILD_DIR}. Run rspress build first.`);
  }

  const zhDocs = walkOrderedDocs('zh');
  const enDocs = walkOrderedDocs('en');
  const allDocs = [...zhDocs, ...enDocs];

  const enriched = allDocs.map((doc) => {
    const raw = fs.readFileSync(doc.filePath, 'utf8');
    const isEn = doc.lang === 'en';
    const { title, description, markdown } = mdxToCleanMarkdown(doc.filePath, raw, isEn);
    const route = relToRoute(doc.lang, doc.relPath);
    const lastmod = getGitLastMod(doc.filePath);
    const category =
      doc.relPath === 'index.mdx'
        ? 'home'
        : doc.relPath.startsWith('guide/')
          ? 'guide'
          : doc.relPath.startsWith('schema/')
            ? 'schema'
            : 'playground';
    return { ...doc, title, description, markdown, ...route, lastmod, category };
  });

  // 1. Write clean Markdown mirrors under doc_build/md/
  for (const item of enriched) {
    if (item.category === 'home' || item.category === 'playground') continue;
    const outPath = path.join(BUILD_DIR, 'md', item.mdRel);
    fs.mkdirSync(path.dirname(outPath), { recursive: true });
    const header = [
      `# ${item.title || item.basePath}`,
      '',
      `> Source: ${item.url}`,
      item.description ? `> Summary: ${item.description}` : '',
      '',
    ]
      .filter((l, i, arr) => !(l === '' && arr[i - 1] === ''))
      .join('\n');
    const bodyWithoutDupH1 = item.markdown.replace(/^#\s+.+\r?\n+/, '');
    fs.writeFileSync(outPath, `${header}\n${bodyWithoutDupH1}\n`, 'utf8');
  }

  // 2. Write doc_build/sitemap.xml with bilingual xhtml:link hreflang alternates
  const sitemapEntries = enriched.map((item) => {
    const priority =
      item.category === 'home'
        ? '1.0'
        : item.category === 'guide'
          ? '0.8'
          : item.category === 'schema'
            ? '0.7'
            : '0.6';
    return [
      '  <url>',
      `    <loc>${xmlEscape(item.url)}</loc>`,
      `    <lastmod>${item.lastmod}</lastmod>`,
      `    <priority>${priority}</priority>`,
      `    <xhtml:link rel="alternate" hreflang="zh-Hans" href="${xmlEscape(item.zhUrl)}" />`,
      `    <xhtml:link rel="alternate" hreflang="en" href="${xmlEscape(item.enUrl)}" />`,
      `    <xhtml:link rel="alternate" hreflang="x-default" href="${xmlEscape(item.enUrl)}" />`,
      '  </url>',
    ].join('\n');
  });

  const sitemapXml = [
    '<?xml version="1.0" encoding="UTF-8"?>',
    '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9" xmlns:xhtml="http://www.w3.org/1999/xhtml">',
    ...sitemapEntries,
    '</urlset>',
    '',
  ].join('\n');
  fs.writeFileSync(path.join(BUILD_DIR, 'sitemap.xml'), sitemapXml, 'utf8');

  // 3. Write doc_build/llms.txt (llmstxt.org standard)
  const formatLinkList = (items) =>
    items
      .map((item) => {
        const desc = item.description ? `: ${item.description}` : '';
        return `- [${item.title || item.basePath}](${item.mdUrl})${desc} ([HTML](${item.url}))`;
      })
      .join('\n');

  const enGuides = enriched.filter((d) => d.lang === 'en' && d.category === 'guide');
  const zhGuides = enriched.filter((d) => d.lang === 'zh' && d.category === 'guide');
  const enSchemas = enriched.filter((d) => d.lang === 'en' && d.category === 'schema');
  const zhSchemas = enriched.filter((d) => d.lang === 'zh' && d.category === 'schema');

  const llmsTxt = `# LabelU

> Open-source multimodal data annotation platform developed by OpenDataLab (Apache-2.0) for image, video, and audio datasets, featuring AI auto-annotation (SAM 3, Florence-2, GroundingDINO + SAM ViT-B), AWS S3 / MinIO data sources, real-time collaborative sample locking, SQLite/MySQL storage, and asynchronous export in 9 dataset formats.

## Key Facts
- **License**: Apache-2.0 (free and open source)
- **Quick Start**: \`pip install labelu && labelu\` (requires Python >= 3.11)
- **Modalities**: Image (2D box, polygon, polyline, keypoint, 3D cuboid, relation, tag, text), Video (segmentation, timestamps, classification, description), Audio (waveform segmentation, timestamps, classification, transcription)
- **AI Auto-Annotation**: Built-in reference servers for SAM 3, Florence-2, and GroundingDINO + SAM ViT-B, plus extensible custom HTTP POST model protocol
- **Storage & Collaboration**: Local files or AWS S3 / MinIO data sources, JSON / JSONL pre-annotation import, WebSocket real-time sample locking, SQLite built-in with automatic migration to MySQL
- **Export Formats (9)**: JSON, COCO, YOLO, Mask PNG, Pascal VOC, LabelMe, TFRecord, XML, CSV (asynchronous background export)
- **Official Links**:
  - Documentation (ZH): ${SITE_URL}/
  - Documentation (EN): ${SITE_URL}/en/
  - Full LLM Knowledge Bundle: ${SITE_URL}/llms-full.txt
  - Sitemap: ${SITE_URL}/sitemap.xml
  - Live Demo: https://labelu.shlab.tech/
  - GitHub Repository: https://github.com/opendatalab/labelU
  - Frontend Annotator SDK (LabelU-Kit): https://github.com/opendatalab/labelU-kit
  - OpenDataLab Open-Source Tools: https://opendatalab.com/OpenSourceTools?tool=annotation&navbarIsFixed=1

## Guides (English)
${formatLinkList(enGuides)}

## Guides (Chinese / 中文指南)
${formatLinkList(zhGuides)}

## Annotation Schemas (English)
${formatLinkList(enSchemas)}

## Annotation Schemas (Chinese / 中文标注格式)
${formatLinkList(zhSchemas)}

## Optional: Interactive Playgrounds
- [Image Playground (EN)](${SITE_URL}/en/playground/image) / [图像示例 (ZH)](${SITE_URL}/playground/image)
- [Video Playground (EN)](${SITE_URL}/en/playground/video) / [视频示例 (ZH)](${SITE_URL}/playground/video)
- [Audio Playground (EN)](${SITE_URL}/en/playground/audio) / [音频示例 (ZH)](${SITE_URL}/playground/audio)
`;

  fs.writeFileSync(path.join(BUILD_DIR, 'llms.txt'), llmsTxt, 'utf8');

  // 4. Write doc_build/llms-full.txt (complete English + Chinese docs & expanded schemas)
  const fullSections = [
    '# LabelU Complete Documentation (llms-full.txt)',
    '',
    `> Generated on ${TODAY}. Canonical documentation: ${SITE_URL}/ (ZH) and ${SITE_URL}/en/ (EN).`,
    '',
  ];

  for (const item of [...enGuides, ...enSchemas, ...zhGuides, ...zhSchemas]) {
    const bodyWithoutDupH1 = item.markdown.replace(/^#\s+.+\r?\n+/, '');
    fullSections.push(
      '---',
      `## [${item.lang.toUpperCase()}] ${item.title || item.basePath}`,
      `URL: ${item.url}`,
      item.description ? `Summary: ${item.description}` : '',
      '',
      bodyWithoutDupH1,
      '',
    );
  }

  fs.writeFileSync(
    path.join(BUILD_DIR, 'llms-full.txt'),
    fullSections.filter((line) => line !== undefined).join('\n'),
    'utf8',
  );

  console.log(
    `[SEO/GEO] Generated sitemap.xml (${enriched.length} URLs), llms.txt, llms-full.txt, and ${
      enGuides.length + zhGuides.length + enSchemas.length + zhSchemas.length
    } clean Markdown mirrors.`,
  );
}

main();
