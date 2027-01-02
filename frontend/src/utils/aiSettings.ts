export interface AiAutoLabelSettings {
  filterByLabels: boolean;
  boxThreshold: number;
  epsilon: number;
  prompt: string;
  overwrite: boolean;
}

export const DEFAULT_AI_SETTINGS: AiAutoLabelSettings = {
  filterByLabels: true,
  boxThreshold: 0.3,
  epsilon: 0.005,
  prompt: '',
  overwrite: false,
};

const STORAGE_KEYS = {
  filterByLabels: 'ai_filter_by_labels',
  boxThreshold: 'ai_box_threshold',
  epsilon: 'ai_epsilon',
  prompt: 'ai_prompt',
  overwrite: 'ai_batch_overwrite',
} as const;

function clamp(value: number, min: number, max: number): number {
  if (!Number.isFinite(value)) {
    return min;
  }
  return Math.max(min, Math.min(max, value));
}

export function loadAiSettings(): AiAutoLabelSettings {
  try {
    const rawFilter = localStorage.getItem(STORAGE_KEYS.filterByLabels);
    const rawBox = localStorage.getItem(STORAGE_KEYS.boxThreshold);
    const rawEpsilon = localStorage.getItem(STORAGE_KEYS.epsilon);
    const rawPrompt = localStorage.getItem(STORAGE_KEYS.prompt);
    const rawOverwrite = localStorage.getItem(STORAGE_KEYS.overwrite);

    return {
      filterByLabels: rawFilter === null ? DEFAULT_AI_SETTINGS.filterByLabels : rawFilter === 'true',
      boxThreshold:
        rawBox === null
          ? DEFAULT_AI_SETTINGS.boxThreshold
          : clamp(parseFloat(rawBox), 0.05, 0.95),
      epsilon:
        rawEpsilon === null
          ? DEFAULT_AI_SETTINGS.epsilon
          : clamp(parseFloat(rawEpsilon), 0.001, 0.02),
      prompt: rawPrompt ?? DEFAULT_AI_SETTINGS.prompt,
      overwrite: rawOverwrite === null ? DEFAULT_AI_SETTINGS.overwrite : rawOverwrite === 'true',
    };
  } catch {
    return { ...DEFAULT_AI_SETTINGS };
  }
}

export function saveAiSettings(partial: Partial<AiAutoLabelSettings>): AiAutoLabelSettings {
  const next: AiAutoLabelSettings = {
    ...loadAiSettings(),
    ...partial,
  };

  try {
    localStorage.setItem(STORAGE_KEYS.filterByLabels, String(next.filterByLabels));
    localStorage.setItem(STORAGE_KEYS.boxThreshold, String(clamp(next.boxThreshold, 0.05, 0.95)));
    localStorage.setItem(STORAGE_KEYS.epsilon, String(clamp(next.epsilon, 0.001, 0.02)));
    localStorage.setItem(STORAGE_KEYS.prompt, next.prompt ?? '');
    localStorage.setItem(STORAGE_KEYS.overwrite, String(next.overwrite));
  } catch {
    // ignore storage quota / privacy mode errors
  }

  return next;
}
