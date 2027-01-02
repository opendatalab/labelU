import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import ReactDOM from 'react-dom';
import { Button, Select, Spin, Tag } from 'antd';
import { CheckOutlined, CloseOutlined, UndoOutlined } from '@ant-design/icons';
import { useTranslation } from '@labelu/i18n';
import styled from 'styled-components';

import type {
  InteractiveAutoLabelResultItem,
  InteractiveBox,
  InteractivePoint,
  InteractiveToolName,
} from '@/api/types';
import { interactiveAutoLabelSample } from '@/api/services/samples';
import { message } from '@/StaticAnt';

export interface SmartSelectLabelOption {
  label: string;
  value: string;
  color?: string;
}

export interface SmartSelectOverlayProps {
  active: boolean;
  taskId: number;
  sampleId: number;
  engine: any;
  epsilon: number;
  availableTools: InteractiveToolName[];
  labelsByTool: Partial<Record<InteractiveToolName, SmartSelectLabelOption[]>>;
  onAccept: (items: InteractiveAutoLabelResultItem[], tool: InteractiveToolName, label: string) => void;
  onExit: () => void;
}

const OverlayRoot = styled.div`
  position: absolute;
  inset: 0;
  z-index: 25;
  cursor: crosshair;
  user-select: none;
  touch-action: none;
`;

const FloatingBar = styled.div`
  position: absolute;
  left: 50%;
  bottom: 16px;
  transform: translateX(-50%);
  z-index: 30;
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
  padding: 6px 12px;
  border-radius: 8px;
  background: rgba(20, 24, 34, 0.9);
  color: #fff;
  box-shadow: 0 6px 20px rgba(0, 0, 0, 0.28);
  backdrop-filter: blur(6px);
  max-width: calc(100% - 24px);
  cursor: default;

  .ant-btn:disabled,
  .ant-btn[disabled] {
    color: rgba(255, 255, 255, 0.55);
    background: rgba(255, 255, 255, 0.14);
    border-color: rgba(255, 255, 255, 0.28);
  }
`;

const HintText = styled.span`
  font-size: 12px;
  color: rgba(255, 255, 255, 0.78);
  white-space: nowrap;
`;

const ColorDot = styled.span<{ $color: string }>`
  display: inline-block;
  width: 8px;
  height: 8px;
  border-radius: 50%;
  background-color: ${({ $color }) => $color};
  margin-right: 6px;
`;

const DRAG_THRESHOLD_PX = 8;

function isEditableElement(target: EventTarget | null): boolean {
  if (!(target instanceof HTMLElement)) {
    return false;
  }
  const tag = target.tagName;
  if (tag === 'INPUT' || tag === 'TEXTAREA' || tag === 'SELECT') {
    return true;
  }
  return target.isContentEditable || Boolean(target.closest('[contenteditable="true"], [contenteditable=""]'));
}

