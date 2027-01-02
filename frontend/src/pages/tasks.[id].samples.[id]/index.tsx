import { useState, createRef, useMemo, useCallback, useRef, useLayoutEffect, useEffect } from 'react';
import _ from 'lodash-es';
import { Empty, Spin, message } from 'antd';
import { Annotator } from '@labelu/video-annotator-react';
import type { AudioAndVideoAnnotatorRef } from '@labelu/audio-annotator-react';
import { Annotator as AudioAnnotator } from '@labelu/audio-annotator-react';
import { useSearchParams, useParams, useRouteLoaderData } from 'react-router-dom';
import { Bridge } from 'iframe-message-bridge';
import type { ImageAnnotatorProps, AnnotatorRef as ImageAnnotatorRef } from '@labelu/image-annotator-react';
import { Annotator as ImageAnnotator } from '@labelu/image-annotator-react';
import { useIsFetching, useIsMutating } from '@tanstack/react-query';
import { FlexLayout } from '@labelu/components-react';
import type { ToolName } from '@labelu/image';
import type { ILabel } from '@labelu/interface';
import { useTranslation } from '@labelu/i18n';

import {
  MediaType,
  SampleState,
  type InteractiveAutoLabelResultItem,
  type InteractiveToolName,
  type SampleResponse,
} from '@/api/types';
import { useScrollFetch } from '@/hooks/useScrollFetch';
import type { getSample } from '@/api/services/samples';
import { getSamples } from '@/api/services/samples';
import { convertAudioAndVideoConfig } from '@/utils/convertAudioAndVideoConfig';
import { convertAudioAndVideoSample, convertMediaAnnotations } from '@/utils/convertAudioAndVideoSample';
import type { TaskLoaderResult } from '@/loaders/task.loader';
import { convertImageConfig } from '@/utils/convertImageConfig';
import { convertImageAnnotations, convertImageSample } from '@/utils/convertImageSample';
import { TOOL_NAME } from '@/constants/toolName';
import useMe from '@/hooks/useMe';
import { loadAiSettings, saveAiSettings, type AiAutoLabelSettings } from '@/utils/aiSettings';

import SlideLoader from './components/slideLoader';
import AnnotationRightCorner from './components/annotationRightCorner';
import SmartSelectOverlay, { type SmartSelectLabelOption } from './components/smartSelectOverlay';
import AnnotationContext from './annotation.context';
import { LoadingWrapper, Wrapper } from './style';
import useSampleWs from '../../hooks/useSampleWs';

type AllToolName = ToolName | 'segment' | 'frame' | 'tag' | 'text';

export const imageAnnotationRef = createRef<ImageAnnotatorRef>();
export const videoAnnotationRef = createRef<AudioAndVideoAnnotatorRef>();
export const audioAnnotationRef = createRef<AudioAndVideoAnnotatorRef>();

const PREVIEW_OFFSET_TOP = 102;
const OFFSET_TOP = 158;

function normalizeSnapshotValue(val: any): any {
  if (typeof val === 'number') {
    return Math.round(val * 100) / 100;
  }
  if (Array.isArray(val)) {
    return val.map(normalizeSnapshotValue);
  }
  if (val && typeof val === 'object') {
    const out: Record<string, any> = {};
    for (const k of Object.keys(val).sort()) {
      if (k === 'visible' || k === 'tool' || k === 'valid' || k === 'type') {
        continue;
      }
      const v = val[k];
      if (v === undefined || v === null) {
        continue;
      }
      if (k === 'attributes' && typeof v === 'object' && !Array.isArray(v) && Object.keys(v).length === 0) {
        continue;
      }
      out[k] = normalizeSnapshotValue(v);
    }
    return out;
  }
  return val;
}

function serializeAnnotationsSnapshot(annotations: Record<string, any> | undefined): string {
  if (!annotations || typeof annotations !== 'object') {
    return '{}';
  }

  const normalized: Record<string, any[]> = {};
  const keys = Object.keys(annotations).sort();
  for (const key of keys) {
    const items = annotations[key];
    if (!Array.isArray(items) || items.length === 0) {
      continue;
    }

    normalized[key] = items
      .map((item) => normalizeSnapshotValue(item))
      .sort((a, b) => String(a?.id ?? '').localeCompare(String(b?.id ?? '')));
  }

  try {
    return JSON.stringify(normalized);
  } catch {
    return '{}';
  }
}

