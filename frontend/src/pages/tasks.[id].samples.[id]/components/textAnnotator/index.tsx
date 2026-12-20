import React, {
  forwardRef,
  useCallback,
  useContext,
  useEffect,
  useImperativeHandle,
  useMemo,
  useRef,
  useState,
} from 'react';
import { Button, Empty, Input, Modal, Spin, message } from 'antd';
import { CopyOutlined, DeleteOutlined, PlusOutlined, UserOutlined } from '@ant-design/icons';
import { useParams, useRouteLoaderData } from 'react-router-dom';
import { useHotkeys } from 'react-hotkeys-hook';
import { useTranslation } from '@labelu/i18n';
import styled from 'styled-components';

import { SampleState } from '@/api/types';
import type { getSample } from '@/api/services/samples';
import type { TaskLoaderResult } from '@/loaders/task.loader';

import AnnotationContext, { textWorkbenchActions } from '../../annotation.context';
import { SAMPLE_CHANGED } from '../annotationRightCorner';

export const TAG_TOOL = 'tagTool';
export const TEXT_TOOL = 'textTool';

const PRIMARY_COLOR = '#10B981';
const USER_AVATAR_COLOR = '#1677FF';

export interface TagAttrOption {
  key: string;
  value: string;
  color?: string;
}

export interface TagAttr {
  key: string;
  value: string;
  multi?: boolean;
  options?: TagAttrOption[];
}

export interface TextAttr {
  key: string;
  value: string;
}

export interface TextTaskConfig {
  /** 选择器工具属性组（tagTool），支持多属性多标签 */
  tags?: TagAttr[];
  /** 全局文本工具属性（textTool），多轮对话按 turn{i}Query/SoftGt/Tools 命名展开 */
  texts?: TextAttr[];
}

export interface TextAnnotatorRef {
  getAnnotations: () => Record<string, unknown>;
  getSample: () => { id: number } | undefined;
}

interface TextAnnotatorProps {
  sampleId: number;
  fileUrl?: string;
  /** 样本已保存的结果（sample.data.result 的原始字符串） */
  savedResult?: string;
  sampleState?: string;
  /** 预标注（sample.state === NEW 时作为初始结果） */
  preAnnotationData?: unknown;
  config?: TextTaskConfig;
  disabled?: boolean;
  toolbarRight?: React.ReactNode;
  sidebar?: React.ReactNode;
  totalCount?: number;
}

const Layout = styled.div`
  display: flex;
  flex-direction: column;
  height: calc(100vh - 60px);
  background: #f3f4f6;
`;

const Toolbar = styled.div`
  flex-shrink: 0;
  display: flex;
  justify-content: space-between;
  align-items: center;
  padding: 8px 16px;
  background: #fff;
  border-bottom: 1px solid #e5e7eb;
`;

const PositionText = styled.span`
  font-size: 13px;
  color: #6b7280;
  font-weight: 600;
`;

const Body = styled.div`
  flex: 1;
  min-height: 0;
  display: flex;
`;

const CenterColumn = styled.div`
  flex: 1;
  min-width: 0;
  display: flex;
  flex-direction: column;
`;

const CenterScroll = styled.div`
  flex: 1;
  min-height: 0;
  overflow: auto;
  padding: 20px 28px;
`;

const QueryBubble = styled.div`
  display: flex;
  gap: 10px;
  margin-bottom: 20px;

  .qb-avatar {
    flex-shrink: 0;
    width: 32px;
    height: 32px;
    border-radius: 50%;
    background: ${USER_AVATAR_COLOR};
    color: #fff;
    display: flex;
    align-items: center;
    justify-content: center;
    font-size: 15px;
  }

  .qb-content {
    max-width: 82%;
  }

  .qb-label {
    font-size: 12px;
    color: #6b7280;
    margin-bottom: 4px;
    display: flex;
    align-items: center;
    gap: 4px;
  }

  .qb-text {
    background: #fff;
    border: 1px solid #e5e7eb;
    border-radius: 4px 12px 12px 12px;
    padding: 12px 16px;
    font-size: 14px;
    line-height: 1.8;
    color: #1f2937;
    white-space: pre-wrap;
    word-break: break-word;
    user-select: text;
  }
`;

const SectionHeader = styled.div`
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin: 4px 0 12px;

  .sh-title {
    font-size: 14px;
    font-weight: 600;
    color: #1f2937;
  }
`;

