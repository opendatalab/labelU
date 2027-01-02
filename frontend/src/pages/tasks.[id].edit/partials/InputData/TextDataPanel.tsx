import { useCallback, useContext, useMemo, useState } from 'react';
import type { TableColumnType } from 'antd';
import { Button, Input, Popconfirm, Table, Tag, Tooltip, message } from 'antd';
import { DeleteOutlined, FileTextOutlined, ImportOutlined, QuestionCircleOutlined, RedoOutlined, UploadOutlined } from '@ant-design/icons';
import { FlexLayout } from '@labelu/components-react';
import { useRevalidator } from 'react-router-dom';
import { useTranslation } from '@labelu/i18n';
import _ from 'lodash-es';
import formatter from '@labelu/formatter';
import { v4 as uuid4 } from 'uuid';

import IconText from '@/components/IconText';
import type { StatusType } from '@/components/Status';
import Status from '@/components/Status';
import { ReactComponent as FileIcon } from '@/assets/svg/file.svg';
import { ReactComponent as UploadBg } from '@/assets/svg/upload-bg.svg';
import NativeUpload from '@/components/NativeUpload';
import { useUploadFileMutation } from '@/api/mutations/attachment';
import { deleteFile } from '@/api/services/task';
import { createPreAnnotations } from '@/api/services/preAnnotations';
import { getSamples } from '@/api/services/samples';
import { detectTextFileKind } from '@/api/services/textFileKind';
import type { TextFileKind } from '@/api/services/textFileKind';
import {
  buildSampleDataFile,
  buildSamplePreAnnotationFile,
  importTextDataset,
  saveBlob,
} from '@/api/services/textAnnotation';

import { TaskCreationContext } from '../../taskCreation.context';
import { ButtonWrapper, Left, Right, Spot, UploadArea } from './style';
import { UploadStatus } from './utils';

interface TextQueuedFile {
  uid: string;
  name: string;
  size: number;
  status: UploadStatus;
  reason?: string;
  kind: TextFileKind;
  file: File;
  attachmentId?: number;
  url?: string;
  imported?: number;
}

const DATA_ACCEPT = '.txt,.jsonl,.xlsx';
const DATA_EXTENSIONS = ['.txt', '.jsonl', '.xlsx'];
const PRE_ANNOTATION_ACCEPT = '.jsonl,.json';
const PRE_ANNOTATION_EXTENSIONS = ['.jsonl', '.json'];

/**
 * 文本任务数据导入面板：与图片/音频/视频保持一致的“上传区 + 上传队列”交互，
 * 数据文件为 .txt/.jsonl/.xlsx，预标注文件为 .jsonl/.json（上传后即导入为样本）。
 */