const SmartSelectOverlay: React.FC<SmartSelectOverlayProps> = ({
  active,
  taskId,
  sampleId,
  engine,
  epsilon,
  availableTools,
  labelsByTool,
  onAccept,
  onExit,
}) => {
  const { t } = useTranslation();
  const [selectedTool, setSelectedTool] = useState<InteractiveToolName>(availableTools[0] ?? 'polygonTool');
  const [selectedLabel, setSelectedLabel] = useState<string>('');
  const [points, setPoints] = useState<InteractivePoint[]>([]);
  const [promptBox, setPromptBox] = useState<InteractiveBox | null>(null);
  const [dragBox, setDragBox] = useState<InteractiveBox | null>(null);
  const [candidates, setCandidates] = useState<InteractiveAutoLabelResultItem[]>([]);
  const [isPredicting, setIsPredicting] = useState(false);
  const [, setViewportTick] = useState(0);

  const overlayRef = useRef<HTMLDivElement | null>(null);
  const dragStartRef = useRef<{ screenX: number; screenY: number; imgX: number; imgY: number; altKey: boolean } | null>(
    null,
  );
  const requestSeqRef = useRef(0);

  // Keep selectedTool valid when task config changes
  useEffect(() => {
    if (availableTools.length > 0 && !availableTools.includes(selectedTool)) {
      setSelectedTool(availableTools[0]);
    }
  }, [availableTools, selectedTool]);

  const currentLabels = useMemo(
    () => labelsByTool[selectedTool] ?? [],
    [labelsByTool, selectedTool],
  );

  // Default label to first configured label for the selected tool
  useEffect(() => {
    if (currentLabels.length === 0) {
      setSelectedLabel('');
      return;
    }
    if (!currentLabels.some((item) => item.value === selectedLabel)) {
      setSelectedLabel(currentLabels[0].value);
    }
  }, [currentLabels, selectedLabel]);

  const activeLabelColor = useMemo(() => {
    const matched = currentLabels.find((item) => item.value === selectedLabel);
    return matched?.color || '#722ed1';
  }, [currentLabels, selectedLabel]);

  const clearPromptState = useCallback(() => {
    requestSeqRef.current += 1;
    setPoints([]);
    setPromptBox(null);
    setDragBox(null);
    setCandidates([]);
    setIsPredicting(false);
  }, []);

  // Reset prompts on sample switch or mode exit
  useEffect(() => {
    clearPromptState();
  }, [sampleId, active, clearPromptState]);

  // Keep SVG coordinates synchronized on zoom, pan, fit/1:1, background load, and resize
  useEffect(() => {
    if (!active) {
      return;
    }

    const bump = () => setViewportTick((v) => v + 1);
    const engineEvents = ['__zoom__', '__axis_change__', '__pan__', 'backgroundImageLoaded'];
    if (typeof engine?.on === 'function') {
      engineEvents.forEach((evt) => engine.on(evt, bump));
    }

    window.addEventListener('resize', bump);
    const container: HTMLElement | null = engine?.container ?? null;
    let resizeObserver: ResizeObserver | null = null;
    if (container && typeof ResizeObserver !== 'undefined') {
      resizeObserver = new ResizeObserver(bump);
      resizeObserver.observe(container);
    }
    return () => {
      if (typeof engine?.off === 'function') {
        engineEvents.forEach((evt) => engine.off(evt, bump));
      }
      window.removeEventListener('resize', bump);
      resizeObserver?.disconnect();
    };
  }, [active, engine]);

  const screenToImage = useCallback(
    (clientX: number, clientY: number): { x: number; y: number } | null => {
      const container: HTMLElement | null = engine?.container ?? overlayRef.current;
      const axis = engine?.axis;
      if (!container || !axis || typeof axis.getOriginalCoord !== 'function') {
        return null;
      }

      const rect = container.getBoundingClientRect();
      const offsetX = clientX - rect.left;
      const offsetY = clientY - rect.top;
      const safeX = typeof axis.getSafeX === 'function' ? axis.getSafeX(offsetX) : offsetX;
      const safeY = typeof axis.getSafeY === 'function' ? axis.getSafeY(offsetY) : offsetY;
      const canvasPt = axis.getOriginalCoord({ x: safeX, y: safeY });
      if (!canvasPt || !Number.isFinite(canvasPt.x) || !Number.isFinite(canvasPt.y)) {
        return null;
      }
      const orig =
        typeof axis.convertCanvasCoordinate === 'function' ? axis.convertCanvasCoordinate(canvasPt) : canvasPt;
      if (!orig || !Number.isFinite(orig.x) || !Number.isFinite(orig.y)) {
        return null;
      }
      let x = Math.round(orig.x * 100) / 100;
      let y = Math.round(orig.y * 100) / 100;
      const img = engine?.backgroundRenderer?.image;
      if (img?.width && img?.height) {
        x = Math.max(0, Math.min(img.width, x));
        y = Math.max(0, Math.min(img.height, y));
      }
      return { x, y };
    },
    [engine],
  );

  const imageToScreen = useCallback(
    (pt: { x: number; y: number }): { x: number; y: number } => {
      const axis = engine?.axis;
      if (!axis || typeof axis.getScaledCoord !== 'function') {
        return pt;
      }
      const canvasPt =
        typeof axis.convertSourceCoordinate === 'function' ? axis.convertSourceCoordinate(pt) : pt;
      return axis.getScaledCoord(canvasPt);
    },
    [engine],
  );

  const runPrediction = useCallback(
    async (
      nextPoints: InteractivePoint[],
      nextBox: InteractiveBox | null,
      toolOverride?: InteractiveToolName,
      labelOverride?: string,
    ) => {
      if (nextPoints.length === 0 && !nextBox) {
        setCandidates([]);
        return;
      }

      const seq = ++requestSeqRef.current;
      setIsPredicting(true);
      try {
        const targetTool = toolOverride ?? selectedTool;
        const targetLabel = labelOverride ?? selectedLabel;
        const resp = await interactiveAutoLabelSample(taskId, sampleId, {
          points: nextPoints,
          box: nextBox,
          tool: targetTool,
          label: targetLabel || undefined,
          epsilon,
        });
        if (seq !== requestSeqRef.current) {
          return;
        }
        setCandidates(resp.data?.results ?? []);
        if (resp.data?.warning_message) {
          message.warning(resp.data.warning_message);
        }
      } catch (error: any) {
        if (seq !== requestSeqRef.current) {
          return;
        }
        const status = error?.response?.status;
        if (status === 501) {
          message.warning(t('smartSelectUnsupported'));
        } else {
          const backendMsg = error?.response?.data?.msg;
          message.error(backendMsg || t('smartSelectFailed'));
        }
        setCandidates([]);
      } finally {
        if (seq === requestSeqRef.current) {
          setIsPredicting(false);
        }
      }
    },
    [epsilon, sampleId, selectedLabel, selectedTool, t, taskId],
  );

  const handleAccept = useCallback(() => {
    if (candidates.length === 0) {
      return;
    }

    const fallbackLabel = selectedLabel || currentLabels[0]?.value || '';
    onAccept(candidates, selectedTool, fallbackLabel);
    message.success(t('smartSelectCommitted', { count: candidates.length }));
    clearPromptState();
  }, [candidates, clearPromptState, currentLabels, onAccept, selectedLabel, selectedTool, t]);

  const handleUndoPoint = useCallback(() => {
    if (points.length === 0) {
      return;
    }
    const nextPoints = points.slice(0, -1);
    setPoints(nextPoints);
    if (nextPoints.length === 0 && !promptBox) {
      setCandidates([]);
    } else {
      runPrediction(nextPoints, promptBox);
    }
  }, [points, promptBox, runPrediction]);

  // Enter = Accept, Escape = Clear (or exit if already clear)
  useEffect(() => {
    if (!active) {
      return;
    }

    const handleKeyDown = (e: KeyboardEvent) => {
      if (isEditableElement(e.target)) {
        return;
      }

      if (e.key === 'Enter' && candidates.length > 0 && !isPredicting) {
        e.preventDefault();
        e.stopPropagation();
        handleAccept();
      } else if (e.key === 'Escape') {
        e.preventDefault();
        e.stopPropagation();
        if (points.length > 0 || promptBox || candidates.length > 0) {
          clearPromptState();
        } else {
          onExit();
        }
      }
    };

    document.addEventListener('keydown', handleKeyDown, true);
    return () => {
      document.removeEventListener('keydown', handleKeyDown, true);
    };
  }, [active, candidates.length, clearPromptState, handleAccept, isPredicting, onExit, points.length, promptBox]);

  const handlePointerDown = useCallback(
    (e: React.PointerEvent<HTMLDivElement>) => {
      if (e.button !== 0 && e.button !== 2) {
        return;
      }
      e.preventDefault();
      e.stopPropagation();

      const imgPt = screenToImage(e.clientX, e.clientY);
      if (!imgPt) {
        return;
      }

      if (e.button === 2) {
        // Right-click adds a negative (background) point immediately
        const nextPoints: InteractivePoint[] = [...points, { x: imgPt.x, y: imgPt.y, label: 0 }];
        setPoints(nextPoints);
        runPrediction(nextPoints, promptBox);
        return;
      }

      dragStartRef.current = {
        screenX: e.clientX,
        screenY: e.clientY,
        imgX: imgPt.x,
        imgY: imgPt.y,
        altKey: e.altKey,
      };
      try {
        e.currentTarget.setPointerCapture?.(e.pointerId);
      } catch {
        // ignore unsupported pointer capture
      }
    },
    [points, promptBox, runPrediction, screenToImage],
  );

  const handlePointerMove = useCallback(
    (e: React.PointerEvent<HTMLDivElement>) => {
      const start = dragStartRef.current;
      if (!start) {
        return;
      }
      const dist = Math.hypot(e.clientX - start.screenX, e.clientY - start.screenY);
      if (dist < DRAG_THRESHOLD_PX) {
        return;
      }

      const imgPt = screenToImage(e.clientX, e.clientY);
      if (!imgPt) {
        return;
      }
      setDragBox({
        x1: Math.min(start.imgX, imgPt.x),
        y1: Math.min(start.imgY, imgPt.y),
        x2: Math.max(start.imgX, imgPt.x),
        y2: Math.max(start.imgY, imgPt.y),
      });
    },
    [screenToImage],
  );

  const handlePointerUp = useCallback(
    (e: React.PointerEvent<HTMLDivElement>) => {
      try {
        if (e.currentTarget.hasPointerCapture?.(e.pointerId)) {
          e.currentTarget.releasePointerCapture(e.pointerId);
        }
      } catch {
        // ignore unsupported pointer capture
      }
      const start = dragStartRef.current;
      dragStartRef.current = null;
      if (!start) {
        return;
      }
      e.preventDefault();
      e.stopPropagation();

      const dist = Math.hypot(e.clientX - start.screenX, e.clientY - start.screenY);
      const imgPt = screenToImage(e.clientX, e.clientY);
      if (!imgPt) {
        setDragBox(null);
        return;
      }

      if (dist >= DRAG_THRESHOLD_PX) {
        const finalBox: InteractiveBox = {
          x1: Math.min(start.imgX, imgPt.x),
          y1: Math.min(start.imgY, imgPt.y),
          x2: Math.max(start.imgX, imgPt.x),
          y2: Math.max(start.imgY, imgPt.y),
        };
        setDragBox(null);
        setPromptBox(finalBox);
        runPrediction(points, finalBox);
      } else {
        setDragBox(null);
        const pointLabel: 0 | 1 = start.altKey ? 0 : 1;
        const nextPoints: InteractivePoint[] = [...points, { x: imgPt.x, y: imgPt.y, label: pointLabel }];
        setPoints(nextPoints);
        runPrediction(nextPoints, promptBox);
      }
    },
    [points, promptBox, runPrediction, screenToImage],
  );

  const handlePointerCancel = useCallback(() => {
    dragStartRef.current = null;
    setDragBox(null);
  }, []);

  const handleWheel = useCallback(
    (e: React.WheelEvent<HTMLDivElement>) => {
      // Forward wheel zoom to underlying canvas and re-sync SVG overlay coordinates
      const canvas: HTMLCanvasElement | undefined = engine?.renderer?.canvas;
      if (canvas) {
        const evt = new WheelEvent('wheel', {
          bubbles: true,
          cancelable: true,
          clientX: e.clientX,
          clientY: e.clientY,
          deltaX: e.deltaX,
          deltaY: e.deltaY,
          deltaMode: e.deltaMode,
          ctrlKey: e.ctrlKey,
          metaKey: e.metaKey,
        });
        canvas.dispatchEvent(evt);
        requestAnimationFrame(() => setViewportTick((v) => v + 1));
      }
    },
    [engine],
  );

  if (!active || !engine?.container) {
    return null;
  }

  const activeBox = dragBox ?? promptBox;
  const renderedBox = activeBox
    ? (() => {
        const tl = imageToScreen({ x: activeBox.x1, y: activeBox.y1 });
        const br = imageToScreen({ x: activeBox.x2, y: activeBox.y2 });
        return {
          x: Math.min(tl.x, br.x),
          y: Math.min(tl.y, br.y),
          width: Math.abs(br.x - tl.x),
          height: Math.abs(br.y - tl.y),
        };
      })()
    : null;

  const stopBarEvent = (e: React.SyntheticEvent) => {
    e.stopPropagation();
  };

  return ReactDOM.createPortal(
    <OverlayRoot
      ref={overlayRef}
      data-testid="smart-select-overlay"
      onPointerDown={handlePointerDown}
      onPointerMove={handlePointerMove}
      onPointerUp={handlePointerUp}
      onPointerCancel={handlePointerCancel}
      onWheel={handleWheel}
      onContextMenu={(e) => {
        e.preventDefault();
        e.stopPropagation();
      }}
    >
      <svg
        width="100%"
        height="100%"
        style={{ position: 'absolute', inset: 0, pointerEvents: 'none', overflow: 'visible' }}
      >
        {/* Prompt bounding box */}
        {renderedBox && (
          <rect
            x={renderedBox.x}
            y={renderedBox.y}
            width={renderedBox.width}
            height={renderedBox.height}
            fill="rgba(22, 119, 255, 0.12)"
            stroke="#1677ff"
            strokeWidth={2}
            strokeDasharray="6 4"
          />
        )}

        {/* Predicted candidate preview polygons / rects */}
        {candidates.map((cand) => {
          const scoreText =
            typeof cand.score === 'number' && Number.isFinite(cand.score)
              ? `${Math.round(cand.score * 100)}%`
              : null;

          if (cand.toolName === 'polygonTool' && Array.isArray(cand.result?.points) && cand.result.points.length >= 3) {
            const screenPts = cand.result.points.map((pt) => imageToScreen(pt));
            const pointsAttr = screenPts.map((pt) => `${pt.x},${pt.y}`).join(' ');
            const anchor = screenPts[0];
            return (
              <g key={cand.id}>
                <polygon
                  points={pointsAttr}
                  fill={`${activeLabelColor}33`}
                  stroke={activeLabelColor}
                  strokeWidth={2.5}
                  strokeDasharray="7 4"
                />
                {scoreText && (
                  <g transform={`translate(${anchor.x}, ${Math.max(18, anchor.y - 8)})`}>
                    <rect x={-2} y={-14} width={44} height={18} rx={4} fill={activeLabelColor} />
                    <text x={20} y={-1} textAnchor="middle" fill="#fff" fontSize={11} fontWeight={600}>
                      {scoreText}
                    </text>
                  </g>
                )}
              </g>
            );
          }

          if (
            cand.toolName === 'rectTool' &&
            typeof cand.result?.x === 'number' &&
            typeof cand.result?.y === 'number' &&
            typeof cand.result?.width === 'number' &&
            typeof cand.result?.height === 'number'
          ) {
            const tl = imageToScreen({ x: cand.result.x, y: cand.result.y });
            const br = imageToScreen({
              x: cand.result.x + cand.result.width,
              y: cand.result.y + cand.result.height,
            });
            const rx = Math.min(tl.x, br.x);
            const ry = Math.min(tl.y, br.y);
            const rw = Math.abs(br.x - tl.x);
            const rh = Math.abs(br.y - tl.y);
            return (
              <g key={cand.id}>
                <rect
                  x={rx}
                  y={ry}
                  width={rw}
                  height={rh}
                  fill={`${activeLabelColor}33`}
                  stroke={activeLabelColor}
                  strokeWidth={2.5}
                  strokeDasharray="7 4"
                />
                {scoreText && (
                  <g transform={`translate(${rx}, ${Math.max(18, ry - 6)})`}>
                    <rect x={0} y={-14} width={44} height={18} rx={4} fill={activeLabelColor} />
                    <text x={22} y={-1} textAnchor="middle" fill="#fff" fontSize={11} fontWeight={600}>
                      {scoreText}
                    </text>
                  </g>
                )}
              </g>
            );
          }

          return null;
        })}

        {/* Prompt point markers (green + positive, red - negative) */}
        {points.map((pt, idx) => {
          const sp = imageToScreen(pt);
          const isPositive = pt.label === 1;
          return (
            <g key={`${pt.x}-${pt.y}-${idx}`} transform={`translate(${sp.x}, ${sp.y})`}>
              <circle
                r={7}
                fill={isPositive ? '#22c55e' : '#ef4444'}
                stroke="#ffffff"
                strokeWidth={2}
              />
              <text
                y={4}
                textAnchor="middle"
                fill="#ffffff"
                fontSize={12}
                fontWeight={700}
              >
                {isPositive ? '+' : '−'}
              </text>
            </g>
          );
        })}
      </svg>

      <FloatingBar
        data-testid="smart-select-bar"
        onPointerDown={stopBarEvent}
        onPointerMove={stopBarEvent}
        onPointerUp={stopBarEvent}
        onClick={stopBarEvent}
        onContextMenu={stopBarEvent}
      >
        <Tag color="purple" style={{ marginInlineEnd: 0 }}>
          {t('smartSelect')}
        </Tag>

        {availableTools.length > 1 && (
          <Select
            size="small"
            value={selectedTool}
            style={{ width: 92 }}
            onChange={(nextTool: InteractiveToolName) => {
              setSelectedTool(nextTool);
              const nextLabels = labelsByTool[nextTool] ?? [];
              const nextLabel = nextLabels[0]?.value ?? '';
              setSelectedLabel(nextLabel);
              if (points.length > 0 || promptBox) {
                runPrediction(points, promptBox, nextTool, nextLabel);
              }
            }}
            options={availableTools.map((toolKey) => ({
              value: toolKey,
              label: toolKey === 'polygonTool' ? t('smartSelectToolPolygon') : t('smartSelectToolRect'),
            }))}
          />
        )}

        {currentLabels.length > 0 && (
          <Select
            size="small"
            value={selectedLabel || undefined}
            placeholder={t('smartSelectLabelPlaceholder') ?? undefined}
            style={{ minWidth: 120 }}
            onChange={(val: string) => setSelectedLabel(val)}
            options={currentLabels.map((item) => ({
              value: item.value,
              label: (
                <span>
                  <ColorDot $color={item.color || '#722ed1'} />
                  {item.label}
                </span>
              ),
            }))}
          />
        )}

        <HintText>{t('smartSelectHint')}</HintText>

        {isPredicting && <Spin size="small" />}

        {points.length > 0 && (
          <Button size="small" icon={<UndoOutlined />} onClick={handleUndoPoint} disabled={isPredicting}>
            {t('smartSelectUndoPoint')}
          </Button>
        )}

        <Button
          size="small"
          type="primary"
          icon={<CheckOutlined />}
          onClick={handleAccept}
          disabled={candidates.length === 0 || isPredicting}
        >
          {t('smartSelectAccept')}
        </Button>

        {(points.length > 0 || promptBox || candidates.length > 0) && (
          <Button size="small" onClick={clearPromptState} disabled={isPredicting}>
            {t('smartSelectClear')}
          </Button>
        )}

        <Button size="small" type="text" style={{ color: '#fff' }} icon={<CloseOutlined />} onClick={onExit}>
          {t('smartSelectExit')}
        </Button>
      </FloatingBar>
    </OverlayRoot>,
    engine.container,
  );
};

export default SmartSelectOverlay;