const EditorCard = styled.div`
  background: #fff;
  border: 1px solid #e5e7eb;
  border-radius: 8px;
  padding: 14px 16px;
  margin-bottom: 16px;

  .ec-header {
    display: flex;
    align-items: center;
    justify-content: space-between;
    margin-bottom: 10px;
  }

  .ec-title {
    font-size: 14px;
    font-weight: 600;
    color: #1f2937;
  }

  .ec-actions {
    display: flex;
    align-items: center;
    gap: 6px;
  }

  .ec-json {
    width: 100%;
    box-sizing: border-box;
    resize: vertical;
    border: 1px solid #e5e7eb;
    border-radius: 6px;
    padding: 10px 12px;
    font-size: 13px;
    font-family: 'JetBrains Mono', Consolas, 'Courier New', monospace;
    line-height: 1.6;
    color: #1f2937;
    background: #fafafa;

    &:focus {
      outline: none;
      border-color: #3b82f6;
    }

    &.has-error {
      border-color: #ef4444;
      background: #fef2f2;
    }

    &.plain {
      font-family: inherit;
      background: #fff;
    }
  }

  .ec-error {
    margin-top: 8px;
    font-size: 12px;
    color: #ef4444;
  }

  .tce-row {
    display: flex;
    align-items: center;
    gap: 8px;
    margin-bottom: 8px;
  }

  .tce-label {
    flex-shrink: 0;
    width: 60px;
    font-size: 13px;
    color: #6b7280;
  }

  .tce-key {
    width: 200px;
    flex-shrink: 0;
  }
`;

const ModeButton = styled.button<{ $active?: boolean }>`
  border: 1px solid ${(p) => (p.$active ? PRIMARY_COLOR : '#e5e7eb')};
  background: ${(p) => (p.$active ? '#10b9811a' : '#fff')};
  color: ${(p) => (p.$active ? PRIMARY_COLOR : '#6b7280')};
  border-radius: 6px;
  padding: 2px 10px;
  font-size: 12px;
  cursor: pointer;
  line-height: 20px;
`;

const BottomBar = styled.div`
  flex-shrink: 0;
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 10px 28px;
  background: #fff;
  border-top: 1px solid #e5e7eb;

  .bb-left {
    display: flex;
    align-items: center;
    gap: 10px;
  }

  .bb-right {
    display: flex;
    align-items: center;
    gap: 10px;
  }

  .bb-hint {
    font-size: 12px;
    color: #9ca3af;
    margin-right: 4px;
  }
`;

const ApproveButton = styled(Button)`
  background: linear-gradient(135deg, #3b9dff, #1677ff) !important;
  border: none !important;
  color: #fff !important;
  font-weight: 600;
  box-shadow: 0 4px 12px rgba(22, 119, 255, 0.28);

  &:hover,
  &:focus {
    background: linear-gradient(135deg, #55adff, #2f86ff) !important;
    border: none !important;
    color: #fff !important;
  }

  &:disabled {
    background: #d1d5db !important;
    border-color: #d1d5db !important;
    color: #fff !important;
  }
`;

const RightPanelWide = styled.div`
  flex-shrink: 0;
  width: 300px;
  overflow: auto;
  background: #fff;
  border-left: 1px solid #e5e7eb;
  padding: 16px;

  .panel-title {
    font-weight: 600;
    margin: 0 0 12px;
    font-size: 14px;
    color: #1f2937;
  }

  .panel-desc {
    color: #86909c;
    font-size: 12px;
    margin-bottom: 12px;
  }

  .panel-module {
    margin-bottom: 24px;
  }

  .label-list {
    display: flex;
    flex-wrap: wrap;
    gap: 8px;
  }

  .baseline-item {
    margin-bottom: 12px;
  }

  .baseline-attr {
    display: flex;
    align-items: center;
    justify-content: space-between;
    font-size: 12px;
    color: #6b7280;
    margin-bottom: 4px;
  }

  .baseline-copy {
    cursor: pointer;
    color: #3b82f6;
    font-size: 12px;
    display: inline-flex;
    align-items: center;
    gap: 3px;
  }

  .baseline-code {
    margin: 0;
    background: #f3f4f6;
    border-radius: 6px;
    padding: 10px 12px;
    font-size: 12px;
    font-family: 'JetBrains Mono', Consolas, 'Courier New', monospace;
    line-height: 1.6;
    white-space: pre-wrap;
    word-break: break-all;
    max-height: 220px;
    overflow: auto;
    color: #1f2937;
  }

  .baseline-empty {
    font-size: 12px;
    color: #9ca3af;
  }

  .info-row {
    display: flex;
    font-size: 12px;
    line-height: 2;
    color: #1f2937;
  }

  .info-label {
    flex-shrink: 0;
    width: 64px;
    color: #6b7280;
  }

  .shortcut-row {
    display: flex;
    align-items: center;
    justify-content: space-between;
    font-size: 12px;
    color: #6b7280;
    line-height: 2.2;
  }

  .shortcut-keys {
    font-family: 'JetBrains Mono', Consolas, monospace;
    background: #f3f4f6;
    border: 1px solid #e5e7eb;
    border-radius: 4px;
    padding: 0 6px;
    color: #1f2937;
  }
`;

