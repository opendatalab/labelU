import React, { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react';
import { Link, useParams, useRevalidator, useRouteLoaderData, useSearchParams } from 'react-router-dom';
import type { ColumnsType, TableProps } from 'antd/es/table';
import type { InputRef } from 'antd';
import {
  Table,
  Pagination,
  Button,
  Popconfirm,
  Tag,
  Tooltip,
  Avatar,
  Popover,
  Progress,
  Input,
  Empty,
  Radio,
  message,
} from 'antd';
import { VideoCard, FlexLayout } from '@labelu/components-react';
import _ from 'lodash-es';
import formatter from '@labelu/formatter';
import styled from 'styled-components';
import {
  CheckCircleFilled,
  CloseCircleFilled,
  CloseOutlined,
  DownOutlined,
  FilterOutlined,
  QuestionCircleOutlined,
  ReloadOutlined,
  SearchOutlined,
  StopOutlined,
} from '@ant-design/icons';
import { useTranslation } from '@labelu/i18n';

import type { AutoLabelJobResponse, PreAnnotationFileResponse, SampleResponse } from '@/api/types';
import { MediaType, SampleState, TaskStatus } from '@/api/types';
import ExportPortal from '@/components/ExportPortal';
import type { TaskLoaderResult } from '@/loaders/task.loader';
import BlockContainer from '@/layouts/BlockContainer';
import { downloadFromUrl, getAnnotationCount } from '@/utils';
import { loadAiSettings, saveAiSettings, type AiAutoLabelSettings } from '@/utils/aiSettings';
import { deletePreAnnotationFile } from '@/api/services/preAnnotations';
import {
  cancelAutoLabelJob,
  deleteSamples,
  createAutoLabelJob,
  getActiveAutoLabelJob,
  getAutoLabelJobStatus,
  retryAutoLabelJob,
} from '@/api/services/samples';
import { UserAvatar } from '@/components/UserAvatar';
import useMe from '@/hooks/useMe';

import type { TaskStatusProps } from './components/Statistical';
import Statistical, { TaskStatus as TaskStatusComponent } from './components/Statistical';
import GoToEditTask from './components/GoToEditTask';
import type { TaskSampleUser } from '../../hooks/useSampleWs';
import { AiSettingsFields } from '../tasks.[id].samples.[id]/components/aiSettingsPopover';

const HeaderWrapper = styled(FlexLayout.Header)`
  background-color: #fff;
  height: 3.5rem;
`;

const StyledTable = styled(Table)`
  .ant-table-title {
    padding: 0.5rem 1rem;
    background-color: #fafafa;
    border-bottom: 1px solid #f0f0f0;
  }
` as typeof Table;

const SearchTriggerIcon = styled.span<{ $active: boolean }>`
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 24px;
  height: 24px;
  border-radius: 4px;
  font-size: 14px;
  color: ${({ $active }) => ($active ? 'var(--color-primary)' : 'rgba(0, 0, 0, 0.55)')};
  background-color: ${({ $active }) => ($active ? 'rgba(22, 119, 255, 0.1)' : 'transparent')};
  transition: color 0.2s, background-color 0.2s;

  &:hover {
    color: var(--color-primary);
    background-color: rgba(22, 119, 255, 0.08);
  }
`;

const FilterDropdownWrapper = styled.div`
  width: 260px;
  padding: 12px;
  display: flex;
  flex-direction: column;
  gap: 8px;

  .ant-input-affix-wrapper > input.ant-input {
    border: none !important;
    outline: none !important;
    box-shadow: none !important;
    padding: 0 !important;
  }
`;

const FilterKeywordText = styled.span`
  display: inline-block;
  max-width: 240px;
  overflow: hidden;
  text-overflow: ellipsis;
  vertical-align: bottom;
  cursor: pointer;
`;

const TriageMenuWrapper = styled.div`
  min-width: 164px;
  padding: 6px;
  display: flex;
  flex-direction: column;
  gap: 2px;
`;

const TriageOptionButton = styled.button<{ $active: boolean }>`
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  width: 100%;
  padding: 6px 10px;
  border: none;
  border-radius: 4px;
  background-color: ${({ $active }) => ($active ? 'rgba(22, 119, 255, 0.1)' : 'transparent')};
  color: ${({ $active }) => ($active ? 'var(--color-primary)' : 'inherit')};
  font-weight: ${({ $active }) => ($active ? 500 : 400)};
  font-size: 13px;
  text-align: left;
  cursor: pointer;
  transition: background-color 0.15s, color 0.15s;

  &:hover {
    background-color: ${({ $active }) => ($active ? 'rgba(22, 119, 255, 0.14)' : 'rgba(0, 0, 0, 0.04)')};
  }
`;

const Samples = () => {
  const routerData = useRouteLoaderData('task') as TaskLoaderResult;
  const samples = _.get(routerData, 'samples.data');
  const revalidator = useRevalidator();
  const preAnnotations = _.get(routerData, 'preAnnotations.data') as any;
  const task = routerData.task;
  const metaData = routerData?.samples?.meta_data;
  const routeParams = useParams();
  const taskId = +routeParams.taskId!;
  const { t, i18n } = useTranslation();
  const me = useMe();
  const isMeTheCreator = task?.created_by?.id === me?.data?.id;

  // 查询参数
  const [searchParams, setSearchParams] = useSearchParams(
    new URLSearchParams({
      // 默认按照最后更新时间倒序
      page: '1',
      size: '10',
    }),
  );

  const taskStatus = _.get(task, 'status');
  const isTaskReadyToAnnotate =
    ![TaskStatus.DRAFT, TaskStatus.IMPORTED].includes(taskStatus!) &&
    task?.config &&
    Object.keys(task?.config).length > 0;
  const [enterRowId, setEnterRowId] = useState<any>(undefined);
  const [selectedSampleIds, setSelectedSampleIds] = useState<any>([]);
  const urlFilename = (searchParams.get('filename') ?? '').trim();
  const rawUrlState = searchParams.get('state') ?? '';
  const urlState = Object.values(SampleState).includes(rawUrlState as SampleState)
    ? (rawUrlState as SampleState)
    : '';
  const rawUrlPreAnnotated = searchParams.get('is_pre_annotated') ?? '';
  const urlPreAnnotated = rawUrlPreAnnotated === 'true' || rawUrlPreAnnotated === 'false' ? rawUrlPreAnnotated : '';
  const hasActiveFilters = Boolean(urlFilename || urlState || urlPreAnnotated);

  const [filenameInput, setFilenameInput] = useState(urlFilename);
  const [filterDropdownOpen, setFilterDropdownOpen] = useState(false);
  const [stateDropdownOpen, setStateDropdownOpen] = useState(false);
  const [preAnnotatedDropdownOpen, setPreAnnotatedDropdownOpen] = useState(false);
  const searchInputRef = useRef<InputRef>(null);

  useEffect(() => {
    setFilenameInput(urlFilename);
  }, [urlFilename]);

  const handleFilterDropdownOpenChange = useCallback(
    (open: boolean) => {
      setFilterDropdownOpen(open);
      if (open) {
        setFilenameInput(urlFilename);
        setTimeout(() => {
          searchInputRef.current?.focus({ cursor: 'all' });
        }, 50);
      }
    },
    [urlFilename],
  );

  const handleFilenameSearch = useCallback(
    (value: string) => {
      const trimmed = value.trim();
      setFilenameInput(trimmed);

      if (trimmed === urlFilename && (trimmed !== '' || !searchParams.has('filename'))) {
        return;
      }

      const nextParams = new URLSearchParams(searchParams);
      if (trimmed) {
        nextParams.set('filename', trimmed);
      } else {
        nextParams.delete('filename');
      }
      nextParams.set('page', '1');
      setSelectedSampleIds([]);
      setSearchParams(nextParams);
    },
    [searchParams, setSearchParams, urlFilename],
  );

  const handleStateFilter = useCallback(
    (nextState: SampleState | '') => {
      if (nextState === urlState && (nextState !== '' || !searchParams.has('state'))) {
        return;
      }

      const nextParams = new URLSearchParams(searchParams);
      if (nextState) {
        nextParams.set('state', nextState);
      } else {
        nextParams.delete('state');
      }
      nextParams.set('page', '1');
      setSelectedSampleIds([]);
      setSearchParams(nextParams);
    },
    [searchParams, setSearchParams, urlState],
  );

  const handlePreAnnotatedFilter = useCallback(
    (nextVal: 'true' | 'false' | '') => {
      if (nextVal === urlPreAnnotated && (nextVal !== '' || !searchParams.has('is_pre_annotated'))) {
        return;
      }

      const nextParams = new URLSearchParams(searchParams);
      if (nextVal) {
        nextParams.set('is_pre_annotated', nextVal);
      } else {
        nextParams.delete('is_pre_annotated');
      }
      nextParams.set('page', '1');
      setSelectedSampleIds([]);
      setSearchParams(nextParams);
    },
    [searchParams, setSearchParams, urlPreAnnotated],
  );

  const handleClearAllFilters = useCallback(() => {
    setFilenameInput('');
    const nextParams = new URLSearchParams(searchParams);
    nextParams.delete('filename');
    nextParams.delete('state');
    nextParams.delete('is_pre_annotated');
    nextParams.set('page', '1');
    setSelectedSampleIds([]);
    setSearchParams(nextParams);
  }, [searchParams, setSearchParams]);

  // Batch auto-label state
  const [aiSettings, setAiSettings] = useState<AiAutoLabelSettings>(() => loadAiSettings());
  const [batchPopoverOpen, setBatchPopoverOpen] = useState(false);
  const [batchScope, setBatchScope] = useState<'all' | 'selected'>('all');
  const [activeJob, setActiveJob] = useState<AutoLabelJobResponse | null>(null);
  const [isBatchLabeling, setIsBatchLabeling] = useState(false);
  const [isCancellingJob, setIsCancellingJob] = useState(false);
  const [isRetryingJob, setIsRetryingJob] = useState(false);
  const pollTimerRef = useRef<ReturnType<typeof setInterval> | null>(null);
  const hideTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);

  const handleChangeAiSettings = useCallback((partial: Partial<AiAutoLabelSettings>) => {
    setAiSettings((prev) => saveAiSettings({ ...prev, ...partial }));
  }, []);

  const isJobActiveStatus = (status?: AutoLabelJobResponse['status']) =>
    status === 'PENDING' || status === 'PROCESSING' || status === 'RUNNING';

  const canRetryBatchJob = (job?: AutoLabelJobResponse | null) =>
    Boolean(
      job &&
        !isJobActiveStatus(job.status) &&
        (job.failed_count > 0 ||
          ((job.status === 'CANCELLED' || job.status === 'FAILED') &&
            job.processed_count < job.sample_count)),
    );

  const stopPolling = useCallback(() => {
    if (pollTimerRef.current) {
      clearInterval(pollTimerRef.current);
      pollTimerRef.current = null;
    }
    if (hideTimerRef.current) {
      clearTimeout(hideTimerRef.current);
      hideTimerRef.current = null;
    }
  }, []);

  const startPollingJob = useCallback(
    (job: AutoLabelJobResponse) => {
      stopPolling();
      setActiveJob(job);
      setIsBatchLabeling(isJobActiveStatus(job.status));

      if (!isJobActiveStatus(job.status)) {
        return;
      }

      pollTimerRef.current = setInterval(async () => {
        try {
          const statusResp = await getAutoLabelJobStatus(taskId, job.id);
          const s = statusResp.data;
          setActiveJob(s);

          if (!isJobActiveStatus(s.status)) {
            stopPolling();
            setIsBatchLabeling(false);
            if (s.status === 'CANCELLED') {
              message.info(t('batchAutoLabelCancelled'));
            } else {
              message.success(t('batchAutoLabelCompleted', { success: s.success_count, failed: s.failed_count }));
            }
            revalidator.revalidate();
            if (s.status === 'COMPLETED' && s.failed_count === 0) {
              hideTimerRef.current = setTimeout(() => setActiveJob(null), 3000);
            }
          }
        } catch {
          stopPolling();
          setIsBatchLabeling(false);
        }
      }, 2500);
    },
    [revalidator, stopPolling, t, taskId],
  );

  // Resume active batch auto-label job progress bar on page reload (graceful if endpoint absent)
  useEffect(() => {
    if (!taskId || task?.media_type !== MediaType.IMAGE) {
      return;
    }

    let cancelled = false;
    getActiveAutoLabelJob(taskId).then((resp) => {
      if (cancelled || !resp?.data) {
        return;
      }

      const job = resp.data;
      if (isJobActiveStatus(job.status)) {
        startPollingJob(job);
      } else if (canRetryBatchJob(job)) {
        setActiveJob(job);
      }
    });

    return () => {
      cancelled = true;
      stopPolling();
    };
  }, [startPollingJob, stopPolling, task?.media_type, taskId]);

  const handleDeleteJsonl = async (id: number) => {
    await deletePreAnnotationFile({
      task_id: taskId,
      file_id: id,
    });

    revalidator.revalidate();
  };

  const handleDeleteSample = async (ids: number[]) => {
    await deleteSamples({ task_id: taskId }, { sample_ids: ids });
    revalidator.revalidate();
  };

  const columns: ColumnsType<SampleResponse | PreAnnotationFileResponse> = [
    {
      title: t('innerId'),
      dataIndex: 'inner_id',
      key: 'inner_id',
      align: 'left',
      sorter: true,
    },
    {
      title: t('filename'),
      dataIndex: ['file', 'filename'],
      key: 'filename',
      align: 'left',
      filtered: Boolean(urlFilename),
      filterDropdownOpen,
      onFilterDropdownOpenChange: handleFilterDropdownOpenChange,
      filterIcon: (filtered) => (
        <Tooltip title={t('searchFilenamePlaceholder') ?? undefined}>
          <SearchTriggerIcon $active={filtered} aria-label={t('searchFilenamePlaceholder') ?? 'Search by filename'}>
            <SearchOutlined />
          </SearchTriggerIcon>
        </Tooltip>
      ),
      filterDropdown: ({ close }) => (
        <FilterDropdownWrapper
          onKeyDown={(e) => {
            e.stopPropagation();
            if (e.key === 'Escape') {
              setFilenameInput(urlFilename);
              close();
            }
          }}
        >
          <Input
            ref={searchInputRef}
            value={filenameInput}
            onChange={(e) => {
              const nextVal = e.target.value;
              setFilenameInput(nextVal);
              if (e.type === 'click' && nextVal === '' && urlFilename) {
                handleFilenameSearch('');
              }
            }}
            onPressEnter={() => {
              handleFilenameSearch(filenameInput);
              close();
            }}
            placeholder={t('searchFilenamePlaceholder') ?? undefined}
            prefix={<SearchOutlined style={{ color: 'rgba(0, 0, 0, 0.45)' }} />}
            allowClear
            maxLength={255}
          />
          <FlexLayout justify="space-between" gap="0.5rem">
            <Button
              type="primary"
              size="small"
              icon={<SearchOutlined />}
              onClick={() => {
                handleFilenameSearch(filenameInput);
                close();
              }}
              style={{ flex: 1 }}
            >
              {t('filenameSearchAction')}
            </Button>
            <Button
              size="small"
              onClick={() => {
                handleFilenameSearch('');
                close();
              }}
              disabled={!urlFilename && !filenameInput}
              style={{ flex: 1 }}
            >
              {t('filenameSearchReset')}
            </Button>
          </FlexLayout>
        </FilterDropdownWrapper>
      ),
      render: (filename, record) => {
        const _filename = (record as SampleResponse).file?.filename ?? '';

        if ((record as PreAnnotationFileResponse).sample_names) {
          return (
            <span>
              {formatter.format('ellipsis', _.get(record, 'filename'), { maxWidth: 160, type: 'tooltip' })}
              &nbsp;
              <Tag color="processing">{t('preAnnotation')}</Tag>
            </span>
          );
        }
        return formatter.format('ellipsis', _filename, { maxWidth: 160, type: 'tooltip' });
      },
    },
    {
      title: t('dataPreview'),
      dataIndex: 'file',
      key: 'file',
      align: 'left',
      render: (data, record) => {
        if ((record as PreAnnotationFileResponse).sample_names) {
          return '-';
        }

        if (task!.media_type === MediaType.IMAGE) {
          const thumbnailUrl = data.thumbnail_url || data.url;
          return <img src={thumbnailUrl} style={{ width: '116px', height: '70px', objectFit: 'cover' }} />;
        } else if (task!.media_type === MediaType.AUDIO) {
          return <audio src={data?.url} controls />;
        } else {
          return <VideoCard size={{ width: 116, height: 70 }} src={data?.url} showPlayIcon showDuration />;
        }
      },
    },
    {
      title: (
        <>
          {t('preAnnotation')} &nbsp;
          <Tooltip
            title={
              <>
                {t('preAnnotationDescription')}{' '}
                <a
                  href={`https://opendatalab.github.io/labelU/${
                    i18n.language.startsWith('en') ? 'en/' : ''
                  }schema/pre-annotation/json`}
                  target="_blank"
                  rel="noreferrer"
                >
                  {t('example')}
                </a>
              </>
            }
          >
            <QuestionCircleOutlined />
          </Tooltip>
        </>
      ),
      dataIndex: 'is_pre_annotated',
      key: 'is_pre_annotated',
      align: 'left',
      filtered: Boolean(urlPreAnnotated),
      filterDropdownOpen: preAnnotatedDropdownOpen,
      onFilterDropdownOpenChange: setPreAnnotatedDropdownOpen,
      filterIcon: (filtered) => (
        <Tooltip title={t('filterPreAnnotatedTitle') ?? undefined}>
          <SearchTriggerIcon $active={filtered} aria-label={t('filterPreAnnotatedTitle') ?? 'Filter by pre-annotation'}>
            <FilterOutlined />
          </SearchTriggerIcon>
        </Tooltip>
      ),
      filterDropdown: ({ close }) => (
        <TriageMenuWrapper>
          {[
            { key: '' as const, label: t('filterAll') },
            { key: 'true' as const, label: t('preAnnotatedYes') },
            { key: 'false' as const, label: t('preAnnotatedNo') },
          ].map((opt) => (
            <TriageOptionButton
              key={opt.key || 'all'}
              type="button"
              $active={urlPreAnnotated === opt.key}
              onClick={() => {
                handlePreAnnotatedFilter(opt.key);
                close();
              }}
            >
              <span>{opt.label}</span>
            </TriageOptionButton>
          ))}
        </TriageMenuWrapper>
      ),
      render: (value: boolean, record) => {
        const sampleNames = _.get(record, 'sample_names');

        if (sampleNames) {
          return '';
        }

        return value ? t('yes') : '';
      },
    },
    {
      title: t('annotationState'),
      dataIndex: 'state',
      key: 'state',
      align: 'left',
      width: 120,
      filtered: Boolean(urlState),
      filterDropdownOpen: stateDropdownOpen,
      onFilterDropdownOpenChange: setStateDropdownOpen,
      filterIcon: (filtered) => (
        <Tooltip title={t('filterStateTitle') ?? undefined}>
          <SearchTriggerIcon $active={filtered} aria-label={t('filterStateTitle') ?? 'Filter by annotation status'}>
            <FilterOutlined />
          </SearchTriggerIcon>
        </Tooltip>
      ),
      filterDropdown: ({ close }) => (
        <TriageMenuWrapper>
          <TriageOptionButton
            type="button"
            $active={urlState === ''}
            onClick={() => {
              handleStateFilter('');
              close();
            }}
          >
            <span>{t('filterAll')}</span>
          </TriageOptionButton>
          {[
            { key: SampleState.NEW, status: 'new' as const },
            { key: SampleState.DONE, status: 'done' as const },
            { key: SampleState.SKIPPED, status: 'skipped' as const },
          ].map((opt) => (
            <TriageOptionButton
              key={opt.key}
              type="button"
              $active={urlState === opt.key}
              onClick={() => {
                handleStateFilter(opt.key);
                close();
              }}
            >
              <TaskStatusComponent status={opt.status} />
            </TriageOptionButton>
          ))}
        </TriageMenuWrapper>
      ),
      render: (text, record) => {
        if ((record as PreAnnotationFileResponse).sample_names) {
          return '-';
        }

        if (!isTaskReadyToAnnotate) {
          return '-';
        }

        return <TaskStatusComponent status={_.lowerCase(text) as TaskStatusProps['status']} />;
      },
      sorter: true,
    },
    {
      title: t('annotationCount'),
      dataIndex: 'annotated_count',
      key: 'annotated_count',
      align: 'left',
      render: (_unused, record) => {
        const sampleNames = _.get(record, 'sample_names');

        if (sampleNames) {
          return '';
        }

        return getAnnotationCount((record as SampleResponse)?.data?.result);
      },
      sorter: true,
      width: 90,
    },
    {
      title: t('updaters'),
      dataIndex: 'updaters',
      key: 'updaters',
      align: 'center',
      render: (updaters: TaskSampleUser[], record) => {
        const sampleNames = _.get(record, 'sample_names');

        if (sampleNames) {
          return '-';
        }

        if (!isTaskReadyToAnnotate) {
          return '-';
        }

        if (!updaters || updaters.length === 0) {
          return '-';
        }

        if (updaters.length === 1) {
          return <UserAvatar user={updaters[0]} />;
        }

        return (
          <Button type="text" style={{ padding: '0.25rem', cursor: 'default' }}>
            <FlexLayout items="center" gap=".5rem">
              <Avatar.Group>
                {updaters?.slice(0, 3).map((updater, index) => (
                  <UserAvatar key={index} user={updater} />
                ))}
              </Avatar.Group>
              {updaters.length > 3 && <span>{updaters.length}</span>}
              <Popover
                title={null}
                arrow={false}
                placement="bottom"
                content={
                  <FlexLayout flex="column" gap="1rem">
                    {updaters.map((updater) => (
                      <UserAvatar
                        key={updater.user_id}
                        user={updater}
                        showTooltip={false}
                        shortName={false}
                        style={{ backgroundColor: 'var(--color-primary)', color: '#fff' }}
                      />
                    ))}
                  </FlexLayout>
                }
              >
                <DownOutlined />
              </Popover>
            </FlexLayout>
          </Button>
        );
      },
    },
    {
      title: t('updatedAt'),
      dataIndex: 'updated_at',
      key: 'updated_at',
      align: 'left',
      sorter: true,
      render: (updated_at, record) => {
        const sampleNames = _.get(record, 'sample_names');

        if (sampleNames) {
          return '-';
        }

        if (!isTaskReadyToAnnotate) {
          return '';
        }

        return formatter.format('dateTime', new Date(updated_at), { style: 'YYYY-MM-DD HH:mm' });
      },
    },
    {
      title: '',
      dataIndex: 'option',
      key: 'option',
      width: 140,
      align: 'center',
      fixed: 'right',
      render: (x, record) => {
        const sampleNames = _.get(record, 'sample_names');

        if (record.id !== enterRowId) {
          return '';
        }

        if (sampleNames) {
          return (
            <FlexLayout items="center">
              <Button type="link" onClick={() => downloadFromUrl(record.url, record?.filename)}>
                {t('download')}
              </Button>
              {isMeTheCreator && (
                <Popconfirm title={t('deleteConfirm')} onConfirm={() => handleDeleteJsonl(record.id!)}>
                  <Button type="link" danger>
                    {t('delete')}
                  </Button>
                </Popconfirm>
              )}
            </FlexLayout>
          );
        }

        return (
          <FlexLayout items="center" gap="0.5rem">
            {isTaskReadyToAnnotate && (
              <Link to={`/tasks/${taskId}/samples/${record.id}`}>
                <Button type="link">{t('startAnnotate')}</Button>
              </Link>
            )}
            {isMeTheCreator && (
              <Popconfirm title={t('deleteConfirm')} onConfirm={() => handleDeleteSample([record.id!])}>
                <Button type="link" danger>
                  {t('delete')}
                </Button>
              </Popconfirm>
            )}
          </FlexLayout>
        );
      },
    },
  ];

  const rowSelection: TableProps<SampleResponse>['rowSelection'] = {
    columnWidth: 58,
    selectedRowKeys: selectedSampleIds,
    onChange: (selectedKeys) => {
      setSelectedSampleIds(selectedKeys);
    },
  };

  const handleTableChange: TableProps<SampleResponse>['onChange'] = (pagination, filters, sorter) => {
    if (!_.isEmpty(pagination)) {
      searchParams.set('page', `${pagination.current}`);
      searchParams.set('size', `${pagination.pageSize}`);
    }

    if (sorter && !Array.isArray(sorter) && sorter.field) {
      let sortValue = '';
      // @ts-ignore
      switch (sorter.order) {
        case 'ascend':
          sortValue = 'asc';
          break;
        case 'descend':
          sortValue = 'desc';
          break;
        case undefined:
          sortValue = 'desc';
          break;
      }
      searchParams.set('sort', `${_.get(sorter, 'field')}:${sortValue}`);
    } else if (!sorter) {
      searchParams.delete('sort');
    }

    setSearchParams(searchParams);
  };
  const handlePaginationChange = (page: number, pageSize: number) => {
    searchParams.set('page', `${page}`);
    searchParams.set('size', `${pageSize}`);
    setSearchParams(searchParams);
  };

  const onMouseEnterRow = (rowId: any) => {
    setEnterRowId(rowId);
  };
  const onRow = (record: any) => {
    return {
      onMouseLeave: () => setEnterRowId(undefined),
      onMouseOver: () => {
        onMouseEnterRow(record.id);
      },
    };
  };

  useLayoutEffect(() => {
    if (task?.media_type !== MediaType.AUDIO) {
      return;
    }

    const handleOnPlay = (e: Event) => {
      const audios = document.getElementsByTagName('audio');
      // 使当前只有一条音频在播放
      for (let i = 0, len = audios.length; i < len; i++) {
        if (audios[i] !== e.target) {
          (audios[i] as HTMLAudioElement).pause();
        }
      }
    };

    document.addEventListener('play', handleOnPlay, true);

    return () => {
      document.removeEventListener('play', handleOnPlay, true);
    };
  }, [task?.media_type]);

  const filteredPreAnnotations = useMemo(() => {
    if (!preAnnotations || urlState || urlPreAnnotated === 'false') {
      return [];
    }
    if (!urlFilename) {
      return preAnnotations;
    }
    const keyword = urlFilename.toLowerCase();
    return preAnnotations.filter((item: PreAnnotationFileResponse) =>
      (item.filename ?? '').toLowerCase().includes(keyword),
    );
  }, [preAnnotations, urlFilename, urlPreAnnotated, urlState]);

  const data = useMemo(() => {
    return [...filteredPreAnnotations, ...(samples ?? [])];
  }, [filteredPreAnnotations, samples]);

  const selectedRealSampleIds = useMemo(() => {
    return data
      .filter((record) => selectedSampleIds.includes(record.id) && !_.get(record, 'sample_names'))
      .map((record) => record.id!)
      .filter((id): id is number => typeof id === 'number');
  }, [data, selectedSampleIds]);

  useEffect(() => {
    if (selectedRealSampleIds.length === 0 && batchScope === 'selected') {
      setBatchScope('all');
    }
  }, [batchScope, selectedRealSampleIds.length]);

  const handleOpenBatchPopover = useCallback(
    (open: boolean) => {
      setBatchPopoverOpen(open);
      if (open) {
        setBatchScope(selectedRealSampleIds.length > 0 ? 'selected' : 'all');
      }
    },
    [selectedRealSampleIds.length],
  );

  const handleBatchAutoLabel = useCallback(async () => {
    if (!taskId) return;
    setBatchPopoverOpen(false);
    setIsBatchLabeling(true);
    try {
      const trimmedPrompt = aiSettings.prompt.trim();
      const targetSampleIds =
        batchScope === 'selected' && selectedRealSampleIds.length > 0 ? selectedRealSampleIds : undefined;
      const response = await createAutoLabelJob(taskId, {
        filter_by_labels: aiSettings.filterByLabels,
        overwrite: aiSettings.overwrite,
        sample_ids: targetSampleIds,
        box_threshold: aiSettings.boxThreshold,
        epsilon: aiSettings.epsilon,
        prompt: trimmedPrompt ? trimmedPrompt : undefined,
      });
      const job = response.data;
      message.success(t('batchAutoLabelStarted'));
      startPollingJob(job);
    } catch (error: any) {
      setIsBatchLabeling(false);
      const msg = error?.response?.data?.msg;
      message.error(msg || t('aiAutoLabelFailed'));
    }
  }, [
    aiSettings.boxThreshold,
    aiSettings.epsilon,
    aiSettings.filterByLabels,
    aiSettings.overwrite,
    aiSettings.prompt,
    batchScope,
    selectedRealSampleIds,
    startPollingJob,
    t,
    taskId,
  ]);

  const handleCancelBatchJob = useCallback(async () => {
    if (!taskId || !activeJob) return;
    setIsCancellingJob(true);
    try {
      const resp = await cancelAutoLabelJob(taskId, activeJob.id);
      stopPolling();
      setIsBatchLabeling(false);
      setActiveJob(resp.data);
      message.info(t('batchAutoLabelCancelled'));
      revalidator.revalidate();
    } catch (error: any) {
      const msg = error?.response?.data?.msg;
      message.error(msg || t('aiAutoLabelFailed'));
    } finally {
      setIsCancellingJob(false);
    }
  }, [activeJob, revalidator, stopPolling, t, taskId]);

  const handleRetryBatchJob = useCallback(async () => {
    if (!taskId || !activeJob) return;
    setIsRetryingJob(true);
    try {
      const resp = await retryAutoLabelJob(taskId, activeJob.id);
      message.success(t('batchAutoLabelRetried'));
      startPollingJob(resp.data);
    } catch (error: any) {
      const msg = error?.response?.data?.msg;
      message.error(msg || t('aiAutoLabelFailed'));
    } finally {
      setIsRetryingJob(false);
    }
  }, [activeJob, startPollingJob, t, taskId]);

  const matchedCount = (metaData?.total ?? 0) + filteredPreAnnotations.length;

  const stateChipLabel = useMemo(() => {
    if (urlState === SampleState.DONE) {
      return t('annotated');
    }
    if (urlState === SampleState.NEW) {
      return t('new');
    }
    if (urlState === SampleState.SKIPPED) {
      return t('skipped');
    }
    return '';
  }, [t, urlState]);

  const handleBatchDelete = useCallback(async () => {
    const selectedRecords = data.filter((record) => selectedSampleIds.includes(record.id));
    const sampleIds = selectedRecords
      .filter((record) => !_.get(record, 'sample_names'))
      .map((record) => record.id!);
    const preAnnotationFileIds = selectedRecords
      .filter((record) => _.get(record, 'sample_names'))
      .map((record) => record.id!);

    if (sampleIds.length > 0) {
      await deleteSamples({ task_id: taskId }, { sample_ids: sampleIds });
    }

    for (const file_id of preAnnotationFileIds) {
      await deletePreAnnotationFile({ task_id: taskId, file_id });
    }

    setSelectedSampleIds([]);
    message.success(t('filesDeleted', { total: selectedRecords.length }));
    revalidator.revalidate();
  }, [data, selectedSampleIds, taskId, t, revalidator]);

  return (
    <FlexLayout flex="column" full gap="2rem">
      <HeaderWrapper flex items="center">
        <FlexLayout.Content full>
          <BlockContainer>
            {isTaskReadyToAnnotate ? <Statistical /> : <GoToEditTask taskStatus={taskStatus} />}
          </BlockContainer>
        </FlexLayout.Content>
      </HeaderWrapper>

      <FlexLayout.Content scroll>
        <FlexLayout justify="space-between" flex="column" gap="1rem" padding="0 1.5rem 1.5rem">
          <StyledTable
            columns={columns}
            dataSource={data}
            pagination={false}
            rowKey={(record) => record.id!}
            rowSelection={rowSelection}
            onRow={onRow}
            onChange={handleTableChange}
            title={
              hasActiveFilters
                ? () => (
                    <FlexLayout justify="space-between" items="center" gap="0.75rem">
                      <FlexLayout items="center" gap="0.5rem" style={{ minWidth: 0, flexWrap: 'wrap' }}>
                        <FilterOutlined style={{ color: 'var(--color-primary)' }} />
                        <span style={{ color: 'var(--color-text-secondary)', whiteSpace: 'nowrap' }}>
                          {t('activeFiltersLabel')}
                        </span>
                        {urlFilename && (
                          <Tag
                            color="processing"
                            closable
                            style={{ marginInlineEnd: 0 }}
                            onClose={(e) => {
                              e.preventDefault();
                              handleFilenameSearch('');
                            }}
                          >
                            <FilterKeywordText
                              title={urlFilename}
                              onClick={() => handleFilterDropdownOpenChange(true)}
                            >
                              {urlFilename}
                            </FilterKeywordText>
                          </Tag>
                        )}
                        {urlState && (
                          <Tag
                            color="blue"
                            closable
                            style={{ marginInlineEnd: 0 }}
                            onClose={(e) => {
                              e.preventDefault();
                              handleStateFilter('');
                            }}
                          >
                            {t('stateFilterChip', { value: stateChipLabel })}
                          </Tag>
                        )}
                        {urlPreAnnotated && (
                          <Tag
                            color="purple"
                            closable
                            style={{ marginInlineEnd: 0 }}
                            onClose={(e) => {
                              e.preventDefault();
                              handlePreAnnotatedFilter('');
                            }}
                          >
                            {t('preAnnotatedFilterChip', {
                              value: urlPreAnnotated === 'true' ? t('preAnnotatedYes') : t('preAnnotatedNo'),
                            })}
                          </Tag>
                        )}
                        <span style={{ color: 'var(--color-text-tertiary)', fontSize: '0.8125rem', whiteSpace: 'nowrap' }}>
                          {t('filenameFilterMatchCount', { count: matchedCount })}
                        </span>
                      </FlexLayout>
                      <Button
                        type="link"
                        size="small"
                        style={{ padding: 0, height: 'auto', flexShrink: 0 }}
                        onClick={handleClearAllFilters}
                      >
                        {t('clearSearch')}
                      </Button>
                    </FlexLayout>
                  )
                : undefined
            }
            locale={
              hasActiveFilters
                ? {
                    emptyText: (
                      <Empty
                        image={Empty.PRESENTED_IMAGE_SIMPLE}
                        description={
                          urlFilename && !urlState && !urlPreAnnotated
                            ? t('noMatchingSamples', { filename: urlFilename })
                            : t('noFilteredSamples')
                        }
                      >
                        <Button type="link" onClick={handleClearAllFilters}>
                          {t('clearSearch')}
                        </Button>
                      </Empty>
                    ),
                  }
                : undefined
            }
          />
          <FlexLayout justify="space-between">
            <FlexLayout.Item gap="0.5rem" flex items="center">
              <ExportPortal
                taskId={+taskId!}
                sampleIds={selectedSampleIds}
                mediaType={task!.media_type!}
                tools={task?.config?.tools}
              >
                <Button type="link" disabled={selectedSampleIds.length === 0}>
                  {t('batchExport')}
                </Button>
              </ExportPortal>
              {isMeTheCreator && (
                <Popconfirm
                  title={t('batchDeleteConfirm', { total: selectedSampleIds.length })}
                  onConfirm={handleBatchDelete}
                  disabled={selectedSampleIds.length === 0}
                >
                  <Button type="link" danger disabled={selectedSampleIds.length === 0}>
                    {t('batchDelete')}
                  </Button>
                </Popconfirm>
              )}
              {task?.media_type === MediaType.IMAGE && (
                <Popover
                  trigger="click"
                  placement="topLeft"
                  open={batchPopoverOpen}
                  onOpenChange={handleOpenBatchPopover}
                  content={
                    <div style={{ width: 296, display: 'flex', flexDirection: 'column', gap: 12 }}>
                      <strong style={{ fontSize: 13 }}>{t('batchAutoLabelConfigTitle')}</strong>
                      <div style={{ display: 'flex', flexDirection: 'column', gap: 6 }}>
                        <span style={{ fontSize: 12, color: 'rgba(0, 0, 0, 0.72)' }}>{t('batchAutoLabelScope')}</span>
                        <Radio.Group
                          size="small"
                          value={batchScope}
                          onChange={(e) => setBatchScope(e.target.value)}
                        >
                          <Radio.Button value="all">{t('batchAutoLabelScopeAll')}</Radio.Button>
                          <Radio.Button value="selected" disabled={selectedRealSampleIds.length === 0}>
                            {t('batchAutoLabelScopeSelected', { count: selectedRealSampleIds.length })}
                          </Radio.Button>
                        </Radio.Group>
                      </div>
                      <AiSettingsFields
                        settings={aiSettings}
                        onChange={handleChangeAiSettings}
                        showOverwrite
                      />
                      <Button
                        type="primary"
                        size="small"
                        block
                        onClick={handleBatchAutoLabel}
                        loading={isBatchLabeling}
                        disabled={isBatchLabeling}
                        data-testid="batch-ai-start-btn"
                      >
                        {t('batchAutoLabelStart')}
                      </Button>
                    </div>
                  }
                >
                  <Button
                    type="link"
                    disabled={isBatchLabeling}
                    loading={isBatchLabeling}
                    data-testid="batch-ai-trigger-btn"
                  >
                    {t('batchAutoLabel')}
                  </Button>
                </Popover>
              )}
              {activeJob && (
                <FlexLayout items="center" gap="0.5rem">
                  <Progress
                    percent={
                      activeJob.sample_count > 0
                        ? Math.round((activeJob.processed_count / activeJob.sample_count) * 100)
                        : 0
                    }
                    size="small"
                    status={
                      activeJob.status === 'FAILED' || activeJob.failed_count > 0
                        ? 'exception'
                        : isJobActiveStatus(activeJob.status)
                          ? 'active'
                          : 'normal'
                    }
                    style={{ width: 190, display: 'inline-flex', marginBottom: 0 }}
                    format={() => (
                      <FlexLayout items="center" gap="0.4rem">
                        <span>
                          {activeJob.success_count}{' '}
                          <CheckCircleFilled style={{ color: 'var(--color-success)' }} />
                        </span>
                        <span>
                          {activeJob.failed_count}{' '}
                          <CloseCircleFilled style={{ color: 'var(--color-error)' }} />
                        </span>
                        <span>/ {activeJob.sample_count}</span>
                      </FlexLayout>
                    )}
                  />
                  {activeJob.status === 'CANCELLED' && (
                    <Tag color="default" style={{ marginInlineEnd: 0 }}>
                      {t('batchAutoLabelJobStatusCancelled')}
                    </Tag>
                  )}
                  {isJobActiveStatus(activeJob.status) && (
                    <Button
                      size="small"
                      type="link"
                      danger
                      icon={<StopOutlined />}
                      loading={isCancellingJob}
                      onClick={handleCancelBatchJob}
                      data-testid="batch-ai-cancel-btn"
                    >
                      {t('batchAutoLabelCancel')}
                    </Button>
                  )}
                  {canRetryBatchJob(activeJob) && (
                    <Button
                      size="small"
                      type="link"
                      icon={<ReloadOutlined />}
                      loading={isRetryingJob}
                      onClick={handleRetryBatchJob}
                      data-testid="batch-ai-retry-btn"
                    >
                      {t('batchAutoLabelRetry')}
                    </Button>
                  )}
                  {!isJobActiveStatus(activeJob.status) && (
                    <Button
                      size="small"
                      type="text"
                      icon={<CloseOutlined />}
                      onClick={() => setActiveJob(null)}
                    />
                  )}
                </FlexLayout>
              )}
            </FlexLayout.Item>
            <Pagination
              current={parseInt(searchParams.get('page') || '1')}
              pageSize={parseInt(searchParams.get('size') || '10')}
              total={metaData?.total}
              showSizeChanger
              showQuickJumper
              onChange={handlePaginationChange}
            />
          </FlexLayout>
        </FlexLayout>
      </FlexLayout.Content>
    </FlexLayout>
  );
};

export default Samples;
