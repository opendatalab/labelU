import React, { useMemo, useState, type FC } from 'react';
import { BiChevronRight } from '@react-icons/all-files/bi/BiChevronRight';
import { BiChevronDown } from '@react-icons/all-files/bi/BiChevronDown';
import clsx from 'clsx';
import { useI18n, useLang, withBase } from 'rspress/runtime';

interface BadgeProps extends React.HTMLProps<HTMLSpanElement> {
  children: React.ReactNode;
}

function Badge({ children, className, ...props }: BadgeProps) {
  return (
    <span
      className={clsx(
        'inline-flex items-center rounded px-1.5 py-0.5 font-mono text-xs font-medium border',
        className,
      )}
      {...props}
    >
      {children}
    </span>
  );
}

interface SchemaProperty {
  required?: string[];
  $ref?: string;
  type?: string | string[];
  description?: string;
  default?: string | number | boolean;
  items?: SchemaProperty;
  properties?: SchemaProp;
  anyOf?: SchemaProperty[];
  additionalProperties?:
    | boolean
    | {
        anyOf?: SchemaProperty[];
      };
}

interface SchemaProp {
  [key: string]: SchemaProperty;
}

const badgeColors: Record<string, string> = {
  string:
    'bg-[#e6f2ff] text-[#0d53de] border-[#91caff]/80 dark:bg-[#0d53de]/20 dark:text-[#69b1ff] dark:border-[#4096ff]/30',
  number:
    'bg-emerald-50 text-emerald-700 border-emerald-200/80 dark:bg-emerald-500/15 dark:text-emerald-300 dark:border-emerald-400/25',
  integer:
    'bg-emerald-50 text-emerald-700 border-emerald-200/80 dark:bg-emerald-500/15 dark:text-emerald-300 dark:border-emerald-400/25',
  boolean:
    'bg-rose-50 text-rose-700 border-rose-200/80 dark:bg-rose-500/15 dark:text-rose-300 dark:border-rose-400/25',
  array:
    'bg-amber-50 text-amber-700 border-amber-200/80 dark:bg-amber-500/15 dark:text-amber-300 dark:border-amber-400/25',
  object:
    'bg-purple-50 text-purple-700 border-purple-200/80 dark:bg-purple-500/15 dark:text-purple-300 dark:border-purple-400/25',
  null:
    'bg-slate-100 text-slate-600 border-slate-200 dark:bg-slate-700/50 dark:text-slate-300 dark:border-slate-600/60',
};

interface Schema {
  type?: string;
  properties: SchemaProp;
  required?: string[];
  definitions?: SchemaProp;
}

interface JsonSchemaTableProps {
  schema: Schema;
}

const INTERFACE_REF_SLUGS: Record<string, string> = {
  TextAttribute: 'text-attribute',
  TagAttribute: 'tag-attribute',
  EnumAttribute: 'tag-attribute',
};

function getRefShortName(ref: string) {
  return ref.split('/').pop() ?? ref;
}

function getReferenceName(ref: string) {
  const shortName = getRefShortName(ref);
  if (INTERFACE_REF_SLUGS[shortName]) {
    return INTERFACE_REF_SLUGS[shortName];
  }
  return shortName.replace(/([a-z])([A-Z])/g, '$1-$2').toLowerCase();
}

function makeReferenceUrl(ref: string, lang: string) {
  const langPrefix = lang === 'en' ? '/en' : '';
  return withBase(`${langPrefix}/schema/interface/${getReferenceName(ref)}`);
}

const resolveRef = (ref: string, definitions: SchemaProp | undefined): SchemaProperty | null => {
  if (!definitions || !ref.startsWith('#/definitions/')) {
    return null;
  }

  const path = ref.slice('#/definitions/'.length).split('/');
  let current: unknown = definitions;
  for (const segment of path) {
    if (current && typeof current === 'object' && segment in (current as Record<string, unknown>)) {
      current = (current as Record<string, unknown>)[segment];
    } else {
      return null;
    }
  }
  return current as SchemaProperty;
};

function hasAdditionalPropertiesAnyOf(
  additionalProperties: SchemaProperty['additionalProperties'],
): additionalProperties is { anyOf: SchemaProperty[] } {
  return (
    typeof additionalProperties === 'object' &&
    additionalProperties !== null &&
    Array.isArray(additionalProperties.anyOf)
  );
}

function isExpandableProperty(value: SchemaProperty, definitions: SchemaProp | undefined): boolean {
  if (value.type === 'object' && Boolean(value.properties)) return true;
  if (value.type === 'array' && Boolean(value.items?.properties)) return true;
  if (hasAdditionalPropertiesAnyOf(value.additionalProperties)) return true;

  const refTarget = value.$ref || (value.type === 'array' ? value.items?.$ref : undefined);
  if (refTarget) {
    const resolved = resolveRef(refTarget, definitions);
    if (resolved && (resolved.properties || hasAdditionalPropertiesAnyOf(resolved.additionalProperties))) {
      return true;
    }
  }

  return false;
}