const RejectBanner = styled.div`
  background: #fef2f2;
  border: 1px solid #fecaca;
  color: #ef4444;
  border-radius: 6px;
  padding: 8px 10px;
  font-size: 12px;
  line-height: 1.6;
  margin-bottom: 16px;
  word-break: break-word;
`;

const LabelChip = styled.span<{ $color: string; $active?: boolean }>`
  display: inline-flex;
  align-items: center;
  padding: 2px 10px;
  border-radius: 4px;
  font-size: 13px;
  cursor: pointer;
  border: 1px solid ${(p) => p.$color};
  color: ${(p) => (p.$active ? '#fff' : p.$color)};
  background: ${(p) => (p.$active ? p.$color : 'transparent')};
  user-select: none;
`;

const TOOL_CALL_ARGS_KEYS = ['args', 'arguments', 'parameters'];

export interface ToolCallData {
  name: string;
  argsKey: string;
  args: Record<string, unknown>;
}

/** 解析工具调用 JSON：{"name": "...", "args"|"arguments"|"parameters": {...}} */
export function parseToolCall(value: string): ToolCallData | null {
  const trimmed = (value ?? '').trim();
  if (!trimmed.startsWith('{')) {
    return null;
  }
  try {
    const parsed = JSON.parse(trimmed);
    if (parsed && typeof parsed === 'object' && !Array.isArray(parsed) && typeof parsed.name === 'string') {
      const argsKey =
        TOOL_CALL_ARGS_KEYS.find((key) => parsed[key] && typeof parsed[key] === 'object' && !Array.isArray(parsed[key])) ??
        'args';
      return { name: parsed.name, argsKey, args: (parsed[argsKey] as Record<string, unknown>) ?? {} };
    }
  } catch {
    // 非 JSON，按普通文本处理
  }
  return null;
}

/** 解析驳回原因（result 顶层 _rejectReason 字段） */
function parseRejectReason(source: unknown): string {
  if (!source) {
    return '';
  }
  try {
    const parsed = typeof source === 'string' ? JSON.parse(source) : source;
    return typeof (parsed as any)?._rejectReason === 'string' ? (parsed as any)._rejectReason : '';
  } catch {
    return '';
  }
}

/** 解析样本结果/预标注为编辑器状态 */
function parseAnnotations(source: unknown): {
  tagValues: Record<string, string[]>;
  textValues: Record<string, string>;
} {
  const empty = {
    tagValues: {} as Record<string, string[]>,
    textValues: {} as Record<string, string>,
  };
  if (!source) {
    return empty;
  }
  let parsed: any = source;
  if (typeof source === 'string') {
    try {
      parsed = JSON.parse(source);
    } catch {
      return empty;
    }
  }
  if (!parsed || typeof parsed !== 'object') {
    return empty;
  }
  const tagResult = parsed?.[TAG_TOOL]?.result;
  const textResult = parsed?.[TEXT_TOOL]?.result;
  const tagValues: Record<string, string[]> = {};
  if (Array.isArray(tagResult)) {
    tagResult.forEach((item: any) => {
      if (item?.value && typeof item.value === 'object') {
        Object.entries(item.value).forEach(([attr, vals]) => {
          tagValues[attr] = (Array.isArray(vals) ? vals : [vals]).map(String).filter(Boolean);
        });
      }
    });
  }
  const textValues: Record<string, string> = {};
  if (Array.isArray(textResult)) {
    textResult.forEach((item: any) => {
      if (item?.value && typeof item.value === 'object') {
        Object.entries(item.value).forEach(([attr, val]) => {
          if (val !== undefined && val !== null && String(val) !== '') {
            textValues[attr] = String(val);
          }
        });
      }
    });
  }
  return { tagValues, textValues };
}

function hasAnyAnnotation(annotations: ReturnType<typeof parseAnnotations>) {
  return Object.keys(annotations.tagValues).length > 0 || Object.keys(annotations.textValues).length > 0;
}

