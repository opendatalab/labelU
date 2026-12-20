import { useEffect, useCallback, useContext, useState } from 'react';
import { useNavigate, useParams, useRevalidator, useRouteLoaderData, useSearchParams } from 'react-router-dom';
import { Button, Checkbox, Dropdown, Tooltip } from 'antd';
import _, { debounce } from 'lodash-es';
import { set } from 'lodash/fp';
import { useTranslation } from '@labelu/i18n';
import { useIsFetching, useIsMutating } from '@tanstack/react-query';
import { useHotkeys } from 'react-hotkeys-hook';
import { FlexLayout } from '@labelu/components-react';
import { QuestionCircleOutlined } from '@ant-design/icons';

import { ReactComponent as SparklesIcon } from '@/assets/svg/spark.svg';
import commonController from '@/utils/common';
import { imageAnnotationRef, videoAnnotationRef, audioAnnotationRef, textAnnotationRef } from '@/pages/tasks.[id].samples.[id]';
import type { SampleListResponse, SampleResponse } from '@/api/types';
import { MediaType, SampleState } from '@/api/types';
import type { getSample } from '@/api/services/samples';
import { autoLabelSample, updateSampleState, updateSampleAnnotationResult } from '@/api/services/samples';
import { message } from '@/StaticAnt';
import useMe from '@/hooks/useMe';
import { UserAvatar } from '@/components/UserAvatar';
import { generateDefaultValues } from '@/utils/generateGlobalToolDefaultValues';

import AnnotationContext, { textWorkbenchActions } from '../../annotation.context';

interface AnnotationRightCornerProps {
  // 用于标注预览
  noSave?: boolean;

  fetchNext?: () => void;

  totalSize: number;

  isLastPage: boolean;
}

export const SAMPLE_CHANGED = 'sampleChanged';