const AnnotationPage = () => {
  const routeParams = useParams();
  const { task } = useRouteLoaderData('task') as TaskLoaderResult;
  const sample = (useRouteLoaderData('annotation') as any).sample as Awaited<ReturnType<typeof getSample>>;
  const preAnnotation = (useRouteLoaderData('annotation') as any).preAnnotation;
  const { t } = useTranslation();
  const [appliedAutoLabel, setAppliedAutoLabel] = useState<{
    sampleId: number;
    preAnnotationId?: number;
  } | null>(null);
  const [committedSampleId, setCommittedSampleId] = useState<number | null>(null);
  const [isDirty, setIsDirty] = useState(false);
  const [aiSettings, setAiSettings] = useState<AiAutoLabelSettings>(() => loadAiSettings());
  const [smartSelectActive, setSmartSelectActive] = useState(false);
  const [imageEngine, setImageEngine] = useState<any>(null);
  const baselineSnapshotRef = useRef<string | null>(null);
  const isHydratedRef = useRef<boolean>(false);
  const isAutoLabelAppliedRef = useRef<boolean>(false);
  const dirtyCheckTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const imageEngineCleanupRef = useRef<(() => void) | null>(null);
  const baselineRafRef = useRef<number | null>(null);

  const handleChangeAiSettings = useCallback((partial: Partial<AiAutoLabelSettings>) => {
    setAiSettings((prev) => saveAiSettings({ ...prev, ...partial }));
  }, []);

  const cancelPendingBaselineRaf = useCallback(() => {
    if (baselineRafRef.current !== null) {
      cancelAnimationFrame(baselineRafRef.current);
      baselineRafRef.current = null;
    }
  }, []);

  const readCurrentAnnotationsSnapshot = useCallback(() => {
    if (task?.media_type === MediaType.IMAGE) {
      return serializeAnnotationsSnapshot(imageAnnotationRef.current?.getAnnotations());
    }
    if (task?.media_type === MediaType.VIDEO) {
      return serializeAnnotationsSnapshot(videoAnnotationRef.current?.getAnnotations());
    }
    if (task?.media_type === MediaType.AUDIO) {
      return serializeAnnotationsSnapshot(audioAnnotationRef.current?.getAnnotations());
    }
    return '{}';
  }, [task?.media_type]);

  const scheduleDirtyCheck = useCallback(() => {
    if (!isHydratedRef.current || baselineSnapshotRef.current === null) {
      return;
    }

    if (dirtyCheckTimerRef.current) {
      clearTimeout(dirtyCheckTimerRef.current);
    }

    dirtyCheckTimerRef.current = setTimeout(() => {
      if (!isHydratedRef.current || baselineSnapshotRef.current === null) {
        return;
      }
      const currentSnapshot = readCurrentAnnotationsSnapshot();
      setIsDirty(currentSnapshot !== baselineSnapshotRef.current);
    }, 150);
  }, [readCurrentAnnotationsSnapshot]);

  const captureHydratedBaseline = useCallback(() => {
    cancelPendingBaselineRaf();
    baselineRafRef.current = requestAnimationFrame(() => {
      baselineRafRef.current = requestAnimationFrame(() => {
        baselineRafRef.current = null;
        if (isAutoLabelAppliedRef.current) {
          isHydratedRef.current = true;
          setIsDirty(true);
          return;
        }
        baselineSnapshotRef.current = readCurrentAnnotationsSnapshot();
        isHydratedRef.current = true;
        setIsDirty(false);
      });
    });
  }, [cancelPendingBaselineRaf, readCurrentAnnotationsSnapshot]);

  const handleImageLoad = useCallback(
    (engine: any) => {
      setImageEngine(engine ?? null);

      if (imageEngineCleanupRef.current) {
        imageEngineCleanupRef.current();
        imageEngineCleanupRef.current = null;
      }

      if (engine && typeof engine.on === 'function' && typeof engine.off === 'function') {
        const events = ['add', 'change', 'delete', 'attributesChange', 'relatedRelationDelete'];
        events.forEach((evt) => engine.on(evt, scheduleDirtyCheck));
        imageEngineCleanupRef.current = () => {
          events.forEach((evt) => engine.off(evt, scheduleDirtyCheck));
        };
      }

      captureHydratedBaseline();
    },
    [captureHydratedBaseline, scheduleDirtyCheck],
  );

  useEffect(() => {
    return () => {
      cancelPendingBaselineRaf();
      if (imageEngineCleanupRef.current) {
        imageEngineCleanupRef.current();
        imageEngineCleanupRef.current = null;
      }
    };
  }, [cancelPendingBaselineRaf]);

  useEffect(() => {
    setAppliedAutoLabel((prev) => (prev && prev.sampleId === sample?.data?.id ? prev : null));
    setCommittedSampleId((prev) => (prev === sample?.data?.id ? prev : null));
    isAutoLabelAppliedRef.current = false;
    isHydratedRef.current = false;
    baselineSnapshotRef.current = null;
    setIsDirty(false);
  }, [sample?.data?.id]);

  const handleAutoLabelSuccess = useCallback((targetSampleId: number, preAnnotationId?: number) => {
    isAutoLabelAppliedRef.current = true;
    setAppliedAutoLabel({ sampleId: targetSampleId, preAnnotationId });
    setCommittedSampleId((prev) => (prev === targetSampleId ? null : prev));
    setIsDirty(true);
  }, []);

  const handleSampleSaved = useCallback(
    (savedSampleId: number) => {
      isAutoLabelAppliedRef.current = false;
      setAppliedAutoLabel((prev) => (prev?.sampleId === savedSampleId ? null : prev));
      setCommittedSampleId(savedSampleId);
      baselineSnapshotRef.current = readCurrentAnnotationsSnapshot();
      isHydratedRef.current = true;
      setIsDirty(false);
    },
    [readCurrentAnnotationsSnapshot],
  );

  const activePreAnnotation = useMemo(() => {
    const list = preAnnotation?.data;
    if (!Array.isArray(list) || list.length === 0) {
      return undefined;
    }

    if (
      appliedAutoLabel &&
      appliedAutoLabel.sampleId === sample?.data?.id &&
      appliedAutoLabel.preAnnotationId
    ) {
      const matched = list.find((item: any) => item.id === appliedAutoLabel.preAnnotationId);
      if (matched) {
        return matched;
      }
    }

    return _.last(list);
  }, [appliedAutoLabel, preAnnotation, sample?.data?.id]);

  const preAnnotationConfig = useMemo(() => {
    const result: Partial<Record<AllToolName, any>> = {};

    if (activePreAnnotation) {
      const preAnnotationResult = JSON.parse(_.get(activePreAnnotation, 'data', 'null'));

      if (!preAnnotationResult) {
        return {};
      }

      const config = preAnnotationResult.config;

      if (!config) {
        return {};
      }

      Object.keys(preAnnotationResult.config).forEach((key) => {
        let toolName = key.replace(/Tool$/, '') as AllToolName;

        if (key.includes('audio') || key.includes('video')) {
          // audioSegmentTool => segment
          toolName = toolName.replace(/audio|video/, '').toLowerCase() as AllToolName;
        }

        result[toolName] = preAnnotationResult.config[key as keyof typeof config];
      });
    }

    return result;
  }, [activePreAnnotation]);
  const preAnnotations = useMemo(() => {
    if (!activePreAnnotation) {
      return {};
    }

    const preAnnotationResult = JSON.parse(_.get(activePreAnnotation, 'data', 'null'));
    let _annotations = _.get(preAnnotationResult, 'annotations', {});
    const preAnnotationFile = (_.get(activePreAnnotation, 'file', {}) ?? {}) as {
      filename?: string;
    };
    // 兼容json预标注
    if (preAnnotationFile.filename?.endsWith('.json')) {
      _annotations = _.chain(preAnnotationResult)
        .get('result.annotations')
        .map((item) => {
          return [
            item.toolName,
            {
              toolName: item.toolName,
              result: item.result,
            },
          ];
        })
        .fromPairs()
        .value();
    }

    if (task?.media_type === MediaType.IMAGE) {
      return convertImageAnnotations(_annotations);
    } else if (task?.media_type === MediaType.VIDEO || task?.media_type === MediaType.AUDIO) {
      return convertMediaAnnotations(task.media_type, _annotations);
    }

    return {};
  }, [activePreAnnotation, task?.media_type]);

  const [searchParams] = useSearchParams();
  const taskConfig = _.get(task, 'config');
  const isFetching = useIsFetching();
  const isMutating = useIsMutating();
  const me = useMe();
  const [currentSampleConns, taskConns, wsStatus] = useSampleWs();
  const isLockedByOther = Boolean(
    me.data && currentSampleConns?.[0] && currentSampleConns[0].user_id !== me.data.id,
  );

  // TODO： labelu/image中的错误定义
  const onError = useCallback(
    (err: any) => {
      const value = err.value;

      if (err.type === 'rotate') {
        message.error(t('cannotRotateWhenAnnotationExist'));
      }

      if (err.type === 'minPointAmount') {
        message.error(`${t('minPointAmountCannotSmallThan')} ${value}`);
      }

      if (err.type === 'maxPointAmount') {
        message.error(`${t('maxPointAmountCannotExceed')} ${value}`);
      }

      if (err.type === 'minWidth') {
        message.error(`${t('minWidthCannotSmallThan')}${value}`);
      }

      if (err.type === 'minHeight') {
        message.error(`${t('minHeightCannotSmallThan')} ${value}`);
      }
    },
    [t],
  );

  // 默认加载数量常量
  const PAGE_SIZE = 40;
  // 滚动加载
  const [totalCount, setTotalCount] = useState<number>(0);
  const [serverPage, setServerPage] = useState<number>(1);
  const currentPage = useRef<number>(
    sample?.data?.inner_id ? Math.max(1, Math.floor((sample.data.inner_id - 1) / PAGE_SIZE) + 1) : 1,
  );

  const fetchSamples = useCallback(async () => {
    if (!routeParams.taskId) {
      return Promise.resolve([]);
    }

    const { data, meta_data } = await getSamples({
      task_id: +routeParams.taskId!,
      page: currentPage.current,
      size: PAGE_SIZE,
    });

    currentPage.current += 1;
    setTotalCount(meta_data?.total ?? 0);
    setServerPage(meta_data?.page ?? 1);
    return data;
  }, [routeParams.taskId]);
  const [samples = [] as SampleResponse[], loading, setSamples, svc] = useScrollFetch(
    fetchSamples,
    () =>
      document.querySelector('.labelu-image__sidebar div') ||
      document.querySelector('.labelu-audio__sidebar div') ||
      document.querySelector('.labelu-video__sidebar div'),
    {
      isEnd: () => totalCount === samples.length || serverPage === Math.ceil(totalCount / PAGE_SIZE),
    },
  );

  const leftSiderContent = useMemo(() => <SlideLoader />, []);

  const topActionContent = (
    <AnnotationRightCorner
      totalSize={totalCount}
      fetchNext={svc}
      isLastPage={serverPage >= Math.ceil(totalCount / PAGE_SIZE)}
      noSave={!!searchParams.get('noSave')}
    />
  );

  const preAnnotationMeta = useMemo(() => {
    if (!activePreAnnotation) {
      return null;
    }

    try {
      const parsed = JSON.parse(_.get(activePreAnnotation, 'data', 'null'));
      return parsed?.meta ?? null;
    } catch {
      return null;
    }
  }, [activePreAnnotation]);

  const isAutoLabelAppliedForCurrentSample = Boolean(
    appliedAutoLabel &&
      appliedAutoLabel.sampleId === sample?.data?.id &&
      (!appliedAutoLabel.preAnnotationId || activePreAnnotation?.id === appliedAutoLabel.preAnnotationId),
  );
  const effectivePreAnnotations =
    sample.data.state === SampleState.NEW || isAutoLabelAppliedForCurrentSample ? preAnnotations : undefined;

  const hasVisiblePreAnnotations = useMemo(() => {
    if (!effectivePreAnnotations || typeof effectivePreAnnotations !== 'object') {
      return false;
    }

    return Object.values(effectivePreAnnotations).some((items) => Array.isArray(items) && items.length > 0);
  }, [effectivePreAnnotations]);

  const preAnnotationBadge = useMemo<'ai' | 'file' | null>(() => {
    if (!hasVisiblePreAnnotations || committedSampleId === sample?.data?.id) {
      return null;
    }

    return preAnnotationMeta?.source_type === 'ai_generated' ? 'ai' : 'file';
  }, [committedSampleId, hasVisiblePreAnnotations, preAnnotationMeta?.source_type, sample?.data?.id]);

  const preAnnotationModel = preAnnotationMeta?.model ? String(preAnnotationMeta.model) : null;

  const { smartSelectTools, smartSelectLabelsByTool } = useMemo(() => {
    const tools: InteractiveToolName[] = [];
    const labelsByTool: Partial<Record<InteractiveToolName, SmartSelectLabelOption[]>> = {};

    if (task?.media_type !== MediaType.IMAGE || !taskConfig?.tools) {
      return { smartSelectTools: tools, smartSelectLabelsByTool: labelsByTool };
    }

    const commonLabels = (taskConfig.attributes ?? []).map((attr: any) => ({
      label: attr.key || attr.value,
      value: attr.value || attr.key,
      color: attr.color,
    }));

    const order: InteractiveToolName[] = ['polygonTool', 'rectTool'];
    for (const toolName of order) {
      const toolCfg = taskConfig.tools.find((item: any) => item.tool === toolName);
      if (!toolCfg) {
        continue;
      }
      const specificLabels = (toolCfg.config?.attributes ?? []).map((attr: any) => ({
        label: attr.key || attr.value,
        value: attr.value || attr.key,
        color: attr.color,
      }));
      const merged = [...commonLabels, ...specificLabels].filter((item) => item.value);
      tools.push(toolName);
      labelsByTool[toolName] = merged;
    }

    return { smartSelectTools: tools, smartSelectLabelsByTool: labelsByTool };
  }, [task?.media_type, taskConfig?.attributes, taskConfig?.tools]);

  const canUseSmartSelect =
    task?.media_type === MediaType.IMAGE &&
    smartSelectTools.length > 0 &&
    sample?.data?.state !== SampleState.SKIPPED;

  const handleToggleSmartSelect = useCallback(() => {
    setSmartSelectActive((prev) => !prev);
  }, []);

  useEffect(() => {
    if (!canUseSmartSelect || isLockedByOther) {
      setSmartSelectActive(false);
    }
  }, [canUseSmartSelect, isLockedByOther]);

  const handleAcceptSmartSelect = useCallback(
    (items: InteractiveAutoLabelResultItem[], requestedTool: InteractiveToolName, chosenLabel: string) => {
      const engine = imageAnnotationRef.current?.getEngine() ?? imageEngine;
      if (!engine || typeof engine.loadData !== 'function') {
        return;
      }

      const existing = imageAnnotationRef.current?.getAnnotations() ?? {};
      let maxOrder = 0;
      Object.values(existing).forEach((arr) => {
        if (Array.isArray(arr)) {
          arr.forEach((ann: any) => {
            if (typeof ann?.order === 'number' && ann.order > maxOrder) {
              maxOrder = ann.order;
            }
          });
        }
      });

      const grouped: Record<string, any[]> = {};
      items.forEach((item) => {
        const effectiveTool =
          item.toolName === 'polygonTool' || item.toolName === 'rectTool'
            ? item.toolName
            : requestedTool;
        const sdkTool = effectiveTool === 'polygonTool' ? 'polygon' : 'rect';
        maxOrder += 1;
        const labelValue = chosenLabel || item.label || smartSelectLabelsByTool[effectiveTool]?.[0]?.value || '';

        if (sdkTool === 'polygon' && Array.isArray(item.result?.points) && item.result.points.length >= 3) {
          grouped.polygon = grouped.polygon ?? [];
          grouped.polygon.push({
            id: item.id,
            order: maxOrder,
            label: labelValue,
            visible: true,
            type: item.result.type ?? 'line',
            points: item.result.points,
          });
        } else if (
          sdkTool === 'rect' &&
          typeof item.result?.x === 'number' &&
          typeof item.result?.y === 'number' &&
          typeof item.result?.width === 'number' &&
          typeof item.result?.height === 'number'
        ) {
          grouped.rect = grouped.rect ?? [];
          grouped.rect.push({
            id: item.id,
            order: maxOrder,
            label: labelValue,
            visible: true,
            x: item.result.x,
            y: item.result.y,
            width: item.result.width,
            height: item.result.height,
          });
        }
      });

      Object.entries(grouped).forEach(([sdkTool, entries]) => {
        if (entries.length > 0) {
          engine.loadData(sdkTool, entries);
        }
      });

      if (typeof engine.emit === 'function') {
        engine.emit('change');
      }
      scheduleDirtyCheck();
    },
    [imageEngine, scheduleDirtyCheck, smartSelectLabelsByTool],
  );

  const annotationContextValue = useMemo(() => {
    return {
      samples,
      setSamples,
      taskConnections: taskConns,
      task,
      currentEditingUser: currentSampleConns[0],
      wsStatus,
      isDirty,
      preAnnotationBadge,
      preAnnotationModel,
      aiSettings,
      onChangeAiSettings: handleChangeAiSettings,
      smartSelectActive,
      canUseSmartSelect,
      onToggleSmartSelect: handleToggleSmartSelect,
      onAutoLabelSuccess: handleAutoLabelSuccess,
      onSampleSaved: handleSampleSaved,
      isEnd: totalCount === samples.length,
    };
  }, [
    aiSettings,
    canUseSmartSelect,
    currentSampleConns,
    handleAutoLabelSuccess,
    handleChangeAiSettings,
    handleSampleSaved,
    handleToggleSmartSelect,
    isDirty,
    preAnnotationBadge,
    preAnnotationModel,
    samples,
    setSamples,
    smartSelectActive,
    task,
    taskConns,
    totalCount,
    wsStatus,
  ]);

  let content = null;

  const editorConfig = useMemo(() => {
    if (task?.media_type === MediaType.VIDEO || task?.media_type === MediaType.AUDIO) {
      return convertAudioAndVideoConfig(taskConfig);
    }

    return convertImageConfig(taskConfig);
  }, [task?.media_type, taskConfig]);

  const editingSample = useMemo(() => {
    if (task?.media_type === MediaType.IMAGE) {
      return convertImageSample(sample?.data);
    } else if (task?.media_type === MediaType.VIDEO || task?.media_type === MediaType.AUDIO) {
      return convertAudioAndVideoSample(sample?.data, task.media_type);
    }
  }, [sample?.data, task?.media_type]);

  const renderSidebar = useMemo(() => {
    return () => leftSiderContent;
  }, [leftSiderContent]);

  // =================== preview config ===================
  const [configFromParent, setConfigFromParent] = useState<any>();
  useLayoutEffect(() => {
    const bridge = new Bridge(window.parent);

    bridge.on('preview', (data) => {
      setConfigFromParent(data);
    });

    bridge.post('ready').catch(() => {});

    return () => bridge.destroy();
  }, []);

  const isLoading = useMemo(() => loading || isFetching > 0 || isMutating > 0, [loading, isFetching, isMutating]);

  const config = useMemo(() => {
    return configFromParent || editorConfig;
  }, [configFromParent, editorConfig]);

  useEffect(() => {
    if (isLockedByOther) {
      message.destroy();
      message.error(t('currentSampleIsAnnotating'));
    }
  }, [isLockedByOther, t]);

  const requestEdit = useCallback<NonNullable<ImageAnnotatorProps['requestEdit']>>(
    (editType, { toolName, label }) => {
      if (!toolName) {
        return false;
      }

      const toolConfig = config[toolName];
      const toolNameKey =
        (toolName.includes('frame') || toolName.includes('segment')
          ? task!.media_type?.toLowerCase() + _.upperFirst(toolName)
          : toolName) + 'Tool';

      if (editType === 'create' && !toolConfig?.labels?.find((item: ILabel) => item.value === label)) {
        message.destroy();
        message.error(`${t('currentTool')}【${TOOL_NAME[toolNameKey]}】${t('doesntInclude')}【${label}】`);

        return false;
      }

      if (editType === 'update' && !config[toolName]) {
        message.destroy();
        message.error(`${t('currentConfigDoesntInclude')}【${TOOL_NAME[toolNameKey]}】`);
        return false;
      }

      return true;
    },
    [config, task, t],
  );

  const [currentTool, setCurrentTool] = useState<any>();
  const [labelMapping, setLabelMapping] = useState<Record<any, string>>();

  const handleLabelChange = useCallback((toolName: any, label: ILabel) => {
    if (!label) {
      return;
    }

    // 缓存当前标签
    setLabelMapping((prev) => {
      return {
        ...prev,
        [toolName]: label.value,
      };
    });
  }, []);

  const handleToolChange = useCallback((toolName: any) => {
    setCurrentTool(toolName);
  }, []);

  const currentLabel = useMemo(() => {
    return labelMapping?.[currentTool];
  }, [currentTool, labelMapping]);

  const disabled = isLockedByOther;
  const noSave = !!searchParams.get('noSave');

  // For IMAGE, baseline is anchored in handleImageLoad after backgroundImageLoaded + engine hydration.
  // For AUDIO/VIDEO, MediaAnnotatorWrapper hydrates synchronously from props so double-RAF captures clean baseline.
  useEffect(() => {
    if (isAutoLabelAppliedForCurrentSample) {
      return;
    }

    if (task?.media_type === MediaType.IMAGE) {
      isHydratedRef.current = false;
      baselineSnapshotRef.current = null;
      setIsDirty(false);
      return;
    }

    isHydratedRef.current = false;
    baselineSnapshotRef.current = null;
    setIsDirty(false);
    captureHydratedBaseline();

    return () => cancelPendingBaselineRaf();
  }, [
    cancelPendingBaselineRaf,
    captureHydratedBaseline,
    editingSample,
    effectivePreAnnotations,
    isAutoLabelAppliedForCurrentSample,
    sample?.data?.id,
    task?.media_type,
  ]);

  // Track edits across canvas, timeline, and portaled attribute/global inputs (only after hydration)
  useEffect(() => {
    if (noSave || disabled || sample?.data?.state === SampleState.SKIPPED) {
      return;
    }

    document.addEventListener('pointerup', scheduleDirtyCheck, true);
    document.addEventListener('keyup', scheduleDirtyCheck, true);
    document.addEventListener('input', scheduleDirtyCheck, true);
    document.addEventListener('change', scheduleDirtyCheck, true);
    document.addEventListener('click', scheduleDirtyCheck, true);

    return () => {
      document.removeEventListener('pointerup', scheduleDirtyCheck, true);
      document.removeEventListener('keyup', scheduleDirtyCheck, true);
      document.removeEventListener('input', scheduleDirtyCheck, true);
      document.removeEventListener('change', scheduleDirtyCheck, true);
      document.removeEventListener('click', scheduleDirtyCheck, true);
      if (dirtyCheckTimerRef.current) {
        clearTimeout(dirtyCheckTimerRef.current);
        dirtyCheckTimerRef.current = null;
      }
    };
  }, [disabled, noSave, sample?.data?.state, scheduleDirtyCheck]);

  // Warn before closing/reloading tab with unsaved changes
  useEffect(() => {
    if (!isDirty || noSave || disabled || sample?.data?.state === SampleState.SKIPPED) {
      return;
    }

    const handleBeforeUnload = (e: BeforeUnloadEvent) => {
      e.preventDefault();
      e.returnValue = '';
    };

    window.addEventListener('beforeunload', handleBeforeUnload);
    return () => window.removeEventListener('beforeunload', handleBeforeUnload);
  }, [disabled, isDirty, noSave, sample?.data?.state]);

  if (task?.media_type === MediaType.IMAGE) {
    content = (
      <ImageAnnotator
        renderSidebar={renderSidebar}
        toolbarRight={topActionContent}
        ref={imageAnnotationRef}
        onError={onError}
        onLoad={handleImageLoad}
        // windows platform pixel issue
        offsetTop={configFromParent ? PREVIEW_OFFSET_TOP : OFFSET_TOP}
        editingSample={editingSample}
        config={config}
        disabled={disabled}
        requestEdit={requestEdit}
        onLabelChange={handleLabelChange}
        onToolChange={handleToolChange}
        selectedTool={disabled ? undefined : currentTool}
        selectedLabel={disabled ? undefined : currentLabel}
        preAnnotationLabels={preAnnotationConfig}
        preAnnotations={effectivePreAnnotations}
      />
    );
  } else if (task?.media_type === MediaType.VIDEO) {
    content = (
      <Annotator
        primaryColor="#0d53de"
        ref={videoAnnotationRef}
        offsetTop={configFromParent ? PREVIEW_OFFSET_TOP : OFFSET_TOP}
        editingSample={editingSample}
        config={config}
        toolbarRight={topActionContent}
        renderSidebar={renderSidebar}
        disabled={disabled}
        requestEdit={requestEdit}
        onLabelChange={handleLabelChange}
        onToolChange={handleToolChange}
        selectedTool={disabled ? undefined : currentTool}
        selectedLabel={disabled ? undefined : currentLabel}
        preAnnotationLabels={preAnnotationConfig}
        preAnnotations={effectivePreAnnotations}
      />
    );
  } else if (task?.media_type === MediaType.AUDIO) {
    content = (
      <AudioAnnotator
        primaryColor="#0d53de"
        ref={audioAnnotationRef}
        offsetTop={configFromParent ? PREVIEW_OFFSET_TOP : OFFSET_TOP}
        editingSample={editingSample}
        config={config}
        disabled={disabled}
        toolbarRight={topActionContent}
        renderSidebar={renderSidebar}
        requestEdit={requestEdit}
        onLabelChange={handleLabelChange}
        onToolChange={handleToolChange}
        selectedTool={disabled ? undefined : currentTool}
        selectedLabel={disabled ? undefined : currentLabel}
        preAnnotationLabels={preAnnotationConfig}
        preAnnotations={effectivePreAnnotations}
      />
    );
  }

  if (_.isEmpty(sample.data.file)) {
    return (
      <FlexLayout.Content items="center" justify="center" flex>
        <Empty description={t('noSample')} />
      </FlexLayout.Content>
    );
  }

  if (_.isEmpty(taskConfig?.tools) && _.isEmpty(configFromParent)) {
    return (
      <FlexLayout.Content items="center" justify="center" flex>
        <Empty description={t('noTool')} />
      </FlexLayout.Content>
    );
  }

  return (
    <AnnotationContext.Provider value={annotationContextValue}>
      {isLoading && (
        <LoadingWrapper items="center" justify="center" flex>
          <Spin spinning />
        </LoadingWrapper>
      )}
      <Wrapper flex="column" full loading={isLoading}>
        {content}
      </Wrapper>
      {canUseSmartSelect && !noSave && !disabled && routeParams.taskId && sample?.data?.id && (
        <SmartSelectOverlay
          active={smartSelectActive}
          taskId={+routeParams.taskId}
          sampleId={sample.data.id}
          engine={imageEngine}
          epsilon={aiSettings.epsilon}
          availableTools={smartSelectTools}
          labelsByTool={smartSelectLabelsByTool}
          onAccept={handleAcceptSmartSelect}
          onExit={() => setSmartSelectActive(false)}
        />
      )}
    </AnnotationContext.Provider>
  );
};

export default AnnotationPage;
