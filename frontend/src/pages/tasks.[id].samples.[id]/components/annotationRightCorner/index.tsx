import { useEffect, useCallback, useContext, useMemo, useState } from 'react';
import { useNavigate, useParams, useRevalidator, useRouteLoaderData, useSearchParams } from 'react-router-dom';
import { Button, Tag, Tooltip } from 'antd';
import _, { debounce } from 'lodash-es';
import { set } from 'lodash/fp';
import { useTranslation } from '@labelu/i18n';
import { useIsFetching, useIsMutating } from '@tanstack/react-query';
import { useHotkeys } from 'react-hotkeys-hook';
import { FlexLayout } from '@labelu/components-react';
import { AimOutlined, QuestionCircleOutlined } from '@ant-design/icons';

import { ReactComponent as SparklesIcon } from '@/assets/svg/spark.svg';
import commonController from '@/utils/common';
import { getAnnotationCount } from '@/utils';
import { DEFAULT_AI_SETTINGS } from '@/utils/aiSettings';
import { imageAnnotationRef, videoAnnotationRef, audioAnnotationRef } from '@/pages/tasks.[id].samples.[id]';
import type { SampleListResponse, SampleResponse } from '@/api/types';
import { MediaType, SampleState } from '@/api/types';
import type { getSample } from '@/api/services/samples';
import { autoLabelSample, updateSampleState, updateSampleAnnotationResult } from '@/api/services/samples';
import { message } from '@/StaticAnt';
import useMe from '@/hooks/useMe';
import { UserAvatar } from '@/components/UserAvatar';
import { generateDefaultValues } from '@/utils/generateGlobalToolDefaultValues';

import AnnotationContext from '../../annotation.context';
import AiSettingsPopover from '../aiSettingsPopover';

interface AnnotationRightCornerProps {
  // 用于标注预览
  noSave?: boolean;

  fetchNext?: () => void;

  totalSize: number;

  isLastPage: boolean;
}

export const SAMPLE_CHANGED = 'sampleChanged';

function isEditableTarget(target: EventTarget | null): boolean {
  if (!(target instanceof HTMLElement)) {
    return false;
  }

  const tagName = target.tagName;
  if (tagName === 'INPUT' || tagName === 'TEXTAREA' || tagName === 'SELECT') {
    return true;
  }

  return target.isContentEditable || Boolean(target.closest('[contenteditable="true"], [contenteditable=""]'));
}

export interface AnnotationLoaderData {
  sample: SampleResponse;
  samples: SampleListResponse;
}

