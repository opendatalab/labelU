import type { Dispatch, SetStateAction } from 'react';
import React from 'react';

import type { SampleResponse } from '@/api/types';
import type { TaskLoaderResult } from '@/loaders/task.loader';
import type { AiAutoLabelSettings } from '@/utils/aiSettings';

import type { SampleWsStatus, TaskSampleUser } from '../../hooks/useSampleWs';

export interface AnnotationContextValue {
  samples: SampleResponse[];
  task: TaskLoaderResult['task'];
  setSamples: Dispatch<SetStateAction<SampleResponse[]>>;
  isEnd: boolean;

  currentEditingUser?: TaskSampleUser;
  taskConnections: TaskSampleUser[];
  wsStatus?: SampleWsStatus;
  isDirty?: boolean;
  preAnnotationBadge?: 'ai' | 'file' | null;
  preAnnotationModel?: string | null;
  aiSettings?: AiAutoLabelSettings;
  onChangeAiSettings?: (partial: Partial<AiAutoLabelSettings>) => void;
  smartSelectActive?: boolean;
  canUseSmartSelect?: boolean;
  onToggleSmartSelect?: () => void;
  onAutoLabelSuccess?: (sampleId: number, preAnnotationId?: number) => void;
  onSampleSaved?: (sampleId: number) => void;
}

const AnnotationContext = React.createContext<AnnotationContextValue>({} as AnnotationContextValue);

export default AnnotationContext;
