import { Input, Modal, Typography } from 'antd';
import type { TextAreaRef } from 'antd/es/input/TextArea';
import { useEffect, useMemo, useRef, useState } from 'react';
import { useTranslation } from '@labelu/i18n';

import type { BulkKeyValue } from './parseBulkKeyValues';
import { parseBulkKeyValues } from './parseBulkKeyValues';

export type { BulkKeyValue } from './parseBulkKeyValues';
export { parseBulkKeyValues } from './parseBulkKeyValues';

export interface BulkImportModalProps {
  open: boolean;
  title: React.ReactNode;
  hint?: React.ReactNode;
  placeholder?: string;
  okTextKey?: string;
  existingValues: Iterable<string>;
  disabled?: boolean;
  onCancel: () => void;
  onConfirm: (items: BulkKeyValue[]) => void;
}

export function BulkImportModal({
  open,
  title,
  hint,
  placeholder,
  okTextKey = 'bulkLabelAppend',
  existingValues,
  disabled,
  onCancel,
  onConfirm,
}: BulkImportModalProps) {
  const { t } = useTranslation();
  const [text, setText] = useState('');
  const inputRef = useRef<TextAreaRef>(null);

  useEffect(() => {
    if (!open) {
      setText('');
      return;
    }
    const timer = window.setTimeout(() => {
      inputRef.current?.focus();
    }, 50);
    return () => window.clearTimeout(timer);
  }, [open]);

  const preview = useMemo(() => {
    if (!open) {
      return null;
    }
    return parseBulkKeyValues(text, existingValues, t);
  }, [existingValues, open, t, text]);

  const validCount = preview && !preview.error ? preview.labels.length : 0;

  const handleOk = () => {
    if (!preview || preview.error || preview.labels.length === 0) {
      return;
    }
    onConfirm(preview.labels);
    setText('');
  };

  return (
    <Modal
      title={title}
      open={open}
      afterOpenChange={(visible) => {
        if (visible) {
          inputRef.current?.focus();
        }
      }}
      cancelText={t('cancel')}
      onCancel={onCancel}
      okText={t(okTextKey, { count: validCount })}
      okButtonProps={{ disabled: disabled || validCount === 0 || Boolean(preview?.error) }}
      onOk={handleOk}
    >
      <p>{hint ?? t('bulkLabelHint')}</p>
      <Input.TextArea
        ref={inputRef}
        aria-label={typeof title === 'string' ? title : String(t('bulkLabelImport'))}
        placeholder={placeholder ?? t('bulkLabelPlaceholder') ?? undefined}
        value={text}
        onChange={(event) => setText(event.target.value)}
        autoSize={{ minRows: 6, maxRows: 12 }}
        status={preview?.error ? 'error' : undefined}
      />
      {preview?.error && (
        <Typography.Text type="danger" role="alert" style={{ display: 'block', marginTop: 8 }}>
          {preview.error}
        </Typography.Text>
      )}
    </Modal>
  );
}
