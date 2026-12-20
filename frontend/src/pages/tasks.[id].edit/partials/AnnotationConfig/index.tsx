import styled from 'styled-components';
import { FlexLayout } from '@labelu/components-react';
import { useTranslation } from '@labelu/i18n';
import { useContext } from 'react';

import { MediaType } from '@/api/types';

import FormConfig from './formConfig';
import TextConfigPanel from './TextConfigPanel';
import { TaskCreationContext } from '../../taskCreation.context';

const Inner = styled(FlexLayout)`
  width: 940px;
  margin: 0 auto;
`;

// 配置页的config统一使用此组件的state
const AnnotationConfig = () => {
  const { t } = useTranslation();
  const { task } = useContext(TaskCreationContext);
  const isTextTask = task?.media_type === MediaType.TEXT;

  return (
    <FlexLayout full padding="1rem" flex="column">
      <Inner flex="column" full>
        <FlexLayout.Header flex justify="space-between">
          <h2>{t('annotationConfig')}</h2>
        </FlexLayout.Header>
        <FlexLayout.Content>
          {isTextTask ? <TextConfigPanel /> : <FormConfig />}
        </FlexLayout.Content>
      </Inner>
    </FlexLayout>
  );
};

export default AnnotationConfig;
