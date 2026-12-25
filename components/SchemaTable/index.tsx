import React, { useMemo, useState, type FC } from 'react';
import { BiChevronRight } from '@react-icons/all-files/bi/BiChevronRight';
import { BiChevronDown } from '@react-icons/all-files/bi/BiChevronDown';
import clsx from 'clsx';
import { useI18n, useLang, withBase } from 'rspress/runtime';

// 继承span的所有props
interface BadgeProps extends React.HTMLProps<HTMLSpanElement> {
  children: React.ReactNode;
}
function Badge({ children, className, ...props }: BadgeProps) {
  return (
    <span className={clsx('px-1 py-0.5 rounded text-sm', className)} {...props}>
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
  string: 'bg-blue-100 text-blue-500',
  number: 'bg-green-100 text-green-500',
  integer: 'bg-green-100 text-green-500',
  boolean: 'bg-red-100 text-red-500',
  array: 'bg-yellow-100 text-yellow-500',
  object: 'bg-purple-100 text-purple-500',
  null: 'bg-gray-100 text-gray-500',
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

// #/definitions/TextAttribute -> text-attribute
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
    if (!current || typeof current !== 'object' || !(segment in current)) {
      return null;
    }
    current = (current as Record<string, unknown>)[segment];
  }

  return current && typeof current === 'object' ? (current as SchemaProperty) : null;
};

const hasAdditionalPropertiesAnyOf = (
  additionalProperties: SchemaProperty['additionalProperties'],
): additionalProperties is { anyOf: SchemaProperty[] } => {
  return Boolean(
    additionalProperties &&
      typeof additionalProperties === 'object' &&
      Array.isArray(additionalProperties.anyOf) &&
      additionalProperties.anyOf.length > 0,
  );
};

const isExpandableProperty = (value: SchemaProperty, definitions?: SchemaProp): boolean => {
  if (value.type === 'array' && value.items?.properties) {
    return true;
  }
  if (value.type === 'array' && value.items?.$ref) {
    const resolved = resolveRef(value.items.$ref, definitions);
    return Boolean(resolved && (resolved.properties || hasAdditionalPropertiesAnyOf(resolved.additionalProperties)));
  }
  if (value.$ref) {
    const resolved = resolveRef(value.$ref, definitions);
    return Boolean(resolved && (resolved.properties || hasAdditionalPropertiesAnyOf(resolved.additionalProperties)));
  }
  if (value.type === 'object' && (value.properties || hasAdditionalPropertiesAnyOf(value.additionalProperties))) {
    return true;
  }
  return false;
};

const collectExpandableKeys = (
  properties: SchemaProp | undefined,
  definitions: SchemaProp | undefined,
  parentKey = '',
  visitedRefs: Set<string> = new Set(),
): string[] => {
  if (!properties) {
    return [];
  }

  const keys: string[] = [];

  for (const [key, value] of Object.entries(properties)) {
    const fullKey = parentKey + key;
    if (!isExpandableProperty(value, definitions)) {
      continue;
    }

    keys.push(fullKey);

    const ref = value.$ref || (value.type === 'array' ? value.items?.$ref : undefined);
    if (ref && !visitedRefs.has(ref)) {
      const resolved = resolveRef(ref, definitions);
      if (resolved?.properties) {
        const nextVisited = new Set(visitedRefs);
        nextVisited.add(ref);
        keys.push(...collectExpandableKeys(resolved.properties, definitions, `${fullKey}.`, nextVisited));
      }
    } else if (value.type === 'array' && value.items?.properties) {
      keys.push(...collectExpandableKeys(value.items.properties, definitions, `${fullKey}.`, visitedRefs));
    } else if (value.type === 'object' && value.properties) {
      keys.push(...collectExpandableKeys(value.properties, definitions, `${fullKey}.`, visitedRefs));
    }
  }

  return keys;
};

const JsonSchemaTable: FC<JsonSchemaTableProps> = ({ schema }) => {
  const t = useI18n();
  const lang = useLang();
  const headers = [t('field'), t('type'), t('required'), t('default'), t('description')];

  // Manage expand/collapse state of each nested field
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

  const handleClick = (field: string) => {
    setExpandedFields((prevState) =>
      prevState.includes(field) ? prevState.filter((f) => f !== field) : [...prevState, field],
    );
  };

  const renderTypeCell = (value: SchemaProperty) => {
    if (Array.isArray(value.type)) {
      return value.type.map((typeItem, idx) =>
        badgeColors[typeItem] ? (
          <Badge key={`${typeItem}-${idx}`} className={clsx(badgeColors[typeItem])}>
            {typeItem}
          </Badge>
        ) : typeItem.startsWith('#/') ? (
          <a
            key={`${typeItem}-${idx}`}
            href={makeReferenceUrl(typeItem, lang)}
            className="text-blue-600 hover:underline"
          >
            {getRefShortName(typeItem)}
          </a>
        ) : (
          <Badge key={`${typeItem}-${idx}`} className="bg-gray-100 text-gray-500">
            {typeItem}
          </Badge>
        ),
      );
    }

    if (value.type) {
      return <Badge className={clsx(badgeColors[value.type])}>{value.type}</Badge>;
    }

    if (value.$ref) {
      return (
        <a href={makeReferenceUrl(value.$ref, lang)} className="text-blue-600 hover:underline">
          {getRefShortName(value.$ref)}
        </a>
      );
    }

    return '-';
  };

  // Recursively generate rows
  const generateRows = (
    properties: SchemaProp,
    requiredFields: string[] = [],
    parentKey = '',
    isChild?: boolean,
    depth = 0,
  ): React.ReactNode[] => {
    return Object.entries(properties).flatMap(([key, value]) => {
      const fullKey = parentKey + key;
      const expandable = isExpandableProperty(value, schema.definitions);

      const rows: React.ReactNode[] = [
        <tr
          key={fullKey}
          className={clsx({
            'bg-slate-50': isChild,
          })}
        >
          <td
            style={{
              paddingLeft: `${1 * (depth + 1)}rem`,
            }}
          >
            <div className="flex items-center gap-2">
              {key}
              {expandable && (
                <button
                  type="button"
                  className="bg-blue-100 text-blue-500 rounded cursor-pointer text-lg"
                  onClick={() => handleClick(fullKey)}
                >
                  {expandedFields.includes(fullKey) ? <BiChevronDown /> : <BiChevronRight />}
                </button>
              )}
            </div>
          </td>
          <td>
            <div className="flex flex-wrap gap-2">{renderTypeCell(value)}</div>
          </td>
          <td>{requiredFields.includes(key) ? t('yes') : t('no')}</td>
          <td>{value.default !== undefined ? String(value.default) : '-'}</td>
          <td>{value.description}</td>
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
    <div>
      {allExpandableKeys.length > 0 && (
        <div className="mb-2 flex justify-end">
          <button
            type="button"
            onClick={handleToggleAll}
            className="inline-flex items-center gap-1 rounded border border-slate-200 bg-slate-50 px-2.5 py-1 text-xs font-medium text-slate-700 hover:bg-slate-100 dark:border-slate-700 dark:bg-slate-800 dark:text-slate-200 dark:hover:bg-slate-700"
          >
            {isAllExpanded ? <BiChevronDown className="text-sm" /> : <BiChevronRight className="text-sm" />}
            {isAllExpanded ? t('collapseAll') : t('expandAll')}
          </button>
        </div>
      )}
      <table className="table w-full">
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
  );
};

export default JsonSchemaTable;