const TextDataPanel = () => {
  const { task } = useContext(TaskCreationContext);
  const { t } = useTranslation();
  const revalidator = useRevalidator();
  const uploadMutation = useUploadFileMutation();
  const [queue, setQueue] = useState<TextQueuedFile[]>([]);
  const [manualText, setManualText] = useState('');
  const [savingManual, setSavingManual] = useState(false);

  const taskId = task?.id;

  const statusTextMapping = useMemo(
    () => ({
      [UploadStatus.Uploading]: t('uploading'),
      [UploadStatus.Waiting]: t('uploadPending'),
      [UploadStatus.Success]: t('uploadSuccess'),
      [UploadStatus.Fail]: t('uploadFailed'),
      [UploadStatus.Error]: t('parseError'),
    }),
    [t],
  );

  const amountMapping = useMemo(() => {
    let succeeded = 0;
    let failed = 0;
    let uploading = 0;

    for (const item of queue) {
      if (item.status === UploadStatus.Success) {
        succeeded += 1;
      } else if (item.status === UploadStatus.Fail || item.status === UploadStatus.Error) {
        failed += 1;
      } else {
        uploading += 1;
      }
    }

    return { succeeded, failed, uploading };
  }, [queue]);

  const patchItem = useCallback((uid: string, patch: Partial<TextQueuedFile>) => {
    setQueue((pre) => pre.map((item) => (item.uid === uid ? { ...item, ...patch } : item)));
  }, []);

  const runImport = useCallback(
    async (items: TextQueuedFile[]) => {
      if (!taskId) {
        return;
      }
      let succeed = 0;
      let failed = 0;

      for (const item of items) {
        patchItem(item.uid, { status: UploadStatus.Uploading, reason: undefined });
        let uploadedAttachmentId: number | undefined;
        try {
          const uploadRes = await uploadMutation.mutateAsync({ task_id: taskId, file: item.file });
          const attachment = (uploadRes as any)?.data;
          if (!attachment?.id) {
            throw new Error('upload failed');
          }
          uploadedAttachmentId = attachment.id;
          const importRes =
            item.kind === 'preAnnotation'
              ? await createPreAnnotations(taskId, [{ file_id: attachment.id }])
              : await importTextDataset(taskId, attachment.id);
          const imported = item.kind === 'data' ? (importRes as any)?.data?.imported ?? 0 : undefined;
          patchItem(item.uid, {
            status: UploadStatus.Success,
            attachmentId: attachment.id,
            url: attachment.url,
            imported,
          });
          succeed += 1;
        } catch (e: any) {
          const reason = e?.response?.data?.msg || e?.message || '';
          if (uploadedAttachmentId) {
            try {
              await deleteFile({ task_id: taskId }, { attachment_ids: [uploadedAttachmentId] });
            } catch {
              // Preserve the original import error; the queue still allows manual deletion/retry.
            }
          }
          patchItem(item.uid, { status: UploadStatus.Fail, reason });
          failed += 1;
        }
      }

      if (succeed > 0) {
        message.success('' + succeed + ' ' + t('filesUploaded'));
        revalidator.revalidate();
      }
      if (failed > 0) {
        message.error('' + failed + ' ' + t('filesFailed'));
      }
    },
    [patchItem, revalidator, t, taskId, uploadMutation],
  );

  const handleFilesChange = useCallback(
    async (files: File[], kind: TextFileKind) => {
      if (!taskId) {
        return;
      }
      const extensions = kind === 'data' ? DATA_EXTENSIONS : PRE_ANNOTATION_EXTENSIONS;
      const valid = files.filter((file) =>
        extensions.some((ext) => file.name.toLowerCase().endsWith(ext)),
      );
      if (valid.length !== files.length) {
        message.error(t('fileTypeTips') + extensions.join(' / '));
      }
      if (!valid.length) {
        return;
      }
      const items: TextQueuedFile[] = await Promise.all(
        valid.map(async (file) => ({
          uid: uuid4(),
          name: file.name,
          size: file.size,
          status: UploadStatus.Waiting,
          kind: kind === 'data' ? await detectTextFileKind(file) : kind,
          file,
        })),
      );
      setQueue((pre) => [...pre, ...items]);
      void runImport(items);
    },
    [runImport, t, taskId],
  );

  const handleReupload = useCallback(
    (item: TextQueuedFile) => {
      void runImport([item]);
    },
    [runImport],
  );

  const handleDelete = useCallback(
    async (item: TextQueuedFile) => {
      // 已成功导入的样本引用各自的 txt 附件，删除数据集附件不影响样本
      if (item.attachmentId && taskId) {
        try {
          await deleteFile({ task_id: taskId }, { attachment_ids: [item.attachmentId] });
        } catch {
          // 附件可能已被清理，忽略
        }
      }
      setQueue((pre) => pre.filter((x) => x.uid !== item.uid));
      message.success(t('fileDeleted'));
    },
    [t, taskId],
  );

  const handleDownloadDataSample = () => {
    saveBlob(buildSampleDataFile(), 'sample_text_dataset.jsonl');
  };

  const handleDownloadPreAnnotationSample = async () => {
    if (!taskId) {
      return;
    }
    const samples = await getSamples({ task_id: taskId, page: 1, size: 1000 });
    const sample = samples.data.find((item) => !item.is_pre_annotated);
    if (!sample) {
      message.warning(t('textPreAnnotationSampleUnavailable'));
      return;
    }
    saveBlob(buildSamplePreAnnotationFile(sample.file.filename), 'sample_pre_annotation_text.jsonl');
  };

  const handleManualImport = async () => {
    if (!taskId) {
      return;
    }
    const rows = manualText
      .split('\n')
      .map((line) => line.trim())
      .filter(Boolean);
    if (!rows.length) {
      message.warning(t('textManualEmpty'));
      return;
    }
    setSavingManual(true);
    try {
      const blob = new Blob([rows.join('\n') + '\n'], { type: 'text/plain' });
      const file = new File([blob], `manual-${Date.now()}.txt`, { type: 'text/plain' });
      const uploadRes = await uploadMutation.mutateAsync({ task_id: taskId, file });
      const attachment = (uploadRes as any)?.data;
      if (!attachment?.id) {
        throw new Error('upload failed');
      }
      const importRes = await importTextDataset(taskId, attachment.id);
      const imported = (importRes as any)?.data?.imported ?? rows.length;
      message.success(t('textImportSuccess', { count: imported }));
      setManualText('');
      revalidator.revalidate();
    } catch (e: any) {
      message.error(e?.response?.data?.msg || e?.message || t('textImportFailed'));
    } finally {
      setSavingManual(false);
    }
  };

  const columns = useMemo(() => {
    return [
      {
        title: t('filename'),
        dataIndex: 'name',
        align: 'left',
        responsive: ['md', 'lg', 'sm'],
        key: 'name',
        render: (text: string, record: TextQueuedFile) => (
          <IconText icon={<FileIcon />}>
            <div>
              {formatter.format('ellipsis', text, { maxWidth: 360, type: 'tooltip' })}
              &nbsp;
              {record.kind === 'preAnnotation' && <Tag color="processing">{t('preAnnotation')}</Tag>}
              {typeof record.imported === 'number' && record.status === UploadStatus.Success && (
                <Tag color="green">{t('textImportedRows', { count: record.imported })}</Tag>
              )}
            </div>
          </IconText>
        ),
      },
      {
        title: 'Url',
        dataIndex: 'url',
        align: 'left',
        responsive: ['md', 'lg'],
        key: 'url',
        render: (text: string) =>
          text
            ? formatter.format('ellipsis', location.protocol + '//' + location.host + text, {
                maxWidth: 160,
                type: 'tooltip',
              })
            : '-',
      },
      {
        title: t('status'),
        dataIndex: 'status',
        align: 'left',
        responsive: ['md', 'lg', 'sm'],
        width: 160,
        key: 'status',
        render: (text: UploadStatus, record: TextQueuedFile) => (
          <FlexLayout.Item flex gap="0.5rem">
            <Status type={_.lowerCase(record.status) as StatusType} icon={<Spot />}>
              {statusTextMapping[text]}
            </Status>
            {record.reason && (
              <Tooltip title={record.reason}>
                <QuestionCircleOutlined />
              </Tooltip>
            )}
          </FlexLayout.Item>
        ),
      },
      {
        title: t('actions'),
        dataIndex: 'action',
        align: 'left',
        responsive: ['md', 'lg'],
        width: 160,
        key: 'action',
        render: (_text: string, record: TextQueuedFile) => (
          <>
            {record.status === UploadStatus.Fail && (
              <Tooltip title={t('reupload')}>
                <Button
                  type="link"
                  size="small"
                  style={{ width: 28, paddingInline: 0 }}
                  icon={<RedoOutlined />}
                  onClick={() => handleReupload(record)}
                />
              </Tooltip>
            )}
            <Popconfirm title={t('deleteConfirm')} onConfirm={() => void handleDelete(record)}>
              <Tooltip title={t('delete')}>
                <Button type="link" size="small" danger style={{ width: 28, paddingInline: 0 }} icon={<DeleteOutlined />} />
              </Tooltip>
            </Popconfirm>
          </>
        ),
      },
    ] as TableColumnType<TextQueuedFile>[];
  }, [t, statusTextMapping, handleReupload, handleDelete]);

  return (
    <>
      <Left flex="column" scroll>
        <h4>{t('filesUpload')}</h4>
        <UploadArea flex="column" gap="1rem" items="center">
          <UploadBg />
          <NativeUpload
            type="primary"
            icon={<FileTextOutlined />}
            directory={false}
            multiple={true}
            accept={DATA_ACCEPT}
            onChange={(files) => void handleFilesChange(files as unknown as File[], 'data')}
          >
            {t('textDatasetUpload')}
          </NativeUpload>
          <ButtonWrapper flex="column" items="center" gap="0.25rem">
            <div>
              {t('fileTypeSupportsInclude')}
              {DATA_EXTENSIONS.join(' / ')}
            </div>
            <Button type="link" size="small" onClick={handleDownloadDataSample}>
              {t('sampleDataFileDownload')}
            </Button>
          </ButtonWrapper>
        </UploadArea>
        <h4>{t('preAnnotationFileUpload')}</h4>
        <FlexLayout.Item flex="column" items="flex-start" gap="0.5rem">
          <NativeUpload
            icon={<UploadOutlined />}
            directory={false}
            multiple={true}
            accept={PRE_ANNOTATION_ACCEPT}
            onChange={(files) => void handleFilesChange(files as unknown as File[], 'preAnnotation')}
          >
            {t('preAnnotationFileUpload')}
          </NativeUpload>
          <div style={{ color: '#999', fontSize: 12 }}>
            {t('preAnnotationFileUploadDescription')}
            <Button type="link" size="small" onClick={() => void handleDownloadPreAnnotationSample()}>
              {t('samplePreAnnotationDownload')}
            </Button>
          </div>
        </FlexLayout.Item>
        <h4>{t('textManualInput')}</h4>
        <FlexLayout.Item flex="column" items="flex-start" gap="0.5rem">
          <div style={{ color: '#999', fontSize: 12 }}>{t('textManualInputDesc')}</div>
          <Input.TextArea
            rows={5}
            style={{ width: '100%' }}
            value={manualText}
            onChange={(e) => setManualText(e.target.value)}
            placeholder={String(t('textManualPlaceholder'))}
          />
          <Button
            type="primary"
            icon={<ImportOutlined />}
            loading={savingManual}
            onClick={() => void handleManualImport()}
          >
            {t('textManualImport')}
          </Button>
        </FlexLayout.Item>
      </Left>
      <Right flex="column" gap="1rem">
        {queue.length > 0 && (
          <FlexLayout.Header items="center" gap="0.25rem" flex>
            <b>{t('uploadQueue')}</b>
            <div>{t('uploading')}</div>
            <FlexLayout gap=".25rem">
              <span style={{ display: 'inline-block', color: 'var(--color-primary)' }}>
                {amountMapping.uploading}
              </span>
            </FlexLayout>
            <FlexLayout gap=".25rem">
              <span>{t('uploadSuccess')}</span>
              <Status type="success" icon={null} style={{ display: 'inline-block' }}>
                {amountMapping.succeeded}
              </Status>
            </FlexLayout>
            <FlexLayout gap=".25rem">
              <span>{t('uploadFailed')}</span>
              <Status type="failed" icon={null} style={{ display: 'inline-block' }}>
                {amountMapping.failed}
              </Status>
            </FlexLayout>
          </FlexLayout.Header>
        )}
        <FlexLayout.Content scroll>
          <Table columns={columns} dataSource={queue} rowKey="uid" />
        </FlexLayout.Content>
      </Right>
    </>
  );
};

export default TextDataPanel;
