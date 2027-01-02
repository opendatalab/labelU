import { CloseCircleFilled, ImportOutlined, PlusOutlined } from '@ant-design/icons';
import { Button, Form, Input, Tooltip, Badge, Modal, Typography } from 'antd';
import type { TextAreaRef } from 'antd/es/input/TextArea';
import { set, isEqual, size } from 'lodash/fp';
import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import styled from 'styled-components';
import { useTranslation } from '@labelu/i18n';
import type { NamePath } from 'antd/es/form/interface';

import ColorPalette from '@/classes/ColorPalette';
import type { FancyInputProps } from '@/components/FancyInput/types';

import type { CategoryAttributeItem } from '../CategoryAttribute.fancy';
import AttributeConfiguration from './AttributeConfiguration';
import { duplicatedValueValidator, listOmitWithId, listWrapWithId, wrapWithId } from '../utils';

const colorPalette = new ColorPalette();

export interface AttributeItem {
  color: string;
  key: string;
  value: string;
  attributes?: CategoryAttributeItem[];
}

interface AttributeItemInState extends AttributeItem {
  id: string;
}

export interface FancyAttributeListProps extends FancyInputProps {
  value: AttributeItem[];
  defaultValue: AttributeItem[];
  deletable?: boolean;
  onChange: (value: AttributeItem[]) => void;
}

// ====================== style ======================

const StyledAttributeItem = styled.div`
  display: flex;
  align-items: baseline;
  margin-bottom: 0.5rem;
`;

const StyledAttributesWrapper = styled.div`
  .ant-form-item {
    margin-bottom: 0;
    margin-right: 0.5rem;
  }

  .input {
    flex-grow: 1;
  }

  .sn {
    flex-basis: 1rem;
  }

  .color {
    width: 1.25rem;
    height: 1.4rem;
    border: 0;
    appearance: none;
    background-color: transparent;
    cursor: pointer;

    &::-webkit-color-swatch {
      border-radius: var(--border-radius);
      border: none;
    }
  }

  .add,
  .import-labels {
    padding-left: 0;
  }

  .add-wrapper {
    display: flex;
    align-items: center;
    margin-right: 0.5rem;

    .ant-badge-count {
      color: var(--text-color);
      margin-left: 0.5rem;
    }
  }

  .remove-wrapper {
    height: 100%;
  }

  .remove {
    font-size: 1rem;
    color: var(--color-text-tertiary);

    &:hover {
      color: var(--color-error);
    }
  }
`;

const StyledActions = styled.div`
  display: flex;
  align-items: center;
  gap: 1rem;
  margin-top: 0.25rem;
`;

// ======================= end =======================

function parseLabels(text: string, taken: Set<string>) {
  const labels: Pick<AttributeItem, 'key' | 'value'>[] = [];
  for (const [index, line] of text.split(/\r\n?|\n/).entries()) {
    if (!line.trim()) {
      continue;
    }
    const columns = line.split('\t').map((column) => column.trim());
    if (columns.length > 2) {
      return { labels: [], error: 'bulkLabelInvalidLine', line: index + 1 };
    }
    const key = columns[0];
    const value = columns.length === 2 && columns[1] ? columns[1] : key;
    if (!key) {
      return { labels: [], error: 'bulkLabelInvalidLine', line: index + 1 };
    }
    if (taken.has(value)) {
      return { labels: [], error: 'bulkLabelDuplicate', line: index + 1, value };
    }
    taken.add(value);
    labels.push({ key, value });
  }
  return { labels };
}