/** 参数值反序列化展示：字符串原样，其他类型 JSON 序列化 */
function displayParamValue(value: unknown): string {
  return typeof value === 'string' ? value : JSON.stringify(value);
}

/** 参数值类型推断：可解析为 JSON 的用解析结果，否则按字符串 */
function coerceParamValue(raw: string): unknown {
  const trimmed = raw.trim();
  if (!trimmed) {
    return '';
  }
  try {
    return JSON.parse(trimmed);
  } catch {
    return raw;
  }
}

interface ToolCallVisualEditorProps {
  value: string;
  disabled?: boolean;
  onChange: (next: string) => void;
}

/** 工具调用可视化编辑器：工具名 + 参数键值对 */
function ToolCallVisualEditor({ value, disabled, onChange }: ToolCallVisualEditorProps) {
  const { t } = useTranslation();
  const parsed = parseToolCall(value);
  if (!parsed) {
    return null;
  }
  const entries = Object.entries(parsed.args);
  const toRows = (list: Array<[string, unknown]>): Array<[string, string]> =>
    list.map(([key, val]) => [key, displayParamValue(val)]);

  const emit = (name: string, rows: Array<[string, string]>) => {
    const args: Record<string, unknown> = {};
    rows.forEach(([key, val]) => {
      if (key.trim()) {
        args[key.trim()] = coerceParamValue(val);
      }
    });
    onChange(JSON.stringify({ name, [parsed.argsKey]: args }, null, 2));
  };

  return (
    <div>
      <div className="tce-row">
        <span className="tce-label">{t('textToolNameLabel')}</span>
        <Input value={parsed.name} disabled={disabled} onChange={(e) => emit(e.target.value, toRows(entries))} />
      </div>
      <div className="tce-row">
        <span className="tce-label">{t('textParamsLabel')}</span>
      </div>
      {entries.map(([key, val], index) => (
        <div className="tce-row" key={index}>
          <span className="tce-label" />
          <Input
            className="tce-key"
            value={key}
            placeholder={String(t('textParamKeyPlaceholder'))}
            disabled={disabled}
            onChange={(e) =>
              emit(
                parsed.name,
                toRows(entries).map((row, i) => (i === index ? [e.target.value, row[1]] : row)),
              )
            }
          />
          <Input
            value={displayParamValue(val)}
            placeholder={String(t('textParamValuePlaceholder'))}
            disabled={disabled}
            onChange={(e) =>
              emit(
                parsed.name,
                toRows(entries).map((row, i) => (i === index ? [row[0], e.target.value] : row)),
              )
            }
          />
          <Button
            type="text"
            size="small"
            icon={<DeleteOutlined />}
            disabled={disabled}
            onClick={() =>
              emit(
                parsed.name,
                toRows(entries.filter((_, i) => i !== index)),
              )
            }
          />
        </div>
      ))}
      <div className="tce-row">
        <span className="tce-label" />
        <Button
          type="dashed"
          size="small"
          icon={<PlusOutlined />}
          disabled={disabled}
          onClick={() => emit(parsed.name, [...toRows(entries), ['', '']])}
        >
          {t('textAddParam')}
        </Button>
      </div>
    </div>
  );
}

