import { useEffect, useMemo, useRef, useState, type DragEvent, type KeyboardEvent } from 'react';
import { Button } from '@/components/atoms/Button/Button';
import { Icon } from '@/components/atoms/Icon/Icon';
import type { FlowProblem, Step, StepKind } from '@/types/workflows';
import { classNames } from '@/utils/classNames';
import { draw, NODE, STEP_KINDS, walk, type Direction, type Place } from '@/utils/workflows';
import styles from './BuilderPage.module.scss';

const ZOOMS = [0.5, 0.65, 0.8, 1, 1.25, 1.5];
const DRAGGED = 'application/x-lumi-step';
const MOVES: Record<string, Direction> = {
  ArrowUp: 'up',
  ArrowDown: 'down',
  ArrowLeft: 'out',
  ArrowRight: 'in',
};

/** What was let go over a place: a step that is there already, or a new one. */
export type Dropped = { id: string } | { kind: StepKind };

/** Starts dragging a step, or a kind of step from the list. */
export function startDrag(event: DragEvent, what: Dropped) {
  event.dataTransfer.setData(DRAGGED, JSON.stringify(what));
  event.dataTransfer.effectAllowed = 'move';
}

interface CanvasProps {
  steps: Step[];
  /** What starts the workflow, in words. */
  startsWith: string;
  describe: (step: Step) => string;
  problems: FlowProblem[];
  /** The id of a step, or "start" or "end". */
  selected: string;
  /** Where the next new step goes. */
  place: Place;
  onSelect: (id: string) => void;
  /** Go to the fields of the chosen step. */
  onOpen: () => void;
  onPlace: (place: Place) => void;
  onDrop: (what: Dropped, place: Place) => void;
  onMove: (id: string, direction: Direction) => void;
  onRemove: (id: string) => void;
  onCopy: (id: string) => void;
}