export function FancyAttributeList({
  value,
  onChange,
  defaultValue = [],
  deletable = true,
  disabled,
  fullField,
}: FancyAttributeListProps) {
  const defaultValueWithId = useMemo(() => {
    return listWrapWithId(defaultValue);
  }, [defaultValue]);
  const [stateValue, setValue] = useState<AttributeItemInState[]>(defaultValueWithId);
  const attributeMapping = useRef<Record<string, AttributeItemInState>>({});
  const { t } = useTranslation();

  const handleOnChange = useCallback(
    (fieldPath: string) => (changedValue: string | React.ChangeEvent<HTMLInputElement>) => {
      const targetValue = typeof changedValue === 'string' ? changedValue : changedValue.target.value;
      const newValue = set(fieldPath)(targetValue)(stateValue);

      setValue(newValue);
    },
    [stateValue],
  );

  const handleAddAttribute = useCallback(() => {
    const newAttribute = wrapWithId({
      color: colorPalette.pick(),
      key: '',
      value: '',
    });
    const newValue = [...stateValue, newAttribute];

    setValue(newValue);
    onChange?.(listOmitWithId(newValue) as AttributeItem[]);
  }, [onChange, stateValue]);

  const handleRemoveAttribute = useCallback(
    (attribute: AttributeItemInState) => () => {
      const newValue = stateValue.filter((item) => item.id !== attribute.id);

      setValue(newValue);
      onChange?.(listOmitWithId(newValue) as AttributeItem[]);
    },
    [onChange, stateValue],
  );

  const [isAttributeConfigurationOpen, setAttributeConfigurationOpen] = useState(false);
  const [activeAttributeIndex, setActiveAttributeIndex] = useState<number>(0);
  const handleOpenAttributeConfiguration = useCallback((index: number) => {
    setAttributeConfigurationOpen(true);
    setActiveAttributeIndex(index);
  }, []);

  const handleChangeAttributes = useCallback(
    (values: CategoryAttributeItem[]) => {
      const newValue = set(`[${activeAttributeIndex}].attributes`)(values)(stateValue);
      setValue(newValue);
      onChange?.(listOmitWithId(newValue) as AttributeItem[]);
    },
    [activeAttributeIndex, onChange, stateValue],
  );

  const handleCloseAttributeConfiguration = useCallback(() => {
    setAttributeConfigurationOpen(false);
  }, []);

  useEffect(() => {
    if (!Array.isArray(value) || isEqual(value)(listOmitWithId(stateValue))) {
      return;
    }

    setValue(
      value.map((item) => {
        if (!attributeMapping.current[item.value]) {
          return wrapWithId(item);
        }

        return {
          ...item,
          id: attributeMapping.current[item.value].id,
        };
      }),
    );
  }, [stateValue, value]);

  useEffect(() => {
    const newMapping = stateValue.reduce((acc, item) => {
      acc[item.value] = item;
      return acc;
    }, {} as Record<string, AttributeItemInState>);

    attributeMapping.current = newMapping;
  }, [stateValue]);

  const preFields = useMemo(() => {
    if (Array.isArray(fullField)) {
      return fullField;
    }

    return [fullField];
  }, [fullField]);

  const form = Form.useFormInstance();
  const [bulkText, setBulkText] = useState<string | null>(null);
  const bulkInputRef = useRef<TextAreaRef>(null);
  const isBulkModalOpen = bulkText !== null;

  useEffect(() => {
    if (!isBulkModalOpen) {
      return;
    }
    const timer = window.setTimeout(() => {
      bulkInputRef.current?.focus();
    }, 50);
    return () => window.clearTimeout(timer);
  }, [isBulkModalOpen]);

  const preview = useMemo(() => {
    if (bulkText === null) {
      return null;
    }
    const taken = new Set(stateValue.map((item) => item.value).filter(Boolean));
    const isCommonAttributes = preFields.length === 1 && preFields[0] === 'attributes';
    if (isCommonAttributes) {
      const tools = form?.getFieldValue('tools');
      if (Array.isArray(tools)) {
        tools.forEach((tool: { config?: { attributes?: AttributeItem[] } }) => {
          const toolAttrs = tool?.config?.attributes;
          if (Array.isArray(toolAttrs)) {
            toolAttrs.forEach((item) => {
              if (item?.value) {
                taken.add(item.value);
              }
            });
          }
        });
      }
    } else {
      const common = form?.getFieldValue('attributes');
      if (Array.isArray(common)) {
        common.forEach((item: AttributeItem) => {
          if (item?.value) {
            taken.add(item.value);
          }
        });
      }
    }
    return parseLabels(bulkText, taken);
  }, [bulkText, form, preFields, stateValue]);

  const handleImport = () => {
    if (!preview?.labels.length || preview.error) {
      return;
    }
    const added = preview.labels.map((item) => wrapWithId({ ...item, color: colorPalette.pick() }));
    const next = [...stateValue, ...added];
    setValue(next);
    onChange?.(listOmitWithId(next) as AttributeItem[]);
    setBulkText(null);
  };

  const attributes = useMemo(
    () =>
      stateValue.map((item, index) => {
        const otherValueFields: NamePath[] = [];

        stateValue.forEach((_, inputIndex) => {
          if (inputIndex !== index) {
            otherValueFields.push([...preFields, inputIndex, 'value']);
          }
        });

        return (
          <StyledAttributeItem key={item.id}>
            <div className="sn">{index + 1}</div>
            <Form.Item name={[...preFields, index, 'color']} rules={[{ required: true }]}>
              <input type="color" className="color" value={item.color} onChange={handleOnChange(`[${index}].color`)} />
            </Form.Item>
            <Form.Item
              name={[...preFields, index, 'key']}
              className="input"
              rules={[{ required: true, message: t('required') }]}
            >
              <Input placeholder={t('key')} value={item.key} onChange={handleOnChange(`[${index}].key`)} />
            </Form.Item>
            <Form.Item
              name={[...preFields, index, 'value']}
              className="input"
              dependencies={otherValueFields}
              // @ts-ignore
              rules={[{ required: true, message: t('required') }, duplicatedValueValidator(preFields, index)]}
            >
              <Input placeholder={t('value')} value={item.value} onChange={handleOnChange(`[${index}].value`)} />
            </Form.Item>
            <div className="add-wrapper">
              <Button type="link" onClick={() => handleOpenAttributeConfiguration(index)}>
                {t('addAttribute')}
              </Button>
              <Badge count={size(item.attributes)} showZero color="var(--color-fill-secondary)" />
            </div>
            {deletable && (
              <Tooltip title={t('delete')}>
                <div className="remove-wrapper">
                  <CloseCircleFilled className="remove" onClick={handleRemoveAttribute(item)} />
                </div>
              </Tooltip>
            )}
          </StyledAttributeItem>
        );
      }),
    [t, deletable, handleOnChange, handleOpenAttributeConfiguration, handleRemoveAttribute, preFields, stateValue],
  );

  return (
    <StyledAttributesWrapper>
      {attributes}
      <StyledActions>
        <Button className="add" icon={<PlusOutlined />} type="link" onClick={handleAddAttribute}>
          {t('add')}
        </Button>
        <Button
          className="import-labels"
          icon={<ImportOutlined />}
          type="link"
          disabled={disabled}
          onClick={() => setBulkText('')}
        >
          {t('bulkLabelImport')}
        </Button>
      </StyledActions>
      <Modal
        title={t('bulkLabelImport')}
        open={isBulkModalOpen}
        afterOpenChange={(open) => {
          if (open) {
            bulkInputRef.current?.focus();
          }
        }}
        cancelText={t('cancel')}
        onCancel={() => setBulkText(null)}
        okText={t('bulkLabelAppend', { count: preview?.error ? 0 : preview?.labels.length ?? 0 })}
        okButtonProps={{ disabled: disabled || !preview?.labels.length || Boolean(preview.error) }}
        onOk={handleImport}
      >
        <p>{t('bulkLabelHint')}</p>
        <Input.TextArea
          ref={bulkInputRef}
          aria-label={String(t('bulkLabelImport'))}
          placeholder={t('bulkLabelPlaceholder') ?? undefined}
          value={bulkText ?? ''}
          onChange={(event) => setBulkText(event.target.value)}
          autoSize={{ minRows: 6, maxRows: 12 }}
          status={preview?.error ? 'error' : undefined}
        />
        {preview?.error && (
          <Typography.Text type="danger" role="alert" style={{ display: 'block', marginTop: 8 }}>
            {t(preview.error, { line: preview.line, value: preview.value })}
          </Typography.Text>
        )}
      </Modal>
      <AttributeConfiguration
        visible={isAttributeConfigurationOpen}
        value={stateValue[activeAttributeIndex]?.attributes || []}
        onClose={handleCloseAttributeConfiguration}
        onChange={handleChangeAttributes}
      />
    </StyledAttributesWrapper>
  );
}
