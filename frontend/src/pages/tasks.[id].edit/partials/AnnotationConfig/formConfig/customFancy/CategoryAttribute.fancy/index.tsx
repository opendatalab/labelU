import type { AffixProps, ButtonProps } from 'antd';
import { Affix, Dropdown, Select, InputNumber, Button, Form, Input, Tag, Tooltip, Tree } from 'antd';
import type { NamePath } from 'antd/es/form/interface';
import type { DataNode, TreeProps } from 'antd/es/tree';
import { filter, isEqual, map, omit, set, size, update } from 'lodash/fp';
import { forwardRef, useCallback, useEffect, useImperativeHandle, useMemo, useRef, useState } from 'react';
import styled from 'styled-components';
import Icon, { CloseCircleFilled, DownOutlined, ImportOutlined, PlusOutlined, StarFilled, SwapOutlined } from '@ant-design/icons';
import { FlexLayout } from '@labelu/components-react';
import { useTranslation } from '@labelu/i18n';

import { ReactComponent as TreeSwitcherIcon } from '@/assets/svg/tree-switcher.svg';
import { ReactComponent as DeleteIcon } from '@/assets/svg/delete.svg';
import type { FancyInputProps } from '@/components/FancyInput/types';

import { BulkImportModal } from '../BulkImportModal';
import type { BulkKeyValue } from '../BulkImportModal';
import { duplicatedValueValidator, listOmitWithId, listWrapWithId, wrapWithId } from '../utils';
import TagSwitcher from './TagSwitcher';

export enum CategoryType {
  Enum = 'enum',
  Array = 'array',
  String = 'string',
}

export enum StringType {
  Text = 'text',
  Number = 'number',
  Order = 'order',
  Regexp = 'regexp',
  English = 'english',
}

export interface CategoryAttributeItem {
  key: string;
  value: string;
  /** enum 为单选；tuple为多选；string为文本描述 */
  type: keyof typeof CategoryType;
  stringType?: keyof typeof StringType;
  /** 以下是属性分类才有的字段 */
  isDefault?: boolean;
  options?: CategoryAttributeOption[];
}

type CategoryAttributeOption = Omit<CategoryAttributeItem, 'options'>;

type CategoryAttributeStateOption = Omit<CategoryAttributeStateItem, 'options'>;

interface CategoryAttributeStateItem extends CategoryAttributeOption {
  id: string;
  options?: CategoryAttributeStateOption[];
}

export interface FancyCategoryAttributeProps extends FancyInputProps {
  value: CategoryAttributeItem[];
  defaultValue?: CategoryAttributeItem[];
  onChange?: (value: CategoryAttributeItem[]) => void;
  className?: string;
  style?: React.CSSProperties;
  affixProps?: AffixProps;
  addTagText?: string;
  addStringText?: string;
  showAddTag?: boolean;
  showAddString?: boolean;
  disabledStringOptions?: string[];
}

export interface FancyCategoryAttributeRef {
  addCategory: (cateType: CategoryType) => () => void;
  removeCategory: (category: CategoryAttributeStateItem) => () => void;
  openBulkImport: (kind: 'categories' | 'strings') => void;
}

// ====================== style ======================
const StyledTree = styled<React.FC<TreeProps>>(Tree)`
  .ant-tree-switcher {
    /* height: 1.5rem; */
  }
  .ant-tree-treenode {
    padding-left: 0.6rem;
    position: relative;
    padding-bottom: 0;
    margin-bottom: 0.5rem;
  }
  .ant-tree-node-content-wrapper {
    &:hover {
      background-color: transparent;
    }

    cursor: default;
  }

  .category {
    display: flex;
    align-items: baseline;
  }

  .option {
    display: flex;
    align-items: baseline;
  }

  .sn {
    position: absolute;
    top: 0.3rem;
    left: -2rem;
  }

  .icon {
    font-size: 2rem !important;
  }

  .category .ant-form-item,
  .option .ant-form-item {
    margin-bottom: 0;
    flex-grow: 1;
    margin-right: 0.5rem;
  }

  .add-option,
  .import-option {
    padding-left: 0;
  }

  .option-actions {
    display: flex;
    align-items: center;
    gap: 1rem;
    margin-bottom: 0.5rem;
  }

  .remove {
    cursor: pointer;
    font-size: 1rem;
    color: var(--color-text-tertiary);

    &:hover {
      color: var(--color-error);
    }
  }

  .multiple-switcher {
    cursor: pointer;
  }

  .text-form-wrapper {
    .ant-form-item {
      margin-bottom: 0.5rem;
    }
    .ant-form-item-row {
      display: flex;
      flex-direction: column;
      align-items: flex-start;
    }

    .ant-form-item-control {
      min-height: auto;
      width: 100%;
    }
  }

  .should-align-center {
    display: flex;
    align-items: center;
  }
`;

