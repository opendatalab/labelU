import React, { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react';
import { Link, useParams, useRevalidator, useRouteLoaderData, useSearchParams } from 'react-router-dom';
import type { ColumnsType, TableProps } from 'antd/es/table';
import type { InputRef } from 'antd';
import { Table, Pagination, Button, Popconfirm, Tag, Tooltip, Avatar, Popover, Progress, Input, Empty, message } from 'antd';
import { VideoCard, FlexLayout } from '@labelu/components-react';
import _ from 'lodash-es';
import formatter from '@labelu/formatter';
import styled from 'styled-components';
import {
  CheckCircleFilled,
  CloseCircleFilled,
  DownOutlined,
  QuestionCircleOutlined,
  SearchOutlined,
} from '@ant-design/icons';
import { useTranslation } from '@labelu/i18n';

import type { PreAnnotationFileResponse, SampleResponse } from '@/api/types';
import { MediaType, TaskStatus } from '@/api/types';
import ExportPortal from '@/components/ExportPortal';
import type { TaskLoaderResult } from '@/loaders/task.loader';
import BlockContainer from '@/layouts/BlockContainer';
import { downloadFromUrl } from '@/utils';
import { deletePreAnnotationFile } from '@/api/services/preAnnotations';
import { deleteSamples, createAutoLabelJob, getAutoLabelJobStatus } from '@/api/services/samples';
import { UserAvatar } from '@/components/UserAvatar';
import useMe from '@/hooks/useMe';

import type { TaskStatusProps } from './components/Statistical';
import Statistical, { TaskStatus as TaskStatusComponent } from './components/Statistical';
import GoToEditTask from './components/GoToEditTask';
import type { TaskSampleUser } from '../../hooks/useSampleWs';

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

const TextPreviewWrapper = styled.div`
  width: 220px;
  max-height: 70px;
  overflow: hidden;
  font-size: 12px;
  line-height: 1.6;
  color: #666;
  word-break: break-all;
`;

function TextPreview({ url }: { url?: string }) {
  const [summary, setSummary] = useState('');

  useEffect(() => {
    let cancelled = false;
    setSummary('');
    if (!url) {
      return;
    }
    fetch(url)
      .then((res) => (res.ok ? res.text() : ''))
      .then((content) => {
        if (!cancelled) {
          setSummary(content.replace(/\s+/g, ' ').trim().slice(0, 120));
        }
      })
      .catch(() => undefined);
    return () => {
      cancelled = true;
    };
  }, [url]);

  return <TextPreviewWrapper>{summary || '-'}</TextPreviewWrapper>;
}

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
  const [filenameInput, setFilenameInput] = useState(urlFilename);
  const [filterDropdownOpen, setFilterDropdownOpen] = useState(false);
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

  // Batch auto-label state
  const [batchProgress, setBatchProgress] = useState<{
    processed: number;
    total: number;
    success: number;
    failed: number;
  } | null>(null);
  const [isBatchLabeling, setIsBatchLabeling] = useState(false);
  const pollTimerRef = useRef<ReturnType<typeof setInterval> | null>(null);

  const stopPolling = useCallback(() => {
    if (pollTimerRef.current) {
      clearInterval(pollTimerRef.current);
      pollTimerRef.current = null;
    }
  }, []);

  const handleBatchAutoLabel = useCallback(async () => {
    if (!taskId) return;
    setIsBatchLabeling(true);
    try {
      const filterByLabels = localStorage.getItem('ai_filter_by_labels') !== 'false';
      const response = await createAutoLabelJob(taskId, { filter_by_labels: filterByLabels });
      const job = response.data;
      setBatchProgress({ processed: 0, total: job.sample_count, success: 0, failed: 0 });
      message.success(t('batchAutoLabelStarted'));

      // Start polling
      pollTimerRef.current = setInterval(async () => {
        try {
          const statusResp = await getAutoLabelJobStatus(taskId, job.id);
          const s = statusResp.data;
          setBatchProgress({
            processed: s.processed_count,
            total: s.sample_count,
            success: s.success_count,
            failed: s.failed_count,
          });

          if (s.status === 'COMPLETED' || s.status === 'FAILED') {
            stopPolling();
            setIsBatchLabeling(false);
            message.success(t('batchAutoLabelCompleted', { success: s.success_count, failed: s.failed_count }));
            revalidator.revalidate();
            setTimeout(() => setBatchProgress(null), 3000);
          }
        } catch {
          stopPolling();
          setIsBatchLabeling(false);
          setBatchProgress(null);
        }
      }, 2500);
    } catch (error: any) {
      setIsBatchLabeling(false);
      const msg = error?.response?.data?.msg;
      message.error(msg || t('aiAutoLabelFailed'));
    }
  }, [taskId, t, revalidator, stopPolling]);

  useEffect(() => {
    return () => stopPolling();
  }, [stopPolling]);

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
        } else if (task!.media_type === MediaType.TEXT) {
          return <TextPreview url={data?.url} />;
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
      width: 90,
      render: (text, record) => {
        if (record.file?.filename?.endsWith('.jsonl')) {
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

        let result = 0;
        const resultJson = record?.data?.result ? JSON.parse(record?.data?.result) : {};
        for (const key in resultJson) {
          if (key.indexOf('Tool') > -1 && key !== 'textTool' && key !== 'tagTool') {
            const tool = resultJson[key];
            if (!tool.result) {
              let _temp = 0;
              if (tool.length) {
                _temp = tool.length;
              }
              result = result + _temp;
            } else {
              result = result + tool.result.length;
            }
          }
        }
        return result;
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
    if (!preAnnotations) {
      return [];
    }
    if (!urlFilename) {
      return preAnnotations;
    }
    const keyword = urlFilename.toLowerCase();
    return preAnnotations.filter((item: PreAnnotationFileResponse) =>
      (item.filename ?? '').toLowerCase().includes(keyword),
    );
  }, [preAnnotations, urlFilename]);

  const data = useMemo(() => {
    return [...filteredPreAnnotations, ...(samples ?? [])];
  }, [filteredPreAnnotations, samples]);

  const matchedCount = (metaData?.total ?? 0) + filteredPreAnnotations.length;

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
              urlFilename
                ? () => (
                    <FlexLayout justify="space-between" items="center" gap="0.75rem">
                      <FlexLayout items="center" gap="0.5rem" style={{ minWidth: 0 }}>
                        <SearchOutlined style={{ color: 'var(--color-primary)' }} />
                        <span style={{ color: 'var(--color-text-secondary)', whiteSpace: 'nowrap' }}>
                          {t('filenameFilterLabel')}
                        </span>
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
                        <span style={{ color: 'var(--color-text-tertiary)', fontSize: '0.8125rem', whiteSpace: 'nowrap' }}>
                          {t('filenameFilterMatchCount', { count: matchedCount })}
                        </span>
                      </FlexLayout>
                      <Button
                        type="link"
                        size="small"
                        style={{ padding: 0, height: 'auto', flexShrink: 0 }}
                        onClick={() => handleFilenameSearch('')}
                      >
                        {t('clearSearch')}
                      </Button>
                    </FlexLayout>
                  )
                : undefined
            }
            locale={
              urlFilename
                ? {
                    emptyText: (
                      <Empty
                        image={Empty.PRESENTED_IMAGE_SIMPLE}
                        description={t('noMatchingSamples', { filename: urlFilename })}
                      >
                        <Button type="link" onClick={() => handleFilenameSearch('')}>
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
                <Button type="link" onClick={handleBatchAutoLabel} disabled={isBatchLabeling} loading={isBatchLabeling}>
                  {t('batchAutoLabel')}
                </Button>
              )}
              {batchProgress && (
                <Progress
                  percent={Math.round((batchProgress.processed / batchProgress.total) * 100)}
                  size="small"
                  status={batchProgress.failed > 0 ? 'exception' : 'active'}
                  style={{ width: 200, display: 'inline-flex' }}
                  format={() => (
                    <FlexLayout items="center" gap="0.5rem">
                      <span>
                        {batchProgress.success} <CheckCircleFilled style={{ color: 'var(--color-success)' }} />
                      </span>
                      <span>
                        {batchProgress.failed} <CloseCircleFilled style={{ color: 'var(--color-error)' }} />
                      </span>
                      <span>/ {batchProgress.total}</span>
                    </FlexLayout>
                  )}
                />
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
