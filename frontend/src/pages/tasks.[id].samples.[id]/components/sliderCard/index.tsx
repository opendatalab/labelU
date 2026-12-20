import { useParams, useRouteLoaderData } from 'react-router-dom';
import { CheckCircleFilled, CloseCircleFilled } from '@ant-design/icons';
import { VideoCard, AudioCard } from '@labelu/components-react';
import { useTranslation } from '@labelu/i18n';
import { useEffect, useMemo, useState } from 'react';
import styled from 'styled-components';

import type { SampleResponse } from '@/api/types';
import { MediaType } from '@/api/types';
import { ReactComponent as CheckSvgIcon } from '@/assets/svg/check.svg';
import type { TaskSampleUser } from '@/hooks/useSampleWs';
import useMe from '@/hooks/useMe';
import { UserAvatar } from '@/components/UserAvatar';
import type { getSample } from '@/api/services/samples';

import { CheckBg, Triangle, ContentWrapper, IdWrapper, SkipWrapper, ImageWrapper, AnnotatingUser } from './style';

const TextSliderCard = styled.div<{ $active?: boolean }>`
  width: 100%;
  box-sizing: border-box;
  background: #fff;
  border: 1px solid ${(p) => (p.$active ? '#10b981' : '#e5e7eb')};
  border-left: 3px solid ${(p) => (p.$active ? '#10b981' : 'transparent')};
  border-radius: 8px;
  padding: 8px 10px;
  cursor: pointer;

  &:hover {
    border-color: #10b981;
  }

  .tsc-header {
    display: flex;
    align-items: center;
    gap: 6px;
    margin-bottom: 4px;
  }

  .tsc-no {
    font-size: 12px;
    font-weight: 600;
    color: #6b7280;
  }

  .tsc-status {
    margin-left: auto;
    display: inline-flex;
    align-items: center;
    font-size: 13px;
  }

  .tsc-dot {
    width: 8px;
    height: 8px;
    border-radius: 50%;
    background: #d1d5db;
    display: inline-block;
  }

  .tsc-skipped {
    font-size: 11px;
    color: #f59e0b;
  }

  .tsc-preview {
    font-size: 12px;
    color: #4e5969;
    line-height: 1.5;
    display: -webkit-box;
    -webkit-line-clamp: 2;
    -webkit-box-orient: vertical;
    overflow: hidden;
    word-break: break-all;
  }
`;

/** 文本样本摘要：拉取 .txt 附件内容前两行 */
function TextCardPreview({ url }: { url?: string }) {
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

  return <div className="tsc-preview">{summary || '-'}</div>;
}

/** 解析样本结果中的驳回原因标记 */
function hasRejectReason(sample: SampleResponse): boolean {
  try {
    const raw = (sample as any)?.data?.result;
    const parsed = typeof raw === 'string' ? JSON.parse(raw) : raw;
    return !!parsed?._rejectReason;
  } catch {
    return false;
  }
}

function CheckIcon() {
  return (
    <CheckBg>
      <Triangle />
      <CheckSvgIcon />
    </CheckBg>
  );
}

interface SliderCardProps {
  cardInfo: SampleResponse;
  type?: MediaType;
  index?: number;
  onClick: (sample: SampleResponse) => void;
  editingUser?: TaskSampleUser;
}

const SliderCard = ({ type, cardInfo, editingUser, index, onClick }: SliderCardProps) => {
  const routeParams = useParams();
  const sampleId = +routeParams.sampleId!;
  const routeSample = (useRouteLoaderData('annotation') as any).sample as Awaited<ReturnType<typeof getSample>>;
  const currentSample = useMemo(() => {
    return routeSample?.data.id === cardInfo.id ? routeSample.data : cardInfo;
  }, [cardInfo, routeSample.data]);
  const { id, inner_id, state, file } = currentSample;
  const filename = file.filename;
  const url = useMemo(() => {
    return [MediaType.VIDEO, MediaType.AUDIO].includes(type as MediaType)
      ? file.url.replace('attachment', 'partial')
      : file.url;
  }, [type, file.url]);
  const { t } = useTranslation();
  const me = useMe();
  const isMeTheCurrentEditingUser = editingUser?.user_id === me?.data?.id;

  const userBlock = useMemo(() => {
    if (!isMeTheCurrentEditingUser && editingUser) {
      return (
        <AnnotatingUser>
          <UserAvatar user={editingUser} /> <span className="annotating-text">{t('isAnnotating')}</span>
        </AnnotatingUser>
      );
    }

    return null;
  }, [editingUser, isMeTheCurrentEditingUser, t]);

  const handleOnClick = (sample: SampleResponse) => {
    if (sample.id === sampleId) {
      return;
    }

    onClick(sample);
  };

  if (type === MediaType.AUDIO) {
    return (
      <ImageWrapper items="stretch">
        <AudioCard
          src={url!}
          active={id === sampleId}
          onClick={() => handleOnClick(cardInfo)}
          title={filename.substring(9)}
          no={index! + 1}
          showNo
          completed={state === 'DONE'}
          skipped={state === 'SKIPPED'}
        />
      </ImageWrapper>
    );
  }

  if (type === MediaType.VIDEO) {
    return (
      <ImageWrapper>
        {userBlock}

        <VideoCard
          src={url!}
          title={inner_id}
          active={id === sampleId}
          onClick={() => handleOnClick(cardInfo)}
          showPlayIcon
          showDuration
          completed={state === 'DONE'}
          skipped={state === 'SKIPPED'}
        />
      </ImageWrapper>
    );
  }

  if (type === MediaType.TEXT) {
    const rejected = hasRejectReason(currentSample);

    return (
      <TextSliderCard $active={id === sampleId} onClick={() => handleOnClick(cardInfo)}>
        <div className="tsc-header">
          <span className="tsc-no">#{(index ?? 0) + 1}</span>
          {userBlock}
          <span className="tsc-status">
            {state === 'DONE' && <CheckCircleFilled style={{ color: '#10b981' }} />}
            {state !== 'DONE' && rejected && <CloseCircleFilled style={{ color: '#ef4444' }} />}
            {state !== 'DONE' && !rejected && state !== 'SKIPPED' && <span className="tsc-dot" />}
          </span>
          {state === 'SKIPPED' && <span className="tsc-skipped">{t('skipped')}</span>}
        </div>
        <TextCardPreview url={file.url} />
      </TextSliderCard>
    );
  }

  const thumbnail = file.thumbnail_url || url;

  return (
    <ImageWrapper items="center" flex="column" justify="center">
      {userBlock}
      <ContentWrapper
        flex="column"
        items="center"
        justify="center"
        active={id === sampleId}
        onClick={() => handleOnClick(cardInfo)}
      >
        {type === MediaType.IMAGE && <img src={thumbnail} alt="" />}
        {state === 'DONE' && <CheckIcon />}
        {state === 'SKIPPED' && <SkipWrapper>{t('skipped')}</SkipWrapper>}
      </ContentWrapper>
      <IdWrapper>{inner_id}</IdWrapper>
    </ImageWrapper>
  );
};
export default SliderCard;
