import { i18n } from '@labelu/i18n';

import enUS from './en-US.json';
import zhCN from './zh-CN.json';

// Register app-level translations on top of @labelu/i18n's shared bundle
// with deep=true and overwrite=true so existing SDK & base keys remain intact
// while LabelU frontend PRs can add/override keys locally.
i18n.addResourceBundle('en-US', 'translation', enUS, true, true);
i18n.addResourceBundle('zh-CN', 'translation', zhCN, true, true);