const TextAnnotator = forwardRef<TextAnnotatorRef, TextAnnotatorProps>(function TextAnnotator(
  { sampleId, fileUrl, savedResult, sampleState, preAnnotationData, config, disabled, toolbarRight, sidebar, totalCount: totalCountProp },
  ref,
) {
  const { t } = useTranslation();
  const [text, setText] = useState<string>('');
  const [loading, setLoading] = useState(true);
  const [tagValues, setTagValues] = useState<Record<string, string[]>>({});
  const [textValues, setTextValues] = useState<Record<string, string>>({});
  const [baselineTextValues, setBaselineTextValues] = useState<Record<string, string>>({});
  const [rejectedReason, setRejectedReason] = useState('');
  const [editorModes, setEditorModes] = useState<Record<string, 'visual' | 'json'>>({});
  const [jsonErrors, setJsonErrors] = useState<Record<string, boolean>>({});
  const [rejectOpen, setRejectOpen] = useState(false);
  const [rejectReasonInput, setRejectReasonInput] = useState('');
  const toolCallAttrsRef = useRef<Set<string>>(new Set());
  const snapshotRef = useRef<{
    tagValues: Record<string, string[]>;
    textValues: Record<string, string>;
  } | null>(null);

  const routeParams = useParams();
  const routeSample = (useRouteLoaderData('annotation') as any)?.sample as
    | Awaited<ReturnType<typeof getSample>>
    | undefined;
  const { samples: contextSamples } = useContext(AnnotationContext);

  const tagAttrs = useMemo(() => config?.tags ?? [], [config]);
  const textAttrs = useMemo(() => config?.texts ?? [], [config]);

  const sampleIndex = useMemo(() => {
    if (!contextSamples || !routeParams.sampleId) {
      return -1;
    }
    return contextSamples.findIndex((item) => item.id === +routeParams.sampleId!);
  }, [contextSamples, routeParams.sampleId]);

  const totalCount = totalCountProp || contextSamples?.length || 0;

  // 加载文本内容
  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    if (!fileUrl) {
      setText('');
      setLoading(false);
      return;
    }
    fetch(fileUrl)
      .then((res) => {
        if (!res.ok) {
          throw new Error(`load text failed: ${res.status}`);
        }
        return res.text();
      })
      .then((content) => {
        if (!cancelled) {
          setText(content);
          setLoading(false);
        }
      })
      .catch(() => {
        if (!cancelled) {
          setText('');
          setLoading(false);
          message.error(t('textContentLoadFailed'));
        }
      });
    return () => {
      cancelled = true;
    };
  }, [fileUrl, t]);

  // 初始化结果：优先读已保存结果（含被驳回后暂存的修改），否则读预标注
  useEffect(() => {
    const savedAnnotations = parseAnnotations(savedResult);
    const preAnnotations = parseAnnotations((preAnnotationData as any)?.annotations ?? preAnnotationData);
    const annotations = hasAnyAnnotation(savedAnnotations) ? savedAnnotations : preAnnotations;
    const baseline = hasAnyAnnotation(preAnnotations) ? preAnnotations.textValues : savedAnnotations.textValues;

    setTagValues(annotations.tagValues);
    setTextValues(annotations.textValues);
    setBaselineTextValues({ ...baseline });
    setRejectedReason(parseRejectReason(savedResult));
    setJsonErrors({});

    const toolCallAttrs = new Set<string>();
    const modes: Record<string, 'visual' | 'json'> = {};
    Object.entries(annotations.textValues).forEach(([attr, value]) => {
      if (parseToolCall(value)) {
        toolCallAttrs.add(attr);
        modes[attr] = 'visual';
      }
    });
    toolCallAttrsRef.current = toolCallAttrs;
    setEditorModes(modes);

    snapshotRef.current = {
      tagValues: annotations.tagValues,
      textValues: annotations.textValues,
    };
  }, [sampleId, savedResult, sampleState, preAnnotationData]);

  useImperativeHandle(
    ref,
    () => ({
      getAnnotations: () => {
        const result: Record<string, unknown> = {};
        const tagValue: Record<string, string[]> = {};
        Object.entries(tagValues).forEach(([attr, vals]) => {
          if (vals.length) {
            tagValue[attr] = vals;
          }
        });
        if (Object.keys(tagValue).length) {
          result[TAG_TOOL] = {
            toolName: TAG_TOOL,
            result: [{ id: 'tag-1', type: 'tag', value: tagValue }],
          };
        }
        const textValue: Record<string, string> = {};
        Object.entries(textValues).forEach(([attr, val]) => {
          if (val && String(val).trim()) {
            textValue[attr] = String(val).trim();
          }
        });
        if (Object.keys(textValue).length) {
          result[TEXT_TOOL] = {
            toolName: TEXT_TOOL,
            result: [{ id: 'text-1', type: 'text', value: textValue }],
          };
        }
        return result;
      },
      getSample: () => ({ id: sampleId }),
    }),
    [tagValues, textValues, sampleId],
  );

  const toggleTagValue = useCallback(
    (attr: TagAttr, optionValue: string) => {
      if (disabled) {
        return;
      }
      setTagValues((prev) => {
        const current = prev[attr.value] ?? [];
        const next = current.includes(optionValue)
          ? current.filter((v) => v !== optionValue)
          : attr.multi
            ? [...current, optionValue]
            : [optionValue];
        return { ...prev, [attr.value]: next };
      });
    },
    [disabled],
  );

  const updateTextValue = useCallback((attr: string, val: string) => {
    setTextValues((prev) => ({ ...prev, [attr]: val }));
  }, []);

  // =================== 工具调用工作台 ===================

  const setEditorMode = useCallback((attr: string, mode: 'visual' | 'json') => {
    setEditorModes((prev) => ({ ...prev, [attr]: mode }));
  }, []);

  const handleJsonChange = useCallback(
    (attr: string, val: string) => {
      updateTextValue(attr, val);
      if (!val.trim()) {
        setJsonErrors((prev) => ({ ...prev, [attr]: false }));
        return;
      }
      try {
        JSON.parse(val);
        setJsonErrors((prev) => ({ ...prev, [attr]: false }));
      } catch {
        setJsonErrors((prev) => ({ ...prev, [attr]: true }));
      }
    },
    [updateTextValue],
  );

  const formatJson = useCallback(
    (attr: string) => {
      try {
        const pretty = JSON.stringify(JSON.parse(textValues[attr] ?? ''), null, 2);
        updateTextValue(attr, pretty);
        setJsonErrors((prev) => ({ ...prev, [attr]: false }));
      } catch {
        message.warning(t('textJsonInvalid'));
      }
    },
    [textValues, t, updateTextValue],
  );

  const fillBaseline = useCallback(() => {
    if (disabled || !Object.keys(baselineTextValues).length) {
      return;
    }
    setTextValues((prev) => ({ ...prev, ...baselineTextValues }));
    setJsonErrors({});
    message.success(t('textBaselineFilled'));
  }, [baselineTextValues, disabled, t]);

  const cancelEdit = useCallback(() => {
    const snapshot = snapshotRef.current;
    if (!snapshot || disabled) {
      return;
    }
    setTagValues(snapshot.tagValues);
    setTextValues(snapshot.textValues);
    setJsonErrors({});
    message.info(t('textEditCancelled'));
  }, [disabled, t]);

  const hasJsonError = useMemo(() => {
    if (Object.values(jsonErrors).some(Boolean)) {
      return true;
    }
    return textAttrs.some((attr) => {
      if (!toolCallAttrsRef.current.has(attr.value)) {
        return false;
      }
      if ((editorModes[attr.value] ?? 'visual') !== 'visual') {
        return false;
      }
      const value = (textValues[attr.value] ?? '').trim();
      return value !== '' && !parseToolCall(value);
    });
  }, [editorModes, jsonErrors, textAttrs, textValues]);

  const handleApprove = useCallback(() => {
    if (disabled || hasJsonError) {
      return;
    }
    textWorkbenchActions.current?.approve();
  }, [disabled, hasJsonError]);

  const handleRejectSubmit = useCallback(() => {
    const reason = rejectReasonInput.trim();
    if (!reason) {
      message.warning(t('textRejectReasonRequired'));
      return;
    }
    setRejectOpen(false);
    setRejectReasonInput('');
    textWorkbenchActions.current?.reject(reason);
  }, [rejectReasonInput, t]);

  const handleSaveDraft = useCallback(() => {
    if (disabled) {
      return;
    }
    textWorkbenchActions.current?.saveDraft();
  }, [disabled]);

  const copyText = useCallback(
    (value: string) => {
      navigator.clipboard
        ?.writeText(value)
        .then(() => message.success(t('copied')))
        .catch(() => undefined);
    },
    [t],
  );

  // 全局快捷键：J/K 上一条/下一条，Ctrl+Enter 通过，Ctrl+D 驳回，Ctrl+B 填充基准，Esc 取消编辑
  useHotkeys(
    'j',
    () => {
      document.dispatchEvent(new CustomEvent(SAMPLE_CHANGED, { detail: 'prev' }));
    },
    {},
    [],
  );
  useHotkeys(
    'k',
    () => {
      document.dispatchEvent(new CustomEvent(SAMPLE_CHANGED, { detail: 'next' }));
    },
    {},
    [],
  );
  useHotkeys(
    'ctrl+enter, meta+enter',
    (e) => {
      e.preventDefault();
      handleApprove();
    },
    { enableOnFormTags: true },
    [handleApprove],
  );
  useHotkeys(
    'ctrl+d, meta+d',
    (e) => {
      e.preventDefault();
      if (!disabled) {
        setRejectOpen(true);
      }
    },
    { enableOnFormTags: true },
    [disabled],
  );
  useHotkeys(
    'ctrl+b, meta+b',
    (e) => {
      e.preventDefault();
      fillBaseline();
    },
    { enableOnFormTags: true },
    [fillBaseline],
  );
  useHotkeys(
    'esc',
    () => {
      if (rejectOpen) {
        setRejectOpen(false);
        return;
      }
      cancelEdit();
    },
    { enableOnFormTags: true },
    [cancelEdit, rejectOpen],
  );

  const baselineEntries = useMemo(
    () =>
      textAttrs
        .map((attr) => ({ attr, value: baselineTextValues[attr.value] ?? '' }))
        .filter((item) => item.value.trim()),
    [baselineTextValues, textAttrs],
  );

  const sampleInfo = routeSample?.data;
  const createdAtText = useMemo(() => {
    const raw = sampleInfo?.created_at;
    return raw ? String(raw).slice(0, 19).replace('T', ' ') : '-';
  }, [sampleInfo?.created_at]);

  const stateText = useMemo(() => {
    if (sampleState === SampleState.DONE) {
      return t('textStateDone');
    }
    if (sampleState === SampleState.SKIPPED) {
      return t('textStateSkipped');
    }
    return t('textStateNew');
  }, [sampleState, t]);

  const prettyBaseline = useCallback((value: string) => {
    try {
      return JSON.stringify(JSON.parse(value), null, 2);
    } catch {
      return value;
    }
  }, []);

  return (
    <Layout>
      <Toolbar>
        <PositionText>
          {sampleIndex >= 0 ? t('textWorkbenchPosition', { current: sampleIndex + 1, total: totalCount }) : ''}
        </PositionText>
        <div>{toolbarRight}</div>
      </Toolbar>
      <Body>
        {sidebar}
        <CenterColumn>
          <CenterScroll>
            {loading ? (
              <div style={{ textAlign: 'center', paddingTop: 120 }}>
                <Spin />
              </div>
            ) : !text ? (
              <Empty description={t('textContentEmpty')} style={{ marginTop: 120 }} />
            ) : (
              <>
                <QueryBubble>
                  <div className="qb-avatar">
                    <UserOutlined />
                  </div>
                  <div className="qb-content">
                    <div className="qb-label">{t('textUserQuery')}</div>
                    <div className="qb-text">{text}</div>
                  </div>
                </QueryBubble>
                <SectionHeader>
                  <span className="sh-title">{t('textAnnotateResult')}</span>
                  <Button size="small" onClick={fillBaseline} disabled={disabled || !baselineEntries.length}>
                    {t('textFillBaseline')}
                  </Button>
                </SectionHeader>
                {textAttrs.map((attr) => {
                  const isToolCall = toolCallAttrsRef.current.has(attr.value);
                  const mode = editorModes[attr.value] ?? (isToolCall ? 'visual' : 'json');
                  const currentValue = textValues[attr.value] ?? '';
                  return (
                    <EditorCard key={attr.value}>
                      <div className="ec-header">
                        <span className="ec-title">{attr.key}</span>
                        <div className="ec-actions">
                          {isToolCall && (
                            <>
                              <ModeButton
                                $active={mode === 'visual'}
                                onClick={() => setEditorMode(attr.value, 'visual')}
                              >
                                {t('textVisualEdit')}
                              </ModeButton>
                              <ModeButton $active={mode === 'json'} onClick={() => setEditorMode(attr.value, 'json')}>
                                {t('textJsonEdit')}
                              </ModeButton>
                              {mode === 'json' && (
                                <Button size="small" type="text" onClick={() => formatJson(attr.value)}>
                                  {t('textFormatJson')}
                                </Button>
                              )}
                            </>
                          )}
                        </div>
                      </div>
                      {isToolCall && mode === 'visual' ? (
                        parseToolCall(currentValue) ? (
                          <ToolCallVisualEditor
                            value={currentValue}
                            disabled={disabled}
                            onChange={(next) => {
                              updateTextValue(attr.value, next);
                              setJsonErrors((prev) => ({ ...prev, [attr.value]: false }));
                            }}
                          />
                        ) : (
                          <div className="ec-error">{t('textJsonParseFailed')}</div>
                        )
                      ) : (
                        <textarea
                          className={`ec-json ${jsonErrors[attr.value] ? 'has-error' : ''} ${isToolCall ? '' : 'plain'}`}
                          value={currentValue}
                          disabled={disabled}
                          rows={isToolCall ? 8 : 4}
                          onChange={(e) =>
                            isToolCall
                              ? handleJsonChange(attr.value, e.target.value)
                              : updateTextValue(attr.value, e.target.value)
                          }
                        />
                      )}
                      {isToolCall && jsonErrors[attr.value] && <div className="ec-error">{t('textJsonInvalid')}</div>}
                    </EditorCard>
                  );
                })}
              </>
            )}
          </CenterScroll>
          <BottomBar>
            <div className="bb-left">
              <Button onClick={handleSaveDraft} disabled={disabled}>
                {t('textSaveDraft')}
              </Button>
              {sampleState === SampleState.SKIPPED ? (
                <Button onClick={() => textWorkbenchActions.current?.cancelSkip()} disabled={disabled}>
                  {t('cancelSkip')}
                </Button>
              ) : (
                <Button onClick={() => textWorkbenchActions.current?.skip()} disabled={disabled}>
                  {t('skip')}
                </Button>
              )}
            </div>
            <div className="bb-right">
              <span className="bb-hint">{t('textApproveHint')}</span>
              <Button danger onClick={() => setRejectOpen(true)} disabled={disabled}>
                {t('textReject')}
              </Button>
              <ApproveButton onClick={handleApprove} disabled={disabled || hasJsonError}>
                {t('textApprove')}
              </ApproveButton>
            </div>
          </BottomBar>
        </CenterColumn>
        <RightPanelWide>
          {rejectedReason && (
            <RejectBanner>
              {t('textRejectedBadge')}：{rejectedReason}
            </RejectBanner>
          )}
          {tagAttrs.map((attr) => (
            <div className="panel-module" key={attr.value}>
              <p className="panel-title">{attr.key}</p>
              <p className="panel-desc">
                {attr.multi ? t('textClassificationMultiOn') : t('textClassificationMultiOff')}
              </p>
              <div className="label-list">
                {(attr.options ?? []).map((option) => (
                  <LabelChip
                    key={option.value}
                    $color={option.color || PRIMARY_COLOR}
                    $active={(tagValues[attr.value] ?? []).includes(option.value)}
                    onClick={() => toggleTagValue(attr, option.value)}
                  >
                    {option.value}
                  </LabelChip>
                ))}
              </div>
            </div>
          ))}
          <div className="panel-module">
            <p className="panel-title">{t('textBaselineAnswer')}</p>
            {baselineEntries.length ? (
              baselineEntries.map(({ attr, value }) => (
                <div className="baseline-item" key={attr.value}>
                  <div className="baseline-attr">
                    <span>{attr.key}</span>
                    <span className="baseline-copy" onClick={() => copyText(value)}>
                      <CopyOutlined />
                      {t('copy')}
                    </span>
                  </div>
                  <pre className="baseline-code">{prettyBaseline(value)}</pre>
                </div>
              ))
            ) : (
              <div className="baseline-empty">{t('textNoBaseline')}</div>
            )}
          </div>
          <div className="panel-module">
            <p className="panel-title">{t('textAnnotationInfo')}</p>
            <div className="info-row">
              <span className="info-label">{t('textSampleIdLabel')}</span>
              <span>{sampleInfo?.inner_id ?? sampleId}</span>
            </div>
            <div className="info-row">
              <span className="info-label">{t('textCreatedAtLabel')}</span>
              <span>{createdAtText}</span>
            </div>
            <div className="info-row">
              <span className="info-label">{t('textSampleStateLabel')}</span>
              <span>{rejectedReason && sampleState !== SampleState.DONE ? t('textRejectedBadge') : stateText}</span>
            </div>
          </div>
          <div className="panel-module">
            <p className="panel-title">{t('textShortcuts')}</p>
            <div className="shortcut-row">
              <span>{t('textShortcutPrevNext')}</span>
              <span className="shortcut-keys">J / K</span>
            </div>
            <div className="shortcut-row">
              <span>{t('textShortcutApprove')}</span>
              <span className="shortcut-keys">Ctrl + Enter</span>
            </div>
            <div className="shortcut-row">
              <span>{t('textShortcutReject')}</span>
              <span className="shortcut-keys">Ctrl + D</span>
            </div>
            <div className="shortcut-row">
              <span>{t('textShortcutFillBaseline')}</span>
              <span className="shortcut-keys">Ctrl + B</span>
            </div>
            <div className="shortcut-row">
              <span>{t('textShortcutSaveDraft')}</span>
              <span className="shortcut-keys">Ctrl + S</span>
            </div>
            <div className="shortcut-row">
              <span>{t('textShortcutCancel')}</span>
              <span className="shortcut-keys">Esc</span>
            </div>
          </div>
        </RightPanelWide>
      </Body>
      <Modal
        title={t('textRejectTitle')}
        open={rejectOpen}
        onOk={handleRejectSubmit}
        onCancel={() => setRejectOpen(false)}
        okText={t('textReject')}
        cancelText={t('cancel')}
        okButtonProps={{ danger: true }}
        destroyOnClose
      >
        <Input.TextArea
          rows={3}
          value={rejectReasonInput}
          onChange={(e) => setRejectReasonInput(e.target.value)}
          placeholder={String(t('textRejectPlaceholder'))}
        />
      </Modal>
    </Layout>
  );
});

export default TextAnnotator;