const AnnotationRightCorner = ({ noSave, fetchNext, totalSize, isLastPage }: AnnotationRightCornerProps) => {
  const isFetching = useIsFetching();
  const isMutating = useIsMutating();
  const isGlobalLoading = isFetching > 0 || isMutating > 0;
  const navigate = useNavigate();
  const routeParams = useParams();
  const revalidator = useRevalidator();
  const taskId = routeParams.taskId;
  const sampleId = routeParams.sampleId;
  const {
    samples,
    setSamples,
    task,
    currentEditingUser,
    wsStatus,
    isDirty,
    preAnnotationBadge,
    preAnnotationModel,
    aiSettings = DEFAULT_AI_SETTINGS,
    onChangeAiSettings,
    smartSelectActive,
    canUseSmartSelect,
    onToggleSmartSelect,
    onAutoLabelSuccess,
    onSampleSaved,
  } = useContext(AnnotationContext);
  const sampleIndex = _.findIndex(samples, (sample: SampleResponse) => sample.id === +sampleId!);
  const isLastSample = _.findIndex(samples, { id: +sampleId! }) === samples.length - 1;
  const isFirstSample = _.findIndex(samples, { id: +sampleId! }) === 0;
  const routeSample = (useRouteLoaderData('annotation') as any).sample as Awaited<ReturnType<typeof getSample>>;
  const currentSample = routeSample.data;
  const isSampleSkipped = currentSample?.state === SampleState.SKIPPED;
  const [searchParams] = useSearchParams();
  const { t } = useTranslation();
  const me = useMe();
  const isLockedByOther = Boolean(currentEditingUser && me.data && currentEditingUser.user_id !== me.data.id);
  const canEditCurrentSample = !isLockedByOther;
  const [isAutoLabeling, setIsAutoLabeling] = useState(false);

  // 第一次进入就是40的倍数时，获取下一页数据
  useEffect(() => {
    if (isLastSample && samples.length < totalSize && !isLastPage) {
      // TODO: fetchNext 调用两次
      fetchNext?.();
    }
  }, [fetchNext, isLastSample, samples.length, totalSize, isLastPage]);

  const navigateWithSearch = useCallback(
    (to: string) => {
      const searchStr = searchParams.toString();

      if (searchStr) {
        navigate(`${to}?${searchStr}`);
      } else {
        navigate(to);
      }
    },
    [navigate, searchParams],
  );

  const saveCurrentSample = useCallback(async () => {
    if (
      currentSample?.state === SampleState.SKIPPED ||
      noSave ||
      !task?.media_type ||
      // 非当前用户标注的文件，不保存
      !canEditCurrentSample
    ) {
      return false;
    }

    const result = {};
    let innerSample;

    if (task.media_type === MediaType.IMAGE) {
      // @ts-ignore
      const exportedResult = (await imageAnnotationRef.current?.getAnnotations()) ?? {};
      const engine = await imageAnnotationRef.current?.getEngine();

      result.width = engine?.backgroundRenderer?.image?.width ?? 0;
      result.height = engine?.backgroundRenderer?.image?.height ?? 0;
      result.rotate = engine?.backgroundRenderer?.rotate ?? 0;

      innerSample = await imageAnnotationRef?.current?.getSample();

      Object.keys(exportedResult).forEach((item) => {
        if (exportedResult?.[item]?.length) {
          result[item + 'Tool'] = {
            toolName: item + 'Tool',
            result: exportedResult[item],
          };
        }
      });
    } else if (task.media_type === MediaType.VIDEO) {
      const videoAnnotations = await videoAnnotationRef.current?.getAnnotations();
      const player = await videoAnnotationRef.current?.getPlayer();

      result.width = player?.videoWidth();
      result.height = player?.videoHeight();
      result.duration = player?.duration();

      Object.keys(videoAnnotations ?? {}).forEach((toolName) => {
        if (toolName === 'tag') {
          if (!result.tagTool) {
            result.tagTool = {
              toolName: 'tagTool',
              result: [],
            };
          }

          result.tagTool.result.push(...videoAnnotations[toolName]);
        }

        if (toolName === 'text') {
          if (!result.textTool) {
            result.textTool = {
              toolName: 'textTool',
              result: [],
            };
          }

          result.textTool.result.push(...videoAnnotations[toolName]);
        }

        if (toolName === 'frame') {
          if (!result.videoFrameTool) {
            result.videoFrameTool = {
              toolName: 'videoFrameTool',
              result: [],
            };
          }

          result.videoFrameTool.result.push(...videoAnnotations[toolName]);
        }

        if (toolName === 'segment') {
          if (!result.videoSegmentTool) {
            result.videoSegmentTool = {
              toolName: 'videoSegmentTool',
              result: [],
            };
          }

          result.videoSegmentTool.result.push(...videoAnnotations[toolName]);
        }
      });

      innerSample = await videoAnnotationRef?.current?.getSample();
    } else if (task.media_type === MediaType.AUDIO) {
      const audioAnnotations = await audioAnnotationRef.current?.getAnnotations();
      const player = await audioAnnotationRef.current?.getPlayer();

      result.duration = player?.getDuration();

      Object.keys(audioAnnotations ?? {}).forEach((toolName) => {
        if (toolName === 'tag') {
          if (!result.tagTool) {
            result.tagTool = {
              toolName: 'tagTool',
              result: [],
            };
          }

          result.tagTool.result.push(...audioAnnotations[toolName]);
        }

        if (toolName === 'text') {
          if (!result.textTool) {
            result.textTool = {
              toolName: 'textTool',
              result: [],
            };
          }

          result.textTool.result.push(...audioAnnotations[toolName]);
        }

        if (toolName === 'frame') {
          if (!result.audioFrameTool) {
            result.audioFrameTool = {
              toolName: 'audioFrameTool',
              result: [],
            };
          }

          result.audioFrameTool.result.push(...audioAnnotations[toolName]);
        }

        if (toolName === 'segment') {
          if (!result.audioSegmentTool) {
            result.audioSegmentTool = {
              toolName: 'audioSegmentTool',
              result: [],
            };
          }

          result.audioSegmentTool.result.push(...audioAnnotations[toolName]);
        }
      });

      innerSample = await audioAnnotationRef?.current?.getSample();
    }

    // 全局标注没有值的话，填充默认值
    const tagConfig = task.config.tools.find((tool) => tool.tool === 'tagTool');
    if (!result.tagTool?.result?.length && tagConfig) {
      result.tagTool = {
        toolName: 'tagTool',
        result: generateDefaultValues(tagConfig?.config.attributes),
      };
    }

    const textConfig = task.config.tools.find((tool) => tool.tool === 'textTool');
    if (!result.textTool?.result?.length && textConfig) {
      result.textTool = {
        toolName: 'textTool',
        result: generateDefaultValues(textConfig?.config.attributes),
      };
    }

    // 防止sampleid保存错乱，使用标注时传入的sampleid
    const body = set('data.result')(JSON.stringify(result))(currentSample);

    await updateSampleAnnotationResult(+taskId!, +innerSample.id!, {
      ...body,
      annotated_count: getAnnotationCount(body.data!.result),
      state: SampleState.DONE,
    });

    if (innerSample?.id != null) {
      onSampleSaved?.(+innerSample.id);
    }
    return true;
  }, [canEditCurrentSample, currentSample, noSave, onSampleSaved, task?.config?.tools, task?.media_type, taskId]);

  const handleComplete = useCallback(async () => {
    await saveCurrentSample();
    navigateWithSearch(`/tasks/${taskId}/samples/finished`);
    setTimeout(revalidator.revalidate);
  }, [saveCurrentSample, navigateWithSearch, taskId, revalidator.revalidate]);

  const handleCancelSkipSample = async () => {
    if (noSave || !canEditCurrentSample) {
      return;
    }

    await updateSampleState(
      {
        task_id: +taskId!,
        sample_id: +sampleId!,
      },
      {
        ...currentSample,
        state: SampleState.NEW,
      },
    );

    setSamples(
      samples.map((sample: SampleResponse) =>
        sample.id === +sampleId! ? { ...sample, state: SampleState.NEW } : sample,
      ),
    );

    revalidator.revalidate();
  };

  const handleSkipSample = async () => {
    if (noSave || !canEditCurrentSample) {
      return;
    }

    await updateSampleState(
      {
        task_id: +taskId!,
        sample_id: +sampleId!,
      },
      {
        ...currentSample,
        state: SampleState.SKIPPED,
      },
    );

    setSamples(
      samples.map((sample: SampleResponse) =>
        sample.id === +sampleId! ? { ...sample, state: SampleState.SKIPPED } : sample,
      ),
    );

    // 切换到下一个文件
    if (!isLastSample) {
      navigateWithSearch(`/tasks/${taskId}/samples/${_.get(samples, `[${sampleIndex + 1}].id`)}`);
    } else {
      navigateWithSearch(`/tasks/${taskId}/samples/finished`);
    }
  };

  const handleNextSample = useCallback(() => {
    // 到达分页边界，触发加载下一页
    if (sampleIndex === samples.length - 2 && samples.length < totalSize) {
      fetchNext?.();
    }

    if (noSave) {
      navigateWithSearch(`/tasks/${taskId}/samples/${_.get(samples, `[${sampleIndex + 1}].id`)}`);

      return;
    }

    if (isLastSample) {
      handleComplete();
    } else {
      saveCurrentSample().then(() => {
        navigateWithSearch(`/tasks/${taskId}/samples/${_.get(samples, `[${sampleIndex + 1}].id`)}`);
      });
    }
  }, [
    sampleIndex,
    samples,
    totalSize,
    noSave,
    isLastSample,
    fetchNext,
    navigateWithSearch,
    taskId,
    handleComplete,
    saveCurrentSample,
  ]);

  const handleAutoLabel = useCallback(async () => {
    if (noSave || !canEditCurrentSample || !taskId || !sampleId || task?.media_type !== MediaType.IMAGE) {
      return;
    }

    setIsAutoLabeling(true);
    try {
      const trimmedPrompt = aiSettings.prompt.trim();
      const response = await autoLabelSample(+taskId, +sampleId, {
        overwrite: true,
        filter_by_labels: aiSettings.filterByLabels,
        box_threshold: aiSettings.boxThreshold,
        epsilon: aiSettings.epsilon,
        prompt: trimmedPrompt ? trimmedPrompt : undefined,
      });
      onAutoLabelSuccess?.(+sampleId, response.data?.pre_annotation_id ?? undefined);
      revalidator.revalidate();
      if (response.data.warning_message) {
        message.warning(response.data.warning_message);
      } else {
        message.success(t('aiAutoLabelSuccess'));
      }
    } catch (error: any) {
      const backendMsg = error?.response?.data?.msg;
      commonController.notificationErrorMessage({ message: backendMsg || t('aiAutoLabelFailed') }, 2);
    } finally {
      setIsAutoLabeling(false);
    }
  }, [
    aiSettings.boxThreshold,
    aiSettings.epsilon,
    aiSettings.filterByLabels,
    aiSettings.prompt,
    canEditCurrentSample,
    noSave,
    onAutoLabelSuccess,
    revalidator,
    sampleId,
    t,
    task?.media_type,
    taskId,
  ]);

  const handlePrevSample = useCallback(async () => {
    if (sampleIndex === 0) {
      return;
    }

    if (!noSave) {
      await saveCurrentSample();
    }

    navigateWithSearch(`/tasks/${taskId}/samples/${_.get(samples, `[${sampleIndex - 1}].id`)}`);
  }, [sampleIndex, noSave, navigateWithSearch, taskId, samples, saveCurrentSample]);

  const debouncedNavigate = useMemo(
    () =>
      debounce((direction: 'prev' | 'next') => {
        if (direction === 'prev') {
          handlePrevSample();
        } else {
          handleNextSample();
        }
      }, 500),
    [handleNextSample, handlePrevSample],
  );

  useHotkeys(
    'ctrl+space, meta+space',
    () => {
      if (noSave) {
        return;
      }

      if (currentSample.state === SampleState.SKIPPED) {
        handleCancelSkipSample();
      } else {
        handleSkipSample();
      }
    },
    {
      keyup: true,
      keydown: false,
    },
    [handleSkipSample, handleCancelSkipSample, currentSample],
  );

  useEffect(() => {
    const handleKeyDown = (e: KeyboardEvent) => {
      if (e.ctrlKey || e.metaKey || e.altKey || e.isComposing || isEditableTarget(e.target)) {
        return;
      }

      if (e.key === 'a' && sampleIndex > 0) {
        debouncedNavigate('prev');
      } else if (e.key === 'd') {
        debouncedNavigate('next');
      }
    };

    document.addEventListener('keydown', handleKeyDown);

    return () => {
      document.removeEventListener('keydown', handleKeyDown);
      debouncedNavigate.cancel();
    };
  }, [debouncedNavigate, sampleIndex]);

  useHotkeys(
    'ctrl+s,meta+s',
    () => {
      if (noSave) {
        return;
      }

      saveCurrentSample().then((didSave) => {
        if (didSave) {
          message.success(t('saved'));
        }
      });
    },
    {
      preventDefault: true,
      enableOnFormTags: true,
      enableOnContentEditable: true,
    },
    [saveCurrentSample, noSave, t],
  );

  // 从外部触发上下翻页，比如快捷键，不知道上下sample的id
  useEffect(() => {
    const handleSampleChanged = (e: CustomEvent) => {
      const changeType = _.get(e, 'detail');

      if (changeType === 'next') {
        handleNextSample();
      } else if (changeType === 'prev') {
        handlePrevSample();
      }
    };

    document.addEventListener(SAMPLE_CHANGED, handleSampleChanged as EventListener);

    return () => {
      document.removeEventListener(SAMPLE_CHANGED, handleSampleChanged as EventListener);
    };
  }, [handleNextSample, handlePrevSample]);

  // 监听标注主页的左侧文件切换
  useEffect(() => {
    const saveCurrentSampleFromOutside = (e: CustomEvent) => {
      const _sampleId = _.get(e, 'detail.sampleId');

      if (noSave) {
        navigateWithSearch(`/tasks/${taskId}/samples/${_sampleId}`);

        return;
      }

      saveCurrentSample().then(() => {
        if (_.isNil(_sampleId)) {
          return;
        }

        navigateWithSearch(`/tasks/${taskId}/samples/${_sampleId}`);
      });
    };

    document.addEventListener(SAMPLE_CHANGED, saveCurrentSampleFromOutside as EventListener);

    return () => {
      document.removeEventListener(SAMPLE_CHANGED, saveCurrentSampleFromOutside as EventListener);
    };
  }, [navigateWithSearch, noSave, saveCurrentSample, taskId]);

  if (noSave) {
    return null;
  }

  return (
    <FlexLayout items="center" gap=".5rem">
      <FlexLayout items="center" gap=".5rem">
        {preAnnotationBadge === 'ai' && (
          <Tooltip
            title={
              t('aiPreAnnotationBadgeTip', { model: preAnnotationModel || 'AI' }) ?? undefined
            }
            placement="bottom"
          >
            <Tag color="purple" style={{ marginInlineEnd: 0 }}>
              {t('aiPreAnnotationBadge')}
            </Tag>
          </Tooltip>
        )}
        {preAnnotationBadge === 'file' && (
          <Tooltip title={t('preAnnotationBadgeTip') ?? undefined} placement="bottom">
            <Tag color="processing" style={{ marginInlineEnd: 0 }}>
              {t('preAnnotationBadge')}
            </Tag>
          </Tooltip>
        )}
        {isDirty && canEditCurrentSample && !isSampleSkipped && (
          <Tooltip title={t('unsavedChangesTip') ?? undefined} placement="bottom">
            <Tag
              color="gold"
              style={{ marginInlineEnd: 0, cursor: 'pointer' }}
              onClick={() => {
                saveCurrentSample().then((didSave) => {
                  if (didSave) {
                    message.success(t('saved'));
                  }
                });
              }}
            >
              {t('unsavedChanges')}
            </Tag>
          </Tooltip>
        )}
        {wsStatus === 'disconnected' && (
          <Tooltip title={t('wsDisconnectedTip') ?? undefined} placement="bottom">
            <Tag color="warning" style={{ marginInlineEnd: 0 }}>
              {t('wsDisconnected')}
            </Tag>
          </Tooltip>
        )}
        {currentEditingUser && (
          <>
            {currentEditingUser.user_id !== me.data?.id && (
              <>
                <UserAvatar key={currentEditingUser.user_id} user={currentEditingUser} />
                {t('isAnnotating')}
                <Tooltip title={t('collaboratorTips') ?? undefined} placement="bottom">
                  <QuestionCircleOutlined />
                </Tooltip>
              </>
            )}
          </>
        )}
      </FlexLayout>
      {task?.media_type === MediaType.IMAGE && (
        <FlexLayout items="center" gap="0.25rem">
          <Button
            type="text"
            onClick={commonController.debounce(handleAutoLabel, 100)}
            disabled={isGlobalLoading || isAutoLabeling || !canEditCurrentSample}
          >
            <FlexLayout items="center" gap="0.5rem">
              <SparklesIcon />
              {isAutoLabeling ? t('aiAutoLabeling') : t('aiAutoLabel')}
            </FlexLayout>
          </Button>
          {onChangeAiSettings && (
            <AiSettingsPopover
              settings={aiSettings}
              onChange={onChangeAiSettings}
              disabled={isGlobalLoading || isAutoLabeling || !canEditCurrentSample}
            />
          )}
          {canUseSmartSelect && onToggleSmartSelect && (
            <Tooltip title={t('smartSelectTip') ?? undefined} placement="bottom">
              <Button
                type={smartSelectActive ? 'primary' : 'text'}
                ghost={Boolean(smartSelectActive)}
                icon={<AimOutlined />}
                onClick={onToggleSmartSelect}
                disabled={isGlobalLoading || isAutoLabeling || !canEditCurrentSample}
                data-testid="smart-select-toggle"
              >
                {t('smartSelect')}
              </Button>
            </Tooltip>
          )}
        </FlexLayout>
      )}
      {isSampleSkipped ? (
        <Button
          type="text"
          onClick={commonController.debounce(handleCancelSkipSample, 100)}
          disabled={isGlobalLoading || !canEditCurrentSample}
        >
          {t('cancelSkip')}
        </Button>
      ) : (
        <Button
          type="text"
          onClick={commonController.debounce(handleSkipSample, 100)}
          disabled={isGlobalLoading || !canEditCurrentSample}
        >
          {t('skip')}
        </Button>
      )}
      {!isFirstSample && (
        <Button onClick={commonController.debounce(handlePrevSample, 100)} disabled={isGlobalLoading}>
          {t('previous')}
        </Button>
      )}
      {isLastSample ? (
        <Button
          type="primary"
          onClick={commonController.debounce(handleComplete, 100)}
          disabled={isGlobalLoading || !canEditCurrentSample}
        >
          {t('finish')}
        </Button>
      ) : (
        <Button type="primary" onClick={commonController.debounce(handleNextSample, 100)} disabled={isGlobalLoading}>
          {t('next')}
        </Button>
      )}
    </FlexLayout>
  );
};
export default AnnotationRightCorner;
