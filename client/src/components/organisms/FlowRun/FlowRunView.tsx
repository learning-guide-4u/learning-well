import { useState } from 'react';
import { useChangeFlowRunMutation, useGetFlowRunQuery } from '@/api/workflowsApi';
import { Button } from '@/components/atoms/Button/Button';
import { Icon } from '@/components/atoms/Icon/Icon';
import { Pill } from '@/components/atoms/Pill/Pill';
import { ListSkeleton, NotLoaded } from '@/components/molecules/ListState/ListState';
import { ApprovalCard } from '@/components/organisms/ApprovalCard/ApprovalCard';
import { useToast } from '@/components/organisms/Toaster/Toaster';
import type { FlowRun, FlowStep } from '@/types/workflows';
import { showUsd } from '@/utils/money';
import { saveWithRetry } from '@/utils/saveWithRetry';
import { showLength, whenOf } from '@/utils/work';
import { FLOW_STATUS, FLOW_STEP_STATUS, isUnderWay, startedBy } from '@/utils/workflows';
import styles from './FlowRun.module.scss';

/** The live feed tells about most changes. This is for the case that it is interrupted. */
const LOOK_EVERY_MS = 3_000;

interface FlowRunViewProps {
  id: string;
  /** Shows a step in the drawing. */
  onStep?: (step: string) => void;
}

/** One run of a workflow: each step with its result, what waits for the user, and what was undone. */
export function FlowRunView({ id, onStep }: FlowRunViewProps) {
  const [isOver, setIsOver] = useState(false);
  const { data, error, refetch } = useGetFlowRunQuery(id, {
    pollingInterval: isOver ? 0 : LOOK_EVERY_MS,
    skipPollingIfUnfocused: true,
  });
  const [change, { isLoading }] = useChangeFlowRunMutation();
  const toast = useToast();
  if (!data) {
    return error ? (
      <NotLoaded title="Could not load this run" error={error} onRetry={refetch} />
    ) : (
      <ListSkeleton label="Loading the run…" rows={4} />
    );
  }

  const { run, steps, asks, can_undo: canUndo, can_resume: canResume } = data;
  const isActive = isUnderWay(run);
  if (isOver === isActive) setIsOver(!isActive);
  const [tone, label] = FLOW_STATUS[run.status];

  async function press(what: 'stop' | 'resume' | 'undo') {
    const result = await saveWithRetry(() => change({ id, what }));
    if ('failure' in result) {
      const { title, message } = result.failure;
      toast({ tone: 'error', text: `Not possible. ${message || title}` });
    }
  }

  return (
    <div className={styles.run}>
      <div className={styles.top} role="status">
        <Pill tone={tone} dot>
          {label}
        </Pill>
        {run.is_dry && <Pill tone="dry">Simulation · nothing was changed</Pill>}
        <span>
          v{run.version} · {startedBy(run)} · {whenOf(run.created_at)} · {showUsd(run.usd)}
        </span>
      </div>
      {run.problem && <p className={styles.problem}>{run.problem}</p>}
      {asks.map((operation) => (
        <section key={operation.id} className={styles.ask} aria-label="Lumi asks you">
          <strong>{operation.title}</strong>
          <ApprovalCard operations={[operation]} />
        </section>
      ))}
      <Undone run={run} />
      {steps.length > 0 && (
        <ol className={styles.steps} aria-label="Steps">
          {steps.map((step) => (
            <StepRow key={step.key} step={step} onStep={onStep} />
          ))}
        </ol>
      )}
      {run.value && (
        <details>
          <summary>What came out at the end</summary>
          <p className={styles.value}>{run.value}</p>
        </details>
      )}
      {(isActive || canResume || canUndo) && (
        <div className={styles.actions}>
          {isActive && (
            <Button
              variant="secondary"
              icon="square"
              loading={isLoading}
              onClick={() => void press('stop')}
            >
              Stop
            </Button>
          )}
          {canResume && (
            <Button icon="play" loading={isLoading} onClick={() => void press('resume')}>
              Go on from here
            </Button>
          )}
          {canUndo && (
            <Button
              variant="secondary"
              icon="undo-2"
              loading={isLoading}
              onClick={() => void press('undo')}
            >
              Undo what it did
            </Button>
          )}
        </div>
      )}
    </div>
  );
}

/** What was taken back after a failure, and what could not be. */
function Undone({ run: { undone, left } }: { run: FlowRun }) {
  if (!undone.length && !left.length) return null;
  return (
    <div className={styles.undone}>
      {undone.length > 0 && (
        <p>
          <Icon name="undo-2" size={14} /> Taken back: {undone.join(', ')}
        </p>
      )}
      {left.length > 0 && (
        <p className={styles.problem}>
          <Icon name="triangle-alert" size={14} /> Could not be taken back: {left.join(', ')}
        </p>
      )}
    </div>
  );
}

function StepRow({ step, onStep }: { step: FlowStep; onStep: FlowRunViewProps['onStep'] }) {
  const [tone, label] = FLOW_STEP_STATUS[step.status];
  const { title, depth, round, tries, problem, value, cards, ms, model } = step;
  const facts = [
    round > 0 && `round ${round}`,
    tries > 1 && `${tries} tries`,
    ms > 0 && showLength(ms),
    model,
  ].filter(Boolean);
  return (
    <li style={{ paddingInlineStart: `${Math.min(depth, 4) * 14}px` }}>
      <div className={styles.line}>
        {onStep ? (
          <button type="button" onClick={() => onStep(step.step)}>
            {title}
          </button>
        ) : (
          <strong>{title}</strong>
        )}
        <Pill tone={tone} dot>
          {label}
        </Pill>
      </div>
      {facts.length > 0 && <p>{facts.join(' · ')}</p>}
      {problem && <p className={styles.problem}>{problem}</p>}
      {cards.map((card, index) => (
        <p key={index}>
          <Icon name={card.done === 'Blocked' ? 'shield-alert' : 'check'} size={14} /> {card.done} “
          {card.title}”{card.detail && ` · ${card.detail}`}
        </p>
      ))}
      {value && (
        <details open={value.length < 200}>
          <summary>Result</summary>
          <p className={styles.value}>{value}</p>
        </details>
      )}
    </li>
  );
}