export const StyledFancyAttributeWrapper = styled.div`
  .buttons {
    background-color: #fff;
    flex-wrap: wrap;
  }
`;

const StyledStar = styled<React.FC<ButtonProps & { active: boolean }>>(Button)`
  color: ${(props) => (props.active ? 'var(--color-warning)' : 'var(--color-text-tertiary)')};
  margin-right: 0.5rem;

  &:hover .star-icon,
  &:active .star-icon {
    color: ${(props) => (props.active ? 'var(--color-warning)' : 'var(--color-text-tertiary)')};
  }
`;
// ======================= end =======================

const nestedWithoutId = map((item: CategoryAttributeStateItem) => {
  if (Array.isArray(item.options)) {
    return {
      ...omit(['id'])(item),
      options: listOmitWithId(item.options),
    };
  }

  return omit(['id'])(item);
});

const nestedWithId = map((item: CategoryAttributeItem) => {
  if (Array.isArray(item.options)) {
    return {
      ...wrapWithId(item),
      options: listWrapWithId(item.options),
    };
  }

  return wrapWithId(item);
});

type BulkImportTarget =
  | { kind: 'options'; cateIndex: number }
  | { kind: 'categories' }
  | { kind: 'strings' };

export const FancyCategoryAttribute = forwardRef<FancyCategoryAttributeRef, FancyCategoryAttributeProps>(
  function ForwardRefFancyCategoryAttribute(
    {
      defaultValue = [],
      value,
      fullField,
      onChange,
      className,
      style,
      affixProps,
      addTagText,
      addStringText,
      showAddTag = true,
      showAddString = true,
      disabled,
      disabledStringOptions,
    },
    ref,
  ) {
    const defaultValueWithId = useMemo(() => {
      return nestedWithId(defaultValue);
    }, [defaultValue]);
    const [stateValue, setValue] = useState<CategoryAttributeStateItem[]>(defaultValueWithId);
    const categoryMapping = useRef<Record<string, CategoryAttributeStateItem>>({});
    const optionMapping = useRef<Record<string, CategoryAttributeStateOption>>({});
    const { t } = useTranslation();
    const form = Form.useFormInstance();
    const [bulkTarget, setBulkTarget] = useState<BulkImportTarget | null>(null);

    const preFields = useMemo(() => {
      if (Array.isArray(fullField)) {
        return fullField;
      }
      return [fullField];
    }, [fullField]);

    const commitValue = useCallback(
      (next: CategoryAttributeStateItem[]) => {
        const clean = nestedWithoutId(next) as CategoryAttributeItem[];
        setValue(next);
        onChange?.(clean);
        form?.setFieldValue?.(preFields, clean);
      },
      [form, onChange, preFields],
    );

    const tagTitleMapping = useMemo<Record<CategoryType, string>>(
      () => ({
        [CategoryType.Enum]: String(t('radio')),
        [CategoryType.Array]: String(t('checkbox')),
        [CategoryType.String]: String(t('string')),
      }),
      [t],
    );

    const tooltipTitleMapping = useMemo<Record<CategoryType, string>>(
      () => ({
        [CategoryType.Enum]: String(t('switchToCheckbox')),
        [CategoryType.Array]: String(t('switchToRadio')),
        [CategoryType.String]: String(t('switchToText')),
      }),
      [t],
    );

    const stringTypeOptions = useMemo(
      () => [
        { label: String(t('anyCharacter')), value: StringType.Text },
        { label: String(t('order')), value: StringType.Order },
        { label: String(t('numberOnly')), value: StringType.Number },
        { label: String(t('englishOnly')), value: StringType.English },
        { label: String(t('customFormat')), value: StringType.Regexp },
      ],
      [t],
    );

    const resolvedAddTagText = addTagText ?? t('addCategory');
    const resolvedAddStringText = addStringText ?? t('addDescription');

    const handleOnChange = useCallback(
      (fieldPath: string) =>
        (
          changedValue: string | number | boolean | React.ChangeEvent<HTMLInputElement | HTMLTextAreaElement> | null,
        ) => {
          const targetValue = ['string', 'number', 'boolean'].includes(typeof changedValue)
            ? changedValue
            : changedValue === null
            ? ''
            : (changedValue as React.ChangeEvent<HTMLInputElement | HTMLTextAreaElement>).target.value;
          const newValue = set(fieldPath)(targetValue)(stateValue);

          setValue(newValue);
        },
      [stateValue],
    );

    const handleAddAttribute = useCallback(
      (cateType: CategoryType) => () => {
        const newAttribute =
          cateType === CategoryType.Enum
            ? wrapWithId({
                key: '',
                value: '',
                type: cateType,
                required: true,
                options: [],
              })
            : wrapWithId({
                key: '',
                value: '',
                type: cateType,
                required: true,
                maxLength: 1000,
                stringType: StringType.Text,
                defaultValue: '',
                regexp: '',
              });
        const newValue = [...stateValue, newAttribute];

        setValue(newValue);
        onChange?.(nestedWithoutId(newValue) as CategoryAttributeItem[]);
      },
      [onChange, stateValue],
    );

    const handleRemoveAttribute = useCallback(
      (category: CategoryAttributeStateItem) => () => {
        const newValue = stateValue.filter((item) => item.id !== category.id);

        setValue(newValue);
        onChange?.(nestedWithoutId(newValue) as CategoryAttributeItem[]);
      },
      [onChange, stateValue],
    );

    const handleAddOption = useCallback(
      (cateIndex: number) => () => {
        const newOption = wrapWithId({
          key: '',
          value: '',
        });
        const newValue = update(`[${cateIndex}]`)((cate) => {
          return {
            ...cate,
            options: [...cate.options, newOption],
          };
        })(stateValue);

        setValue(newValue);
        onChange?.(nestedWithoutId(newValue) as CategoryAttributeItem[]);
      },
      [onChange, stateValue],
    );

    const handleRemoveOption = useCallback(
      (cateIndex: number, option: CategoryAttributeStateItem) => () => {
        const newValue = update(`[${cateIndex}].options`)(
          filter((item: CategoryAttributeStateOption) => item.id !== option.id),
        )(stateValue);

        setValue(newValue);
        onChange?.(nestedWithoutId(newValue) as CategoryAttributeItem[]);
      },
      [onChange, stateValue],
    );

    const handleToggleDefault = useCallback(
      (cateIndex: number, optionIndex: number) => () => {
        const newValue = update(`[${cateIndex}].options[${optionIndex}].isDefault`)((isDefault: boolean) => {
          return !isDefault;
        })(stateValue);

        // isMultiple true，可以有多个默认值
        if ((newValue[cateIndex].type as CategoryType) === CategoryType.Enum) {
          for (let i = 0; i < size(stateValue[cateIndex].options); i++) {
            if (i !== optionIndex) {
              newValue[cateIndex].options[i].isDefault = false;
            }
          }
        }

        setValue(newValue);
        onChange?.(nestedWithoutId(newValue) as CategoryAttributeItem[]);
      },
      [onChange, stateValue],
    );

    const handleToggleMultiple = useCallback(
      (cateIndex: number) => () => {
        let newValue = update(`[${cateIndex}].type`)((itemType: CategoryType) => {
          return itemType === CategoryType.Enum ? CategoryType.Array : CategoryType.Enum;
        })(stateValue) as CategoryAttributeStateItem[];

        // 如果 isMultiple 由 true 变为 false，需要把所有 isDefault 为 true 的选项都变为 false
        if ((newValue[cateIndex].type as CategoryType) === CategoryType.Enum) {
          for (let i = 0; i < size(newValue[cateIndex].options); i++) {
            newValue = set(`[${cateIndex}].options[${i}].isDefault`)(false)(newValue);
          }
        }

        setValue(newValue);
        onChange?.(nestedWithoutId(newValue) as CategoryAttributeItem[]);
      },
      [onChange, stateValue],
    );

    useEffect(() => {
      categoryMapping.current = {};
      optionMapping.current = {};

      for (const item of stateValue) {
        if (item.options) {
          for (const option of item.options) {
            optionMapping.current[`${item.value}-${option.value}`] = option;
          }
        }

        categoryMapping.current[item.value] = item;
      }
    }, [stateValue]);

    // 暴露添加函数
    useImperativeHandle(
      ref,
      () => ({
        addCategory: handleAddAttribute,
        removeCategory: handleRemoveAttribute,
        openBulkImport: (kind: 'categories' | 'strings') => setBulkTarget({ kind }),
      }),
      [handleAddAttribute, handleRemoveAttribute],
    );

    // 给所有选项加上 id
    useEffect(() => {
      const stateValueWithoutId = nestedWithoutId(stateValue);

      if (!Array.isArray(value) || isEqual(value)(stateValueWithoutId)) {
        return;
      }

      setValue(
        value.map((item) => {
          if (!categoryMapping.current[item.value]) {
            if (!item.options) {
              return wrapWithId(item);
            }

            return {
              ...wrapWithId(item),
              options: map((option: CategoryAttributeOption) => {
                if (!optionMapping.current[`${item.value}-${option.value}`]) {
                  return wrapWithId(option);
                }

                return {
                  ...option,
                  id: optionMapping.current[`${item.value}-${option.value}`].id,
                };
              })(item.options),
            };
          }

          return {
            ...item,
            id: categoryMapping.current[item.value].id,
          };
        }),
      );
    }, [stateValue, value]);

    const finalStringTypeOptions = useMemo(() => {
      if (!disabledStringOptions) {
        return stringTypeOptions;
      }

      return stringTypeOptions.filter((option) => !disabledStringOptions.includes(option.value));
    }, [disabledStringOptions, stringTypeOptions]);

    const bulkExistingValues = useMemo(() => {
      if (!bulkTarget) {
        return [] as string[];
      }
      const taken = new Set<string>();
      const common = form?.getFieldValue('attributes');
      if (Array.isArray(common)) {
        common.forEach((item: { value?: string }) => {
          if (item?.value) {
            taken.add(item.value);
          }
        });
      }

      if (bulkTarget.kind === 'options') {
        const cate = stateValue[bulkTarget.cateIndex];
        (cate?.options ?? []).forEach((opt) => {
          if (opt?.value) {
            taken.add(opt.value);
          }
        });
        const formOptions = form?.getFieldValue([...preFields, bulkTarget.cateIndex, 'options']);
        if (Array.isArray(formOptions)) {
          formOptions.forEach((opt: { value?: string }) => {
            if (opt?.value) {
              taken.add(opt.value);
            }
          });
        }
      } else {
        stateValue.forEach((item) => {
          if (item?.value) {
            taken.add(item.value);
          }
        });
        const formItems = form?.getFieldValue(preFields);
        if (Array.isArray(formItems)) {
          formItems.forEach((item: { value?: string }) => {
            if (item?.value) {
              taken.add(item.value);
            }
          });
        }
      }

      return Array.from(taken);
    }, [bulkTarget, form, preFields, stateValue]);

    const handleBulkConfirm = useCallback(
      (items: BulkKeyValue[]) => {
        if (!bulkTarget || items.length === 0) {
          return;
        }
        if (bulkTarget.kind === 'options') {
          const addedOptions = items.map((item) =>
            wrapWithId({
              key: item.key,
              value: item.value,
            }),
          );
          const next = update(`[${bulkTarget.cateIndex}]`)((cate: CategoryAttributeStateItem) => ({
            ...cate,
            options: [...(cate?.options ?? []), ...addedOptions],
          }))(stateValue);
          commitValue(next);
        } else if (bulkTarget.kind === 'categories') {
          const addedCategories = items.map((item) =>
            wrapWithId({
              key: item.key,
              value: item.value,
              type: CategoryType.Enum,
              required: true,
              options: [],
            }),
          );
          commitValue([...stateValue, ...addedCategories]);
        } else {
          const addedStrings = items.map((item) =>
            wrapWithId({
              key: item.key,
              value: item.value,
              type: CategoryType.String,
              required: true,
              maxLength: 1000,
              stringType: StringType.Text,
              defaultValue: '',
              regexp: '',
            }),
          );
          commitValue([...stateValue, ...addedStrings]);
        }
        setBulkTarget(null);
      },
      [bulkTarget, commitValue, stateValue],
    );

    const makeTreeData = useCallback(
      (input: CategoryAttributeStateItem[], path: NamePath, preIndex?: number): DataNode[] => {
        if (!Array.isArray(input)) {
          // eslint-disable-next-line no-console
          console.warn('makeTreeData: input is not an array');
          return [];
        }

        return input.map((item, index) => {
          const itemType = item.type as CategoryType;
          const otherValueFields: NamePath[] = [];

          input.forEach((_, inputIndex) => {
            if (inputIndex !== index) {
              otherValueFields.push([...path, inputIndex, 'value']);
            }
          });

          if (Array.isArray(item.options) && [CategoryType.Enum, CategoryType.Array].includes(itemType)) {
            return {
              title: (
                <div className="category">
                  <div className="sn">{index + 1}</div>
                  <Form.Item name={[...path, index, 'key']} rules={[{ required: true, message: t('required') }]}>
                    <Input placeholder={t('key')} onChange={handleOnChange(`[${index}].key`)} />
                  </Form.Item>
                  <Form.Item
                    name={[...path, index, 'value']}
                    dependencies={otherValueFields}
                    // @ts-ignore
                    rules={[{ required: true, message: t('required') }, duplicatedValueValidator(path, index)]}
                  >
                    <Input placeholder={t('value')} onChange={handleOnChange(`[${index}].value`)} />
                  </Form.Item>
                  <FlexLayout>
                    <Tooltip title={t('isRequiredOrNot')}>
                      <Form.Item name={[...path, index, 'required']} label="">
                        <TagSwitcher
                          titleMapping={{
                            true: t('isRequired'),
                            false: t('optional'),
                          }}
                          onChange={handleOnChange(`[${index}].required`)}
                        />
                      </Form.Item>
                    </Tooltip>
                  </FlexLayout>
                  <div className="should-align-center">
                    <Tooltip title={tooltipTitleMapping[itemType]}>
                      <Tag className="multiple-switcher" onClick={handleToggleMultiple(index)}>
                        {tagTitleMapping[itemType]} <SwapOutlined />
                      </Tag>
                    </Tooltip>
                    <Tooltip title={t('delete')}>
                      <Icon className="remove" component={DeleteIcon} onClick={handleRemoveAttribute(item)} />
                    </Tooltip>
                  </div>
                </div>
              ),
              key: item.id,
              children: [
                // @ts-ignore
                ...makeTreeData(item.options, [...path, index, 'options'], index),
                {
                  key: `${item.id}-add`,
                  title: (
                    <div className="option-actions">
                      <Button className="add-option" icon={<PlusOutlined />} type="link" onClick={handleAddOption(index)}>
                        {t('addOption')}
                      </Button>
                      <Button
                        className="import-option"
                        icon={<ImportOutlined />}
                        type="link"
                        disabled={disabled}
                        onClick={() => setBulkTarget({ kind: 'options', cateIndex: index })}
                      >
                        {t('bulkOptionImport')}
                      </Button>
                    </div>
                  ),
                },
              ],
            };
          } else if (itemType === CategoryType.String) {
            return {
              title: (
                <div className="category">
                  <div className="sn">{index + 1}</div>
                  <Form.Item name={[...path, index, 'key']} rules={[{ required: true, message: t('required') }]}>
                    <Input placeholder={t('key')} onChange={handleOnChange(`[${index}].key`)} />
                  </Form.Item>
                  <Form.Item
                    name={[...path, index, 'value']}
                    dependencies={otherValueFields}
                    // @ts-ignore
                    rules={[{ required: true, message: t('required') }, duplicatedValueValidator(path, index)]}
                  >
                    <Input placeholder={t('value')} onChange={handleOnChange(`[${index}].value`)} />
                  </Form.Item>
                  <FlexLayout>
                    <Tooltip title={t('isRequiredOrNot')}>
                      <Form.Item name={[...path, index, 'required']} label="">
                        <TagSwitcher
                          titleMapping={{
                            true: t('isRequired'),
                            false: t('optional'),
                          }}
                          onChange={handleOnChange(`[${index}].required`)}
                        />
                      </Form.Item>
                    </Tooltip>
                  </FlexLayout>
                  <div className="should-align-center">
                    <Tag>{tagTitleMapping[itemType]}</Tag>
                    <Tooltip title={t('delete')}>
                      <Icon className="remove" component={DeleteIcon} onClick={handleRemoveAttribute(item)} />
                    </Tooltip>
                  </div>
                </div>
              ),
              key: item.id,
              children: [
                {
                  key: `${item.id}-string`,
                  title: (
                    <div className="text-form-wrapper">
                      {/* @ts-ignore */}
                      <Form.Item name={[...path, index, 'maxLength']} label={t('maxLength')}>
                        <InputNumber
                          style={{ width: '71.5%' }}
                          min={1}
                          onChange={handleOnChange(`[${index}].maxLength`)}
                        />
                      </Form.Item>
                      <Form.Item name={[...path, index, 'stringType']} label={t('stringType')}>
                        <Select
                          style={{ width: '71.5%' }}
                          options={finalStringTypeOptions}
                          onChange={handleOnChange(`[${index}].stringType`)}
                        />
                      </Form.Item>
                      {(item.stringType as StringType) === StringType.Regexp && (
                        <Form.Item name={[...path, index, 'regexp']} label={t('customFormat')}>
                          <Input.TextArea style={{ width: '71.5%' }} onChange={handleOnChange(`[${index}].regexp`)} />
                        </Form.Item>
                      )}
                      <Form.Item name={[...path, index, 'defaultValue']} label={t('defaultValue')}>
                        <Input.TextArea
                          style={{ width: '71.5%' }}
                          onChange={handleOnChange(`[${index}].defaultValue`)}
                        />
                      </Form.Item>
                    </div>
                  ),
                },
              ],
            };
          }

          return {
            title: (
              <div className="option">
                <Form.Item
                  name={[...path, index, 'key']}
                  // @ts-ignore
                  rules={[{ required: true, message: t('required') }]}
                >
                  <Input placeholder={t('key')} onChange={handleOnChange(`[${preIndex}]options[${index}].key`)} />
                </Form.Item>
                <Form.Item
                  name={[...path, index, 'value']}
                  // @ts-ignore
                  rules={[{ required: true, message: t('required') }, duplicatedValueValidator(path, index)]}
                >
                  <Input placeholder={t('value')} onChange={handleOnChange(`[${preIndex}]options[${index}].value`)} />
                </Form.Item>
                <Tooltip title={t('setAsDefault')}>
                  <StyledStar
                    active={Boolean(item.isDefault)}
                    icon={<StarFilled className="star-icon" />}
                    size="small"
                    type="text"
                    onClick={handleToggleDefault(preIndex!, index)}
                  />
                </Tooltip>
                <Tooltip title={t('delete')}>
                  <div className="remove-wrapper">
                    <CloseCircleFilled className="remove" onClick={handleRemoveOption(preIndex!, item)} />
                  </div>
                </Tooltip>
              </div>
            ),
            key: item.id,
          };
        });
      },
      [
        t,
        disabled,
        finalStringTypeOptions,
        handleAddOption,
        handleOnChange,
        handleRemoveAttribute,
        handleRemoveOption,
        handleToggleDefault,
        handleToggleMultiple,
        tagTitleMapping,
        tooltipTitleMapping,
      ],
    );

    const treeData = useMemo(() => makeTreeData(stateValue, fullField), [fullField, makeTreeData, stateValue]);

    const bulkModalConfig = useMemo(() => {
      if (!bulkTarget) {
        return null;
      }
      if (bulkTarget.kind === 'options') {
        return {
          title: t('bulkOptionImport'),
          hint: t('bulkOptionHint'),
          placeholder: t('bulkOptionPlaceholder') ?? undefined,
          okTextKey: 'bulkOptionAppend',
        };
      }
      if (bulkTarget.kind === 'categories') {
        return {
          title: t('bulkCategoryImport'),
          hint: t('bulkCategoryHint'),
          placeholder: t('bulkCategoryPlaceholder') ?? undefined,
          okTextKey: 'bulkCategoryAppend',
        };
      }
      return {
        title: t('bulkTextFieldImport'),
        hint: t('bulkTextFieldHint'),
        placeholder: t('bulkTextFieldPlaceholder') ?? undefined,
        okTextKey: 'bulkTextFieldAppend',
      };
    }, [bulkTarget, t]);

    const buttons = (
      <FlexLayout gap=".5rem" className="buttons">
        {showAddTag && (
          <Button
            className="add"
            icon={<PlusOutlined />}
            type="primary"
            ghost
            onClick={handleAddAttribute(CategoryType.Enum)}
          >
            {resolvedAddTagText}
          </Button>
        )}
        {showAddString && (
          <Button
            className="add"
            icon={<PlusOutlined />}
            type="primary"
            ghost
            onClick={handleAddAttribute(CategoryType.String)}
          >
            {resolvedAddStringText}
          </Button>
        )}
        {showAddTag && showAddString ? (
          <Dropdown
            trigger={['click']}
            disabled={disabled}
            menu={{
              items: [
                {
                  key: 'categories',
                  label: t('bulkCategoryImport'),
                  onClick: () => setBulkTarget({ kind: 'categories' }),
                },
                {
                  key: 'strings',
                  label: t('bulkTextFieldImport'),
                  onClick: () => setBulkTarget({ kind: 'strings' }),
                },
              ],
            }}
          >
            <Button icon={<ImportOutlined />} disabled={disabled}>
              {t('bulkImport')} <DownOutlined />
            </Button>
          </Dropdown>
        ) : showAddTag ? (
          <Button
            icon={<ImportOutlined />}
            disabled={disabled}
            onClick={() => setBulkTarget({ kind: 'categories' })}
          >
            {t('bulkCategoryImport')}
          </Button>
        ) : showAddString ? (
          <Button
            icon={<ImportOutlined />}
            disabled={disabled}
            onClick={() => setBulkTarget({ kind: 'strings' })}
          >
            {t('bulkTextFieldImport')}
          </Button>
        ) : null}
      </FlexLayout>
    );

    return (
      <StyledFancyAttributeWrapper className={className} style={style}>
        <StyledTree
          treeData={treeData}
          selectable={false}
          blockNode
          switcherIcon={<Icon className="icon" component={TreeSwitcherIcon} />}
        />
        {affixProps ? <Affix {...affixProps}>{buttons}</Affix> : buttons}
        <BulkImportModal
          open={bulkTarget !== null}
          title={bulkModalConfig?.title ?? t('bulkImport')}
          hint={bulkModalConfig?.hint}
          placeholder={bulkModalConfig?.placeholder}
          okTextKey={bulkModalConfig?.okTextKey}
          existingValues={bulkExistingValues}
          disabled={disabled}
          onCancel={() => setBulkTarget(null)}
          onConfirm={handleBulkConfirm}
        />
      </StyledFancyAttributeWrapper>
    );
  },
);