function collectExpandableKeys(
  properties: SchemaProp,
  definitions: SchemaProp | undefined,
  parentKey = '',
  visitedRefs = new Set<string>(),
): string[] {
  const keys: string[] = [];

  for (const [key, value] of Object.entries(properties)) {
    const fullKey = `${parentKey}${key}`;
    if (!isExpandableProperty(value, definitions)) {
      continue;
    }
    keys.push(fullKey);

    if (value.type === 'object' && value.properties) {
      keys.push(...collectExpandableKeys(value.properties, definitions, `${fullKey}.`, visitedRefs));
    } else if (value.type === 'array' && value.items?.properties) {
      keys.push(...collectExpandableKeys(value.items.properties, definitions, `${fullKey}.`, visitedRefs));
    }

    const refTarget = value.$ref || (value.type === 'array' ? value.items?.$ref : undefined);
    if (refTarget && !visitedRefs.has(refTarget)) {
      const resolved = resolveRef(refTarget, definitions);
      if (resolved?.properties) {
        const nextVisited = new Set(visitedRefs);
        nextVisited.add(refTarget);
        keys.push(...collectExpandableKeys(resolved.properties, definitions, `${fullKey}.`, nextVisited));
      }
    }
  }

  return keys;
}

const JsonSchemaTable: FC<JsonSchemaTableProps> = ({ schema }) => {
  const t = useI18n();
  const lang = useLang();
  const headers = [t('field'), t('type'), t('required'), t('default'), t('description')];
  const [expandedFields, setExpandedFields] = useState<string[]>([]);

  const allExpandableKeys = useMemo(
    () => collectExpandableKeys(schema.properties, schema.definitions),
    [schema],
  );

  const isAllExpanded =
    allExpandableKeys.length > 0 && allExpandableKeys.every((key) => expandedFields.includes(key));

  const handleToggleAll = () => {
    setExpandedFields(isAllExpanded ? [] : allExpandableKeys);
  };

  const handleClick = (key: string) => {
    setExpandedFields((prev) =>
      prev.includes(key) ? prev.filter((item) => item !== key) : [...prev, key],
    );
  };

  const renderRefBadge = (ref: string, badgeKey: string | number) => {
    const shortName = getRefShortName(ref);
    if (INTERFACE_REF_SLUGS[shortName]) {
      return (
        <a
          key={badgeKey}
          className="inline-flex items-center rounded border border-[#91caff]/80 bg-[#e6f2ff] px-1.5 py-0.5 font-mono text-xs font-medium text-[#0d53de] underline decoration-[#0d53de]/40 underline-offset-2 hover:bg-[#d6e9ff] dark:border-[#4096ff]/30 dark:bg-[#0d53de]/20 dark:text-[#69b1ff] dark:hover:bg-[#0d53de]/30"
          href={makeReferenceUrl(ref, lang)}
        >
          {shortName}
        </a>
      );
    }

    return (
      <Badge key={badgeKey} className={badgeColors.object}>
        {shortName}
      </Badge>
    );
  };

  const renderTypeCell = (value: SchemaProperty) => {
    if (value.$ref) {
      return renderRefBadge(value.$ref, value.$ref);
    }

    if (Array.isArray(value.type)) {
      return value.type.map((typeItem, index) => {
        if (typeItem.startsWith('#/')) {
          return renderRefBadge(typeItem, `${typeItem}-${index}`);
        }
        return (
          <Badge key={`${typeItem}-${index}`} className={badgeColors[typeItem] ?? badgeColors.null}>
            {typeItem}
          </Badge>
        );
      });
    }

    if (value.type) {
      return <Badge className={badgeColors[value.type] ?? badgeColors.null}>{value.type}</Badge>;
    }

    return <Badge className={badgeColors.null}>unknown</Badge>;
  };

  const generateRows = (
    properties: SchemaProp,
    requiredFields: string[] = [],
    parentKey = '',
    isChild = false,
    depth = 0,
  ) => {
    return Object.entries(properties).map(([key, value]) => {
      const fullKey = `${parentKey}${key}`;
      const expandable = isExpandableProperty(value, schema.definitions);
      const isRequired = requiredFields.includes(key);

      const rows: React.ReactNode[] = [
        <tr
          key={fullKey}
          className={clsx({
            'bg-slate-50/80 dark:bg-white/[0.03]': isChild,
          })}
        >
          <td
            style={{
              paddingLeft: `${1 * (depth + 1)}rem`,
            }}
          >
            <div className="flex items-center gap-2">
              <span className="font-mono text-[13px] font-medium text-slate-900 dark:text-slate-100">
                {key}
              </span>
              {expandable && (
                <button
                  type="button"
                  aria-label={expandedFields.includes(fullKey) ? t('collapseAll') : t('expandAll')}
                  className="inline-flex h-5 w-5 items-center justify-center rounded border border-[#91caff]/80 bg-[#e6f2ff] text-[#0d53de] transition-colors hover:bg-[#d6e9ff] dark:border-[#4096ff]/30 dark:bg-[#0d53de]/20 dark:text-[#69b1ff] dark:hover:bg-[#0d53de]/30"
                  onClick={() => handleClick(fullKey)}
                >
                  {expandedFields.includes(fullKey) ? (
                    <BiChevronDown className="text-sm" />
                  ) : (
                    <BiChevronRight className="text-sm" />
                  )}
                </button>
              )}
            </div>
          </td>
          <td>
            <div className="flex flex-wrap gap-1.5">{renderTypeCell(value)}</div>
          </td>
          <td>
            {isRequired ? (
              <span className="inline-flex items-center rounded border border-[#91caff]/80 bg-[#e6f2ff] px-1.5 py-0.5 text-xs font-medium text-[#0d53de] dark:border-[#4096ff]/30 dark:bg-[#0d53de]/20 dark:text-[#69b1ff]">
                {t('yes')}
              </span>
            ) : (
              <span className="text-xs text-slate-500 dark:text-slate-400">{t('no')}</span>
            )}
          </td>
          <td>
            <span className="font-mono text-xs text-slate-600 dark:text-slate-300">
              {value.default !== undefined ? String(value.default) : '-'}
            </span>
          </td>
          <td className="text-slate-700 dark:text-slate-300">{value.description}</td>
        </tr>,
      ];

      if (value.type === 'array' && value.items?.anyOf) {
        const itemTypes = Array.from(
          new Set(
            value.items.anyOf
              .map((item) => (typeof item.type === 'string' ? item.type : item.$ref))
              .filter((t): t is string => Boolean(t)),
          ),
        );
        if (itemTypes.length > 0) {
          rows.push(
            ...generateRows(
              { '': { type: itemTypes } },
              [],
              `${fullKey}.`,
              true,
              depth + 1,
            ),
          );
        }
      }

      if (
        ((value.type === 'array' && value.items?.$ref) || Boolean(value.$ref)) &&
        expandedFields.includes(fullKey)
      ) {
        const refTarget = value.$ref || value.items?.$ref;
        const resolved = refTarget ? resolveRef(refTarget, schema.definitions) : null;

        if (resolved?.properties) {
          rows.push(
            ...generateRows(resolved.properties, resolved.required ?? [], `${fullKey}.`, true, depth + 1),
          );
        } else if (resolved && hasAdditionalPropertiesAnyOf(resolved.additionalProperties)) {
          const anyOfTypes = resolved.additionalProperties.anyOf
            .map((item) => (typeof item.type === 'string' ? item.type : item.$ref))
            .filter((t): t is string => Boolean(t));
          if (anyOfTypes.length > 0) {
            rows.push(
              ...generateRows({ '[string]': { type: anyOfTypes } }, [], `${fullKey}.`, true, depth + 1),
            );
          }
        }
      }

      if (
        ((value.type === 'array' && value.items?.properties) || (value.type === 'object' && value.properties)) &&
        expandedFields.includes(fullKey)
      ) {
        const nestedProperties = value.type === 'array' ? value.items!.properties : value.properties;
        const nestedRequired = (value.type === 'array' ? value.items?.required : value.required) ?? [];

        if (nestedProperties) {
          rows.push(...generateRows(nestedProperties, nestedRequired, `${fullKey}.`, true, depth + 1));
        }
      }

      if (hasAdditionalPropertiesAnyOf(value.additionalProperties) && expandedFields.includes(fullKey)) {
        const anyOfTypes = value.additionalProperties.anyOf
          .map((item) => (typeof item.type === 'string' ? item.type : item.$ref))
          .filter((t): t is string => Boolean(t));
        if (anyOfTypes.length > 0) {
          rows.push(
            ...generateRows({ '[string]': { type: anyOfTypes } }, [], `${fullKey}.`, true, depth + 1),
          );
        }
      }

      return rows;
    });
  };

  return (
    <div className="my-4">
      {allExpandableKeys.length > 0 && (
        <div className="mb-2 flex justify-end">
          <button
            type="button"
            onClick={handleToggleAll}
            className="inline-flex items-center gap-1 rounded-md border border-slate-200 bg-slate-50 px-2.5 py-1 text-xs font-medium text-slate-700 transition-colors hover:border-[#0d53de]/50 hover:bg-[#e6f2ff] hover:text-[#0d53de] dark:border-slate-700 dark:bg-[#181d28] dark:text-slate-200 dark:hover:border-[#4096ff]/50 dark:hover:text-[#69b1ff]"
          >
            {isAllExpanded ? <BiChevronDown className="text-sm" /> : <BiChevronRight className="text-sm" />}
            {isAllExpanded ? t('collapseAll') : t('expandAll')}
          </button>
        </div>
      )}
      <div className="overflow-x-auto rounded-lg border border-slate-200/90 dark:border-slate-800">
        <table className="table m-0 w-full">
          <thead>
            <tr>
              {headers.map((header, index) => (
                <th key={index}>{header}</th>
              ))}
            </tr>
          </thead>
          <tbody>{generateRows(schema.properties, schema.required ?? [])}</tbody>
        </table>
      </div>
    </div>
  );
};

export default JsonSchemaTable;
