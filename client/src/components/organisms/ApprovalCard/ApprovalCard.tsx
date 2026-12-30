import { useState } from 'react';
import {
  useDecideApprovalsMutation,
  useGetPreviewQuery,
  useGetSafetyQuery,
  useUndoActionMutation,
} from '@/api/safetyApi';
import { Button } from '@/components/atoms/Button/Button';
import { Icon } from '@/components/atoms/Icon/Icon';
import { Pill } from '@/components/atoms/Pill/Pill';
import { Notice } from '@/components/molecules/Notice/Notice';
import { useToast } from '@/components/organisms/Toaster/Toaster';
import { useNow } from '@/hooks/useBrowser';
import type { Operation } from '@/types/safety';
import { RISKS, timeUntil, wish } from '@/utils/safety';
import { saveWithRetry, toFailure } from '@/utils/saveWithRetry';
import styles from './ApprovalCard.module.scss';

/** Sends a yes or a no, and says what became of it. Returns what went wrong, or an empty text. */
export function useDecision() {
  const [decide] = useDecideApprovalsMutation();
  const undo = useUndo();
  const toast = useToast();
  return async (operations: Operation[], decision: 'approve' | 'deny'): Promise<string> => {
    const ids = operations.map(({ id }) => id);
    const result = await saveWithRetry(() => decide({ ids, decision }));
    if ('failure' in result) return result.failure.message || result.failure.title;
    const [first] = result.data;
    const failed = result.data.find(({ status }) => status === 'failed');
    const late = result.data.some(({ status }) => status === 'expired');
    if (failed) toast({ tone: 'error', text: `Not done. ${failed.problem}` });
    else if (late) toast({ tone: 'error', text: 'Too late. No answer in time counts as no.' });
    else if (decision === 'deny') toast({ text: 'Denied. Nothing was changed.' });
    else if (first) {
      const isOne = result.data.length === 1;
      toast({
        text: isQuestion(first)
          ? 'The workflow goes on.'
          : isOne
            ? `Done: ${first.title}`
            : `Done: ${result.data.length} actions`,
        action:
          isOne && first.can_undo ? { label: 'Undo', onClick: () => void undo(first) } : undefined,
      });
    }
    return '';
  };
}

/** Takes back what an assistant did. */
export function useUndo() {
  const [undoAction] = useUndoActionMutation();
  const toast = useToast();
  return async (operation: Operation) => {
    const { error } = await undoAction(operation.id);
    if (error) toast({ tone: 'error', text: `Not taken back. ${toFailure(error).message}` });
    else toast({ text: `Taken back: ${operation.title}` });
  };
}

/** A workflow asks in the words of the user. That is a question, and no action. */
const isQuestion = ({ deed }: Operation) => deed === 'approve';

interface ApprovalCardProps {
  /** Those that belong together are decided together. */
  operations: Operation[];
  /** They come from a dry run, so nobody waits for them. */
  isDry?: boolean;
  /** Told after the decision was saved. */
  onDecided?: () => void;
}