function getAnnotationCount(_result: string | object) {
  const resultParsed = typeof _result !== 'object' ? JSON.parse(_result as string) : _result;
  let result = 0;

  for (const key in resultParsed) {
    if (key.indexOf('Tool') > -1 && key !== 'textTool' && key !== 'tagTool') {
      const tool = resultParsed[key];

      if (!tool.result) {
        let temp = 0;

        if (tool.length) {
          temp = tool.length;
        }

        result = result + temp;
      } else {
        result = result + tool.result.length;
      }
    }
  }

  return result;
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
  const { samples, setSamples, task, currentEditingUser } = useContext(AnnotationContext);
  const sampleIndex = _.findIndex(samples, (sample: SampleResponse) => sample.id === +sampleId!);
  const isLastSample = _.findIndex(samples, { id: +sampleId! }) === samples.length - 1;
  const isFirstSample = _.findIndex(samples, { id: +sampleId! }) === 0;
  const routeSample = (useRouteLoaderData('annotation') as any).sample as Awaited<ReturnType<typeof getSample>>;
  const currentSample = routeSample.data;
  const isSampleSkipped = currentSample?.state === SampleState.SKIPPED;
  const [searchParams] = useSearchParams();
  const { t } = useTranslation();
  const me = useMe();
  const isMeTheCurrentUser = currentEditingUser && me.data && currentEditingUser?.user_id === me.data?.id;
  const [isAutoLabeling, setIsAutoLabeling] = useState(false);
  const [filterByLabels, setFilterByLabels] = useState<boolean>(() => {
    const stored = localStorage.getItem('ai_filter_by_labels');
    return stored === null ? true : stored === 'true';
  });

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

  const saveCurrentSample = useCallback(async (options?: { state?: SampleState; rejectReason?: string }) => {
    if (
      currentSample?.state === SampleState.SKIPPED ||
      noSave ||
      !task?.media_type ||
      // 非当前用户标注的文件，不保存
      !isMeTheCurrentUser
    ) {
      return;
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
    } else if (task.media_type === MediaType.TEXT) {
      // 文本标注：编辑器直接产出 tagTool / textTool 结构
      const textAnnotations = textAnnotationRef.current?.getAnnotations() ?? {};
      Object.assign(result, textAnnotations);
      innerSample = textAnnotationRef.current?.getSample();
    }

    if (options?.rejectReason) {
      (result as any)._rejectReason = options.rejectReason;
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
      state:
        options?.state ??
        (task?.media_type === MediaType.TEXT ? currentSample.state ?? SampleState.NEW : SampleState.DONE),
    });
  }, [currentSample, isMeTheCurrentUser, noSave, task?.config?.tools, task?.media_type, taskId]);

  const handleComplete = useCallback(async () => {
    await saveCurrentSample();
    navigateWithSearch(`/tasks/${taskId}/samples/finished`);
    setTimeout(revalidator.revalidate);
  }, [saveCurrentSample, navigateWithSearch, taskId, revalidator.revalidate]);

  const handleCancelSkipSample = async () => {
    if (noSave || !isMeTheCurrentUser) {
      return;
    }

    await updateSampleState(
      {
        task_id: +taskId!,
        sample_id: +sampleId!,
      },
      {
        ...currentSample,
        state: SampleState.DONE,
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
    if (noSave || !isMeTheCurrentUser) {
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
    if (noSave || !isMeTheCurrentUser || !taskId || !sampleId || task?.media_type !== MediaType.IMAGE) {
      return;
    }

    setIsAutoLabeling(true);
    try {
      const response = await autoLabelSample(+taskId, +sampleId, {
        overwrite: true,
        filter_by_labels: filterByLabels,
      });
      await revalidator.revalidate();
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
  }, [filterByLabels, isMeTheCurrentUser, noSave, revalidator, sampleId, t, task?.media_type, taskId]);

  // =================== 文本标注：通过 / 驳回 / 暂存 ===================
  const gotoNextSample = useCallback(() => {
    // 到达分页边界，触发加载下一页
    if (sampleIndex === samples.length - 2 && samples.length < totalSize) {
      fetchNext?.();
    }

    if (isLastSample) {
      navigateWithSearch(`/tasks/${taskId}/samples/finished`);
    } else {
      navigateWithSearch(`/tasks/${taskId}/samples/${_.get(samples, `[${sampleIndex + 1}].id`)}`);
    }
  }, [fetchNext, isLastSample, navigateWithSearch, sampleIndex, samples, taskId, totalSize]);

  // 通过：保存标注结果，状态置为已标注（DONE），自动跳下一条
  const handleTextApprove = useCallback(async () => {
    if (noSave || task?.media_type !== MediaType.TEXT || !isMeTheCurrentUser) {
      return;
    }

    await saveCurrentSample({ state: SampleState.DONE });
    setSamples(
      samples.map((sample: SampleResponse) =>
        sample.id === +sampleId! ? { ...sample, state: SampleState.DONE } : sample,
      ),
    );
    message.success(t('textApproveSaved'));
    gotoNextSample();
  }, [gotoNextSample, isMeTheCurrentUser, noSave, sampleId, samples, saveCurrentSample, setSamples, t, task?.media_type]);

  // 驳回：保存标注结果 + 驳回原因，状态置回未标注（NEW），自动跳下一条
  const handleTextReject = useCallback(
    async (reason: string) => {
      if (noSave || task?.media_type !== MediaType.TEXT || !isMeTheCurrentUser) {
        return;
      }

      await saveCurrentSample({ state: SampleState.NEW, rejectReason: reason });
      const rejectedResult = JSON.stringify({
        ...(textAnnotationRef.current?.getAnnotations() ?? {}),
        _rejectReason: reason,
      });
      setSamples(
        samples.map((sample: SampleResponse) =>
          sample.id === +sampleId!
            ? { ...sample, state: SampleState.NEW, data: { ...sample.data, result: rejectedResult } as SampleResponse['data'] }
            : sample,
        ),
      );
      message.success(t('textRejectSaved'));
      gotoNextSample();
    },
    [gotoNextSample, isMeTheCurrentUser, noSave, sampleId, samples, saveCurrentSample, setSamples, t, task?.media_type],
  );

  // 暂存：保存标注结果，状态保持不变
  const handleTextSaveDraft = useCallback(async () => {
    if (noSave || task?.media_type !== MediaType.TEXT || !isMeTheCurrentUser) {
      return;
    }

    await saveCurrentSample();
    message.success(t('textDraftSaved'));
  }, [isMeTheCurrentUser, noSave, saveCurrentSample, t, task?.media_type]);

  // 注册文本标注工作台动作（TextAnnotator 底部操作栏 / 快捷键调用）
  useEffect(() => {
    if (task?.media_type !== MediaType.TEXT) {
      textWorkbenchActions.current = null;
      return;
    }

    textWorkbenchActions.current = {
      approve: handleTextApprove,
      reject: handleTextReject,
      saveDraft: handleTextSaveDraft,
      skip: handleSkipSample,
      cancelSkip: handleCancelSkipSample,
    };

    return () => {
      textWorkbenchActions.current = null;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [task?.media_type, handleTextApprove, handleTextReject, handleTextSaveDraft]);

  const handlePrevSample = useCallback(async () => {
    if (sampleIndex === 0) {
      return;
    }

    if (!noSave) {
      await saveCurrentSample();
    }

    navigateWithSearch(`/tasks/${taskId}/samples/${_.get(samples, `[${sampleIndex - 1}].id`)}`);
  }, [sampleIndex, noSave, navigateWithSearch, taskId, samples, saveCurrentSample]);

  const onKeyDown = debounce(
    useCallback(
      (e: KeyboardEvent) => {
        const key = e.key;
        if (key === 'a' && sampleIndex > 0) {
          handlePrevSample();
        } else if (key === 'd') {
          handleNextSample();
        }
      },
      [handleNextSample, handlePrevSample, sampleIndex],
    ),
    500,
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
    document.addEventListener('keydown', onKeyDown);

    return () => {
      document.removeEventListener('keydown', onKeyDown);
    };
  }, [onKeyDown]);

  useHotkeys(
    'ctrl+s,meta+s',
    () => {
      if (noSave) {
        return;
      }

      const isTextTask = task?.media_type === MediaType.TEXT;
      saveCurrentSample().then(() => {
        message.success(isTextTask ? t('textDraftSaved') : t('saved'));
      });
    },
    {
      preventDefault: true,
    },
    [saveCurrentSample, noSave],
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
        {currentEditingUser && (
          <>
            {currentEditingUser.user_id !== me.data?.id && (
              <>
                <UserAvatar key={currentEditingUser.user_id} user={currentEditingUser} />
                {t('isAnnotating')}
                <Tooltip title={t('collaboratorTips')} placement="bottom">
                  <QuestionCircleOutlined />
                </Tooltip>
              </>
            )}
          </>
        )}
      </FlexLayout>
      {task?.media_type === MediaType.IMAGE && (
        <Dropdown.Button
          type="text"
          onClick={commonController.debounce(handleAutoLabel, 100)}
          disabled={isGlobalLoading || isAutoLabeling || !isMeTheCurrentUser}
          menu={{
            items: [
              {
                key: 'filter_by_labels',
                label: (
                  <Checkbox
                    checked={filterByLabels}
                    onChange={(e) => {
                      const val = e.target.checked;
                      setFilterByLabels(val);
                      localStorage.setItem('ai_filter_by_labels', String(val));
                    }}
                  >
                    {t('filterByLabels')}
                  </Checkbox>
                ),
              },
            ],
          }}
        >
          <FlexLayout items="center" gap="0.5rem">
            <SparklesIcon />
            {isAutoLabeling ? t('aiAutoLabeling') : t('aiAutoLabel')}
          </FlexLayout>
        </Dropdown.Button>
      )}
      {isSampleSkipped ? (
        <Button
          type="text"
          onClick={commonController.debounce(handleCancelSkipSample, 100)}
          disabled={isGlobalLoading || !isMeTheCurrentUser}
        >
          {t('cancelSkip')}
        </Button>
      ) : (
        <Button
          type="text"
          onClick={commonController.debounce(handleSkipSample, 100)}
          disabled={isGlobalLoading || !isMeTheCurrentUser}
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
          disabled={isGlobalLoading || !isMeTheCurrentUser}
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
