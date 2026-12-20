import React, { useContext } from 'react';
import { Button, ColorPicker, Form, Input, Switch } from 'antd';
import { DeleteOutlined, PlusOutlined } from '@ant-design/icons';
import { useTranslation } from '@labelu/i18n';
import styled from 'styled-components';

import { TaskCreationContext } from '../../taskCreation.context';

const Row = styled.div`
  display: flex;
  align-items: center;
  gap: 8px;
  margin-bottom: 8px;
  flex-wrap: wrap;
`;

const AttrCard = styled.div`
  border: 1px solid #e5e7eb;
  border-radius: 8px;
  padding: 12px 16px;
  margin-bottom: 12px;
  background: #fafbfc;
`;

const Section = styled.div`
  margin-bottom: 24px;
  max-width: 720px;

  .section-title {
    font-weight: 600;
    margin-bottom: 4px;
  }

  .section-desc {
    color: #86909c;
    font-size: 12px;
    margin-bottom: 12px;
  }
`;

interface TagAttrOption {
  key: string;
  value: string;
  color: string;
}

interface TagAttr {
  key: string;
  value: string;
  multi?: boolean;
  options?: TagAttrOption[];
}

interface TextAttr {
  key: string;
  value: string;
}

const DEFAULT_COLORS = ['#3ba56d', '#165dff', '#ff7d00', '#f53f3f', '#722ed1', '#0fc6c2', '#eb2f96', '#faad14'];

/** 选项列表编辑器：选项名 + 颜色 */
function OptionListEditor({
  value,
  onChange,
  addText,
}: {
  value?: TagAttrOption[];
  onChange?: (v: TagAttrOption[]) => void;
  addText: string;
}) {
  const options = value ?? [];

  const update = (index: number, patch: Partial<TagAttrOption>) => {
    onChange?.(options.map((item, i) => (i === index ? { ...item, ...patch } : item)));
  };

  return (
    <div>
      {options.map((item, index) => (
        <Row key={index}>
          <Input
            style={{ width: 200 }}
            value={item.value}
            maxLength={32}
            onChange={(e) =>
              update(index, { value: e.target.value, key: e.target.value })
            }
          />
          <ColorPicker value={item.color} onChange={(c) => update(index, { color: c.toHexString() })} />
          <Button
            type="text"
            danger
            icon={<DeleteOutlined />}
            onClick={() => onChange?.(options.filter((_, i) => i !== index))}
          />
        </Row>
      ))}
      <Button
        type="dashed"
        size="small"
        icon={<PlusOutlined />}
        onClick={() =>
          onChange?.([
            ...options,
            { key: '', value: '', color: DEFAULT_COLORS[options.length % DEFAULT_COLORS.length] },
          ])
        }
      >
        {addText}
      </Button>
    </div>
  );
}

/** 选择器属性组编辑器（tagTool）：属性名 + 属性标识 + 多选 + 选项 */
function TagAttrListEditor({
  value,
  onChange,
  t,
}: {
  value?: TagAttr[];
  onChange?: (v: TagAttr[]) => void;
  t: (key: string) => string;
}) {
  const attrs = value ?? [];

  const update = (index: number, patch: Partial<TagAttr>) => {
    onChange?.(attrs.map((item, i) => (i === index ? { ...item, ...patch } : item)));
  };

  return (
    <div>
      {attrs.map((attr, index) => (
        <AttrCard key={index}>
          <Row>
            <Input
              style={{ width: 180 }}
              placeholder={t('textTagAttrKey')}
              value={attr.key}
              maxLength={32}
              onChange={(e) => update(index, { key: e.target.value })}
            />
            <Input
              style={{ width: 160 }}
              placeholder={t('textTagAttrValue')}
              value={attr.value}
              maxLength={32}
              onChange={(e) => update(index, { value: e.target.value })}
            />
            <span style={{ fontSize: 12, color: '#86909c' }}>{t('textTagAttrMulti')}</span>
            <Switch
              size="small"
              checked={!!attr.multi}
              onChange={(checked) => update(index, { multi: checked })}
            />
            <Button
              type="text"
              danger
              icon={<DeleteOutlined />}
              onClick={() => onChange?.(attrs.filter((_, i) => i !== index))}
            />
          </Row>
          <OptionListEditor
            value={attr.options}
            onChange={(options) => update(index, { options })}
            addText={t('textAddTagOption')}
          />
        </AttrCard>
      ))}
      <Button
        type="dashed"
        icon={<PlusOutlined />}
        onClick={() =>
          onChange?.([...attrs, { key: '', value: `attr${attrs.length + 1}`, multi: false, options: [] }])
        }
      >
        {t('textAddTagAttr')}
      </Button>
    </div>
  );
}

/** 全局文本属性编辑器（textTool）：属性名 + 属性标识 */
function TextAttrListEditor({
  value,
  onChange,
  t,
}: {
  value?: TextAttr[];
  onChange?: (v: TextAttr[]) => void;
  t: (key: string) => string;
}) {
  const attrs = value ?? [];

  const update = (index: number, patch: Partial<TextAttr>) => {
    onChange?.(attrs.map((item, i) => (i === index ? { ...item, ...patch } : item)));
  };

  return (
    <div>
      {attrs.map((attr, index) => (
        <Row key={index}>
          <Input
            style={{ width: 180 }}
            placeholder={t('textTextAttrKey')}
            value={attr.key}
            maxLength={32}
            onChange={(e) => update(index, { key: e.target.value })}
          />
          <Input
            style={{ width: 160 }}
            placeholder={t('textTextAttrValue')}
            value={attr.value}
            maxLength={32}
            onChange={(e) => update(index, { value: e.target.value })}
          />
          <Button
            type="text"
            danger
            icon={<DeleteOutlined />}
            onClick={() => onChange?.(attrs.filter((_, i) => i !== index))}
          />
        </Row>
      ))}
      <Button
        type="dashed"
        icon={<PlusOutlined />}
        onClick={() => onChange?.([...attrs, { key: '', value: `text${attrs.length + 1}` }])}
      >
        {t('textAddTextAttr')}
      </Button>
    </div>
  );
}

/** 文本标注工具配置：选择器工具（tagTool）属性组 + 全局文本工具（textTool）属性 */
const TextConfigPanel = () => {
  const { annotationFormInstance } = useContext(TaskCreationContext);
  const { t } = (useTranslation as unknown as () => { t: (key: string, options?: any) => string })();

  return (
    <Form form={annotationFormInstance} layout="vertical" style={{ maxWidth: 720 }}>
      <Section>
        <div className="section-title">{t('textTagAttrsConfig')}</div>
        <div className="section-desc">{t('textTagAttrsConfigHint')}</div>
        <Form.Item name={['text', 'tags']}>
          <TagAttrListEditor t={t} />
        </Form.Item>
      </Section>
      <Section>
        <div className="section-title">{t('textTextAttrsConfig')}</div>
        <div className="section-desc">{t('textTextAttrsConfigHint')}</div>
        <Form.Item name={['text', 'texts']}>
          <TextAttrListEditor t={t} />
        </Form.Item>
      </Section>
    </Form>
  );
};

export default TextConfigPanel;