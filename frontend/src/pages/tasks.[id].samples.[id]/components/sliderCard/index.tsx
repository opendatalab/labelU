import { useParams, useRouteLoaderData } from 'react-router-dom';
import { VideoCard, AudioCard } from '@labelu/components-react';
import { useTranslation } from '@labelu/i18n';
import { useMemo } from 'react';

import type { SampleResponse } from '@/api/types';
import { MediaType } from '@/api/types';
import { ReactComponent as CheckSvgIcon } from '@/assets/svg/check.svg';
import type { TaskSampleUser } from '@/hooks/useSampleWs';
import useMe from '@/hooks/useMe';
import { UserAvatar } from '@/components/UserAvatar';
import type { getSample } from '@/api/services/samples';

import { CheckBg, Triangle, ContentWrapper, IdWrapper, SkipWrapper, ImageWrapper, AnnotatingUser } from './style';

const UUID_PREFIX_RE = /^[0-9a-f]{8}-/i;

function formatDisplayFilename(filename?: string) {
  if (!filename) {
    return '';
  }

  return UUID_PREFIX_RE.test(filename) && filename.length > 9 ? filename.slice(9) : filename;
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
        {userBlock}
        <AudioCard
          src={url!}
          active={id === sampleId}
          onClick={() => handleOnClick(cardInfo)}
          title={formatDisplayFilename(filename)}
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
