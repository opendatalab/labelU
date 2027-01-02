import type { Dispatch, SetStateAction } from 'react';
import React from 'react';

import type { SampleResponse } from '@/api/types';
import type { TaskLoaderResult } from '@/loaders/task.loader';

import type { TaskSampleUser } from '../../hooks/useSampleWs';

export interface AnnotationContextValue {
  samples: SampleResponse[];
  task: TaskLoaderResult['task'];
  setSamples: Dispatch<SetStateAction<SampleResponse[]>>;
  isEnd: boolean;

  currentEditingUser: TaskSampleUser;
  taskConnections: TaskSampleUser[];
}

const AnnotationContext = React.createContext<AnnotationContextValue>({} as AnnotationContextValue);

export interface TextWorkbenchActions {
  approve: () => void;
  reject: (reason: string) => void;
  saveDraft: () => void;
  skip: () => void;
  cancelSkip: () => void;
}

/** 文本标注工作台动作：由 annotationRightCorner 注册，TextAnnotator 底部操作栏/快捷键调用 */
export const textWorkbenchActions: React.MutableRefObject<TextWorkbenchActions | null> = { current: null };

export default AnnotationContext;
