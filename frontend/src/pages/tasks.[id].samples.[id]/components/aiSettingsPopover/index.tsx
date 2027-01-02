import React from 'react';
import { Button, Input, Popover, Slider, Switch, Tooltip } from 'antd';
import { SettingOutlined } from '@ant-design/icons';
import { FlexLayout } from '@labelu/components-react';
import { useTranslation } from '@labelu/i18n';
import styled from 'styled-components';

import type { AiAutoLabelSettings } from '@/utils/aiSettings';
import { DEFAULT_AI_SETTINGS } from '@/utils/aiSettings';

const PanelWrapper = styled.div`
  width: 280px;
  display: flex;
  flex-direction: column;
  gap: 12px;
`;

const SettingRow = styled.div`
  display: flex;
  flex-direction: column;
  gap: 4px;
`;

const LabelRow = styled.div`
  display: flex;
  align-items: center;
  justify-content: space-between;
  font-size: 12px;
  color: rgba(0, 0, 0, 0.72);
`;

const ValueBadge = styled.span`
  font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace;
  font-size: 12px;
  color: var(--color-primary);
`;

export interface AiSettingsFieldsProps {
  settings: AiAutoLabelSettings;
  onChange: (partial: Partial<AiAutoLabelSettings>) => void;
  showOverwrite?: boolean;
}

export const AiSettingsFields: React.FC<AiSettingsFieldsProps> = ({ settings, onChange, showOverwrite }) => {
  const { t } = useTranslation();

  return (
    <div
      onKeyDown={(e) => {
        e.stopPropagation();
      }}
      style={{ display: 'flex', flexDirection: 'column', gap: 10 }}
    >
      <SettingRow>
        <LabelRow>
          <span>{t('aiBoxThreshold')}</span>
          <ValueBadge>{settings.boxThreshold.toFixed(2)}</ValueBadge>
        </LabelRow>
        <Slider
          min={0.05}
          max={0.95}
          step={0.05}
          value={settings.boxThreshold}
          onChange={(val) => onChange({ boxThreshold: val })}
          style={{ margin: '2px 4px' }}
        />
      </SettingRow>

      <SettingRow>
        <LabelRow>
          <span>{t('aiEpsilon')}</span>
          <ValueBadge>{settings.epsilon.toFixed(3)}</ValueBadge>
        </LabelRow>
        <Slider
          min={0.001}
          max={0.02}
          step={0.001}
          value={settings.epsilon}
          onChange={(val) => onChange({ epsilon: val })}
          style={{ margin: '2px 4px' }}
        />
      </SettingRow>

      <SettingRow>
        <LabelRow>
          <span>{t('aiCustomPrompt')}</span>
        </LabelRow>
        <Input
          size="small"
          allowClear
          maxLength={200}
          value={settings.prompt}
          onChange={(e) => onChange({ prompt: e.target.value })}
          placeholder={t('aiCustomPromptPlaceholder') ?? undefined}
        />
      </SettingRow>

      <LabelRow>
        <span>{t('filterByLabels')}</span>
        <Switch
          size="small"
          checked={settings.filterByLabels}
          onChange={(checked) => onChange({ filterByLabels: checked })}
        />
      </LabelRow>

      {showOverwrite && (
        <LabelRow>
          <span>{t('batchAutoLabelOverwrite')}</span>
          <Switch
            size="small"
            checked={settings.overwrite}
            onChange={(checked) => onChange({ overwrite: checked })}
          />
        </LabelRow>
      )}
    </div>
  );
};

export interface AiSettingsPopoverProps {
  settings: AiAutoLabelSettings;
  onChange: (partial: Partial<AiAutoLabelSettings>) => void;
  disabled?: boolean;
}

const AiSettingsPopover: React.FC<AiSettingsPopoverProps> = ({ settings, onChange, disabled }) => {
  const { t } = useTranslation();

  const content = (
    <PanelWrapper>
      <FlexLayout justify="space-between" items="center">
        <strong style={{ fontSize: 13 }}>{t('aiSettingsTitle')}</strong>
        <Button
          type="link"
          size="small"
          style={{ padding: 0, height: 'auto' }}
          onClick={() =>
            onChange({
              filterByLabels: DEFAULT_AI_SETTINGS.filterByLabels,
              boxThreshold: DEFAULT_AI_SETTINGS.boxThreshold,
              epsilon: DEFAULT_AI_SETTINGS.epsilon,
              prompt: DEFAULT_AI_SETTINGS.prompt,
            })
          }
        >
          {t('aiResetDefaults')}
        </Button>
      </FlexLayout>
      <AiSettingsFields settings={settings} onChange={onChange} />
    </PanelWrapper>
  );

  return (
    <Popover content={content} trigger="click" placement="bottomRight">
      <Tooltip title={t('aiSettingsTitle') ?? undefined} placement="bottom">
        <Button
          type="text"
          size="small"
          icon={<SettingOutlined />}
          disabled={disabled}
          aria-label={t('aiSettingsTitle') ?? 'AI Auto-Label Settings'}
        />
      </Tooltip>
    </Popover>
  );
};

export default AiSettingsPopover;