/** What an assistant wants to do, why Lumi asks, and the decision. */
export function ApprovalCard({ operations, isDry = false, onDecided }: ApprovalCardProps) {
  const send = useDecision();
  const { data: safety } = useGetSafetyQuery();
  const [isOpen, setIsOpen] = useState(false);
  const [busy, setBusy] = useState<'approve' | 'deny' | null>(null);
  const [problem, setProblem] = useState('');
  const [first] = operations;
  if (!first) return null;
  const name = safety?.names[first.who] ?? first.who;
  const [tone, risk] = RISKS[first.risk];

  async function decide(decision: 'approve' | 'deny') {
    setBusy(decision);
    const wrong = await send(operations, decision);
    setProblem(wrong);
    setBusy(null);
    if (!wrong) onDecided?.();
  }

  return (
    <div className={styles.card}>
      <p className={styles.asked}>
        {name}
        {first.asked && !isQuestion(first) && <> · you asked: “{first.asked}”</>}
      </p>
      <ul className={styles.items}>
        {operations.map((operation) => (
          <li key={operation.id}>
            {operations.length > 1 && <strong>{operation.title}</strong>}
            {operation.detail && <p>{operation.detail}</p>}
            {operation.lines.map((line, index) => (
              <p key={index}>{line}</p>
            ))}
            {isOpen && <PreviewList operation={operation} />}
          </li>
        ))}
      </ul>
      {!isQuestion(first) && (
        <Button
          variant="ghost"
          icon="eye"
          aria-expanded={isOpen}
          onClick={() => setIsOpen(!isOpen)}
        >
          {isOpen ? 'Hide the preview' : 'Preview as a dry run'}
        </Button>
      )}
      {first.why && (
        <p className={styles.why} data-calm={isDry || undefined}>
          <Icon name="shield-alert" />
          <span>
            {!first.why.includes(first.rule) && <strong>{first.rule}: </strong>}
            {first.why}
          </span>
        </p>
      )}
      <p className={styles.facts}>
        <Pill tone={tone} dot>
          {risk}
        </Pill>
        {!isDry && first.expires_at && (
          <TimeLeft end={first.expires_at} isQuestion={isQuestion(first)} />
        )}
      </p>
      {problem && (
        <Notice tone="error" icon="circle-alert" title="Not done.">
          {problem}
        </Notice>
      )}
      <div className={styles.actions}>
        <Button variant="secondary" loading={busy === 'deny'} onClick={() => void decide('deny')}>
          {isDry ? 'Discard' : 'Deny'}
        </Button>
        <Button
          icon={isDry ? 'play' : 'check'}
          disabled={safety?.dry_run}
          loading={busy === 'approve'}
          onClick={() => void decide('approve')}
        >
          {isDry ? 'Run it for real' : 'Approve this time'}
        </Button>
      </div>
      {safety?.dry_run && (
        <p className={styles.asked}>The dry run is on. Switch it off to carry this out.</p>
      )}
    </div>
  );
}

function TimeLeft({ end, isQuestion }: { end: string; isQuestion: boolean }) {
  const now = useNow(1000);
  // What a workflow does without an answer is written in the workflow.
  const after = isQuestion ? '' : 'No answer counts as no.';
  return (
    <span className={styles.time}>
      <Icon name="timer" size={14} />
      {Date.parse(end) > now ? `Expires in ${timeUntil(end, now)}. ${after}` : `Too late. ${after}`}
    </span>
  );
}

/** What would change, worked out now. */
function PreviewList({ operation }: { operation: Operation }) {
  const { data, error } = useGetPreviewQuery(operation.id, { refetchOnMountOrArgChange: true });
  return (
    <div className={styles.preview} role="status">
      <p>
        <Icon name="eye" /> <strong>Dry run. Nothing was changed.</strong>
      </p>
      {error && <p>{toFailure(error).message}</p>}
      {data?.problem && <p>{data.problem}</p>}
      {data && (
        <dl>
          {data.changes.map(({ name, before, after }) => (
            <div key={name}>
              <dt>{name}</dt>
              <dd>
                {before && (
                  <>
                    <del>{before}</del> <span aria-hidden="true">→</span>{' '}
                  </>
                )}
                {after || 'empty'}
              </dd>
            </div>
          ))}
        </dl>
      )}
      <Pill tone="dry" dot>
        Would do
      </Pill>
    </div>
  );
}

/** Those of one request and one rule belong together. */
export function inGroups(operations: Operation[]): Operation[][] {
  const groups = new Map<string, Operation[]>();
  for (const operation of operations) {
    const { id, chat_id: chat, rule, risk, asked } = operation;
    const key = chat ? [chat, rule, risk, asked].join('\n') : id;
    groups.set(key, [...(groups.get(key) ?? []), operation]);
  }
  return [...groups.values()];
}

export function titleOf(group: Operation[], isDry = false): string {
  const [first] = group;
  if (first && group.length === 1)
    return isDry || isQuestion(first) ? first.title : wish(first.title);
  return `Lumi ${isDry ? 'would' : 'wants to'} do ${group.length} things`;
}