/** The drawing of a workflow. It is plain SVG with buttons on top, so the keyboard reaches all. */
export function Canvas(props: CanvasProps) {
  const { steps, startsWith, describe, problems, selected, place } = props;
  const { onSelect, onOpen, onPlace, onDrop, onMove, onRemove, onCopy } = props;
  const [zoom, setZoom] = useState(1);
  const [isDragging, setIsDragging] = useState(false);
  const box = useRef<HTMLDivElement>(null);
  const drawing = useMemo(() => draw(steps), [steps]);
  const known = useMemo(() => new Map(walk(steps).map((item) => [item.step.id, item])), [steps]);
  const order = ['start', ...known.keys(), 'end'];
  const active = order.includes(selected) ? selected : 'start';

  // The start is in the middle, which can be out of sight if the drawing is wide.
  useEffect(() => {
    const element = box.current;
    if (element) element.scrollLeft = (element.scrollWidth - element.clientWidth) / 2;
  }, [zoom, drawing.width]);

  function go(id: string | undefined) {
    if (!id) return;
    onSelect(id);
    box.current?.querySelector<HTMLElement>(`[data-node="${id}"]`)?.focus();
  }

  function onKeyDown(event: KeyboardEvent, id: string) {
    const { key, altKey, ctrlKey, metaKey } = event;
    const isStep = known.has(id);
    const at = order.indexOf(id);
    const direction = MOVES[key];
    if (altKey && direction && isStep) onMove(id, direction);
    else if ((ctrlKey || metaKey) && key.toLowerCase() === 'd' && isStep) onCopy(id);
    else if (altKey || ctrlKey || metaKey) return;
    else if (key === 'ArrowDown') go(order[at + 1]);
    else if (key === 'ArrowUp') go(order[at - 1]);
    else if (key === 'Home') go('start');
    else if (key === 'End') go('end');
    else if ((key === 'Delete' || key === 'Backspace') && isStep) onRemove(id);
    else if (key === 'Enter' || key === ' ') {
      onSelect(id);
      onOpen();
    } else return;
    event.preventDefault();
  }

  function change(by: 1 | -1) {
    const next = ZOOMS[ZOOMS.indexOf(zoom) + by];
    if (next) setZoom(next);
  }

  const isAt = (other: Place) =>
    other.parent === place.parent && other.branch === place.branch && other.index === place.index;

  return (
    <div className={styles.canvas}>
      <div
        ref={box}
        className={styles.scroll}
        role="group"
        aria-label="Steps of the workflow"
        aria-describedby="canvas-help"
        onDragEnd={() => setIsDragging(false)}
        onDragEnter={(event) => {
          if (event.dataTransfer.types.includes(DRAGGED)) setIsDragging(true);
        }}
        onDrop={() => setIsDragging(false)}
      >
        <div
          className={styles.sheet}
          style={{ width: drawing.width * zoom, height: drawing.height * zoom }}
        >
          <div
            style={{
              width: drawing.width,
              height: drawing.height,
              transform: `scale(${zoom})`,
              transformOrigin: '0 0',
            }}
          >
            <svg width={drawing.width} height={drawing.height} aria-hidden="true">
              <defs>
                <marker
                  id="arrow"
                  viewBox="0 0 8 8"
                  refX="7"
                  refY="4"
                  markerWidth="8"
                  markerHeight="8"
                  orient="auto"
                >
                  <path d="M0 0L8 4L0 8z" />
                </marker>
              </defs>
              {drawing.frames.map(({ x, y, width, height }) => (
                <rect key={`${x} ${y}`} x={x} y={y} width={width} height={height} rx={12} />
              ))}
              {drawing.links.map(({ path, hasArrow }, index) => (
                <path key={index} d={path} markerEnd={hasArrow ? 'url(#arrow)' : undefined} />
              ))}
              {drawing.links.map(
                ({ label }, index) =>
                  label && (
                    <text key={index} x={label.x + 8} y={label.y + 14}>
                      {label.text}
                    </text>
                  ),
              )}
            </svg>
            {drawing.gaps.map((gap) => (
              <button
                key={`${gap.place.parent} ${gap.place.branch} ${gap.place.index}`}
                type="button"
                tabIndex={-1}
                className={classNames(
                  styles.gap,
                  isAt(gap.place) && styles.here,
                  isDragging && styles.target,
                )}
                style={{ left: gap.x, top: gap.y }}
                aria-label="Add the next step here"
                aria-pressed={isAt(gap.place)}
                onClick={() => onPlace(gap.place)}
                onDragOver={(event) => {
                  if (event.dataTransfer.types.includes(DRAGGED)) event.preventDefault();
                }}
                onDrop={(event) => {
                  const text = event.dataTransfer.getData(DRAGGED);
                  if (!text) return;
                  event.preventDefault();
                  onDrop(JSON.parse(text) as Dropped, gap.place);
                }}
              >
                <Icon name="plus" size={12} />
              </button>
            ))}
            {drawing.nodes.map(({ id, x, y }) => {
              const item = known.get(id);
              const own = problems.filter(({ step }) => step === id);
              const isWrong = own.some(({ is_warning: isWarning }) => !isWarning);
              const common = {
                type: 'button' as const,
                'data-node': id,
                tabIndex: id === active ? 0 : -1,
                'aria-pressed': id === selected,
                onClick: () => onSelect(id),
                onKeyDown: (event: KeyboardEvent) => onKeyDown(event, id),
              };
              if (!item) {
                const isStart = id === 'start';
                return (
                  <button
                    key={id}
                    {...common}
                    className={classNames(styles.node, isStart ? styles.start : styles.end)}
                    style={{
                      left: x,
                      top: y,
                      width: NODE.width,
                      height: isStart ? NODE.height : 36,
                    }}
                  >
                    {isStart ? (
                      <>
                        <small>
                          <Icon name="clock" size={13} /> Trigger
                        </small>
                        <span>{startsWith}</span>
                      </>
                    ) : (
                      <small>
                        <Icon name="circle-check" size={13} /> End
                      </small>
                    )}
                  </button>
                );
              }
              const { label, icon } = STEP_KINDS[item.step.kind];
              return (
                <button
                  key={id}
                  {...common}
                  className={classNames(
                    styles.node,
                    styles[item.step.kind],
                    own.length > 0 && (isWrong ? styles.wrong : styles.warned),
                  )}
                  style={{ left: x, top: y, width: NODE.width, height: NODE.height }}
                  draggable
                  onDragStart={(event) => {
                    startDrag(event, { id });
                    setIsDragging(true);
                  }}
                >
                  <small>
                    <Icon name={icon} size={13} /> {item.number} {label}
                    {own.length > 0 && (
                      <>
                        <Icon name="triangle-alert" size={13} />
                        <span className="visually-hidden">
                          , {isWrong ? 'has a problem' : 'has a warning'}
                        </span>
                      </>
                    )}
                  </small>
                  <span>{describe(item.step)}</span>
                </button>
              );
            })}
          </div>
        </div>
      </div>
      <div className={styles.zoom} role="group" aria-label="Size of the drawing">
        <Button
          variant="ghost"
          aria-label="Smaller"
          disabled={zoom === ZOOMS[0]}
          onClick={() => change(-1)}
        >
          −
        </Button>
        <button
          type="button"
          onClick={() => setZoom(1)}
          aria-label={`${zoom * 100}%. Back to 100%`}
        >
          {Math.round(zoom * 100)}%
        </button>
        <Button
          variant="ghost"
          aria-label="Larger"
          disabled={zoom === ZOOMS.at(-1)}
          onClick={() => change(1)}
        >
          +
        </Button>
      </div>
      <p id="canvas-help" className="visually-hidden">
        Arrow keys go from step to step. Enter opens the fields of a step. Alt and an arrow key
        moves it. Control D copies it. Delete removes it.
      </p>
    </div>
  );
}
