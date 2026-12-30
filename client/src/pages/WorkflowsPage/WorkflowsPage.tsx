import { useRef, useState, type SyntheticEvent } from 'react';
import { Link, useNavigate } from 'react-router';
import {
  useDescribeWorkflowMutation,
  useGetWorkflowQuery,
  useGetWorkflowsQuery,
  useLazyShareWorkflowQuery,
  useReceiveWorkflowMutation,
} from '@/api/workflowsApi';
import { Button } from '@/components/atoms/Button/Button';
import { Icon } from '@/components/atoms/Icon/Icon';
import { Pill } from '@/components/atoms/Pill/Pill';
import { TextArea } from '@/components/atoms/TextInput/TextInput';
import { Dialog } from '@/components/molecules/Dialog/Dialog';
import { ListNotice, ListSkeleton, NotLoaded } from '@/components/molecules/ListState/ListState';
import { Notice } from '@/components/molecules/Notice/Notice';
import { StartFlow } from '@/components/organisms/FlowRun/StartFlow';
import { useToast } from '@/components/organisms/Toaster/Toaster';
import { useNow } from '@/hooks/useBrowser';
import { useTrash } from '@/hooks/useRecords';
import { useSkeleton } from '@/hooks/useSkeleton';
import { selectConnectionStatus } from '@/store/connectionSlice';
import { useAppSelector } from '@/store/store';
import type { ArrivedFlow, FlowItem } from '@/types/workflows';
import { saveDraft } from '@/utils/draft';
import { saveWithRetry, toFailure } from '@/utils/saveWithRetry';
import { whenOf } from '@/utils/work';
import { FLOW_STATUS, NEW_DRAFT, TRIGGER_KINDS } from '@/utils/workflows';
import styles from './WorkflowsPage.module.scss';

const LONGEST_FILE = 1_000_000;

/** The routines of the user: what starts them, and how they went last. */
export default function WorkflowsPage() {
  const isOffline = useAppSelector(selectConnectionStatus) === 'unreachable';
  const { data, error, isLoading, refetch } = useGetWorkflowsQuery(undefined, {
    refetchOnMountOrArgChange: true,
  });
  const showSkeleton = useSkeleton(isLoading);
  const navigate = useNavigate();
  const now = useNow();
  const [started, setStarted] = useState<string | null>(null);

  return (
    <div className={styles.page}>
      <div className={styles.top}>
        <p>Routines that Lumi does for you, step by step.</p>
        <ImportButton canSave={!isOffline} />
        <Button icon="plus" data-shortcut="n" onClick={() => void navigate('/workflows/edit')}>
          New workflow
        </Button>
      </div>
      {isOffline && (
        <ListNotice icon="wifi-off">This list may be out of date. Lumi tries again.</ListNotice>
      )}
      <Describe canAsk={!isOffline} />
      {showSkeleton && <ListSkeleton label="Loading your workflows…" rows={3} />}
      {!data && error && (
        <NotLoaded title="Could not load your workflows" error={error} onRetry={refetch} />
      )}
      {data?.length === 0 && (
        <p className={styles.empty}>
          You have no workflows yet. Describe one above, or put one together step by step.
        </p>
      )}
      {data && data.length > 0 && (
        <ul className={styles.list} aria-label="Your workflows">
          {data.map((item) => (
            <Row
              key={item.id}
              item={item}
              now={now}
              canSave={!isOffline}
              onStart={() => setStarted(item.id)}
            />
          ))}
        </ul>
      )}
      {started && (
        <StartSaved
          id={started}
          onStarted={(run) => void navigate(`/workflows/history?id=${started}&run=${run}`)}
          onClose={() => setStarted(null)}
        />
      )}
    </div>
  );
}

interface StartSavedProps {
  id: string;
  onStarted: (run: string) => void;
  onClose: () => void;
}

function StartSaved({ id, onStarted, onClose }: StartSavedProps) {
  const { data } = useGetWorkflowQuery(id, { refetchOnMountOrArgChange: true });
  if (!data) return null;
  return (
    <StartFlow
      workflow={data}
      isDry={false}
      onStarted={(run) => onStarted(run.id)}
      onClose={onClose}
    />
  );
}

/** Makes a draft from a sentence. The user looks at it in the builder before anything is saved. */
function Describe({ canAsk }: { canAsk: boolean }) {
  const [text, setText] = useState('');
  const [describe, { isLoading, error }] = useDescribeWorkflowMutation();
  const navigate = useNavigate();
  const failure = error && toFailure(error);

  async function submit(event: SyntheticEvent) {
    event.preventDefault();
    if (isLoading || !canAsk || !text.trim()) return;
    const { data } = await describe({ text });
    if (!data) return;
    saveDraft(NEW_DRAFT, data.workflow);
    void navigate('/workflows/edit');
  }

  return (
    <form className={styles.describe} onSubmit={(event) => void submit(event)}>
      <label htmlFor="describe">
        <Icon name="sparkles" /> Say what Lumi should do, and when
      </label>
      <TextArea
        id="describe"
        rows={2}
        maxLength={4000}
        placeholder="Every Friday at 16:00, summarise my week and ask me before drafting an email about it"
        value={text}
        onChange={({ target }) => setText(target.value)}
      />
      <div>
        <Button
          type="submit"
          variant="secondary"
          loading={isLoading}
          disabled={!canAsk || !text.trim()}
        >
          Make a draft
        </Button>
        <p role="status">
          {isLoading ? 'Lumi puts the steps together…' : 'You see it first. Nothing is saved yet.'}
        </p>
      </div>
      {failure && (
        <Notice tone="error" icon="circle-alert" title={failure.title}>
          {failure.message}
        </Notice>
      )}
    </form>
  );
}

interface RowProps {
  item: FlowItem;
  now: number;
  canSave: boolean;
  onStart: () => void;
}

function Row({ item, now, canSave, onStart }: RowProps) {
  const { id, title, description, version, steps, triggers, problem, last_run: last } = item;
  const { remove } = useTrash();
  const [share] = useLazyShareWorkflowQuery();
  const toast = useToast();
  const canRun = item.is_tested && !problem;

  async function download() {
    const result = await saveWithRetry(() => share(id));
    if ('failure' in result) {
      toast({ tone: 'error', text: `Not possible. ${result.failure.title}` });
      return;
    }
    const file = new Blob([JSON.stringify(result.data, null, 2)], { type: 'application/json' });
    const link = document.createElement('a');
    link.href = URL.createObjectURL(file);
    link.download = `${title.replace(/[^\p{L}\p{N} _-]/gu, '').trim() || 'workflow'}.json`;
    link.click();
    setTimeout(() => URL.revokeObjectURL(link.href), 10_000);
    toast({ text: 'Downloaded. Folders of this computer are left out.' });
  }

  return (
    <li>
      <div className={styles.about}>
        <Link to={`/workflows/edit?id=${id}`}>{title}</Link>
        {description && <p>{description}</p>}
        <p>
          v{version} · {steps} {steps === 1 ? 'step' : 'steps'}
          {item.next_at && ` · next ${whenOf(item.next_at, now)}`}
        </p>
        {triggers.map((trigger) => (
          <p key={trigger.id}>
            <Icon name={TRIGGER_KINDS[trigger.kind].icon} size={14} /> {trigger.text}
            {!trigger.is_on && ' · off'}
            {trigger.problem && <strong> · {trigger.problem}</strong>}
          </p>
        ))}
        {problem ? (
          <p>
            <strong>Not ready: {problem}</strong>
          </p>
        ) : (
          !item.is_tested && (
            <p>
              <strong>Simulate it once in the builder. After that it can run.</strong>
            </p>
          )
        )}
        {last && (
          <p>
            Last run:{' '}
            <Link to={`/workflows/history?id=${id}&run=${last.id}`}>
              {whenOf(last.created_at, now)}
            </Link>{' '}
            <Pill tone={FLOW_STATUS[last.status][0]} dot>
              {FLOW_STATUS[last.status][1]}
            </Pill>
          </p>
        )}
      </div>
      <div className={styles.buttons}>
        <Button
          variant="secondary"
          icon="play"
          aria-label={`Run ${title}`}
          disabled={!canSave || !canRun}
          onClick={onStart}
        >
          Run
        </Button>
        <Link to={`/workflows/history?id=${id}`} aria-label={`Versions and history of ${title}`}>
          History
        </Link>
        <Button
          variant="ghost"
          icon="download"
          aria-label={`Share ${title} as a file`}
          disabled={!canSave}
          onClick={() => void download()}
        />
        <Button
          variant="ghost"
          icon="trash-2"
          aria-label={`Delete ${title}`}
          disabled={!canSave}
          onClick={() => void remove({ id, kind: 'workflow', title })}
        />
      </div>
    </li>
  );
}

/** Takes a workflow from a file. The user reads what it does before it is saved. */
function ImportButton({ canSave }: { canSave: boolean }) {
  const input = useRef<HTMLInputElement>(null);
  const [receive, { isLoading }] = useReceiveWorkflowMutation();
  const [arrived, setArrived] = useState<{ shared: object; saveId: string; look: ArrivedFlow }>();
  const toast = useToast();
  const navigate = useNavigate();
  const refuse = (text: string) => toast({ tone: 'error', text });

  async function read(file: File) {
    if (file.size > LONGEST_FILE) return refuse('This file is too large for a workflow.');
    let shared: unknown;
    try {
      shared = JSON.parse(await file.text());
    } catch {
      shared = null;
    }
    if (!shared || typeof shared !== 'object' || Array.isArray(shared)) {
      return refuse('This file is not a workflow from Lumi.');
    }
    const result = await saveWithRetry(() => receive({ shared }));
    if ('failure' in result) return refuse(result.failure.message || result.failure.title);
    setArrived({ shared, saveId: crypto.randomUUID(), look: result.data });
  }

  async function add() {
    if (!arrived) return;
    const { shared, saveId } = arrived;
    const result = await saveWithRetry(() => receive({ shared, saveId }));
    if ('failure' in result) return refuse(result.failure.message || result.failure.title);
    void navigate(`/workflows/edit?id=${result.data.workflow.id}`);
  }

  const look = arrived?.look;
  return (
    <>
      <Button
        variant="secondary"
        icon="upload"
        disabled={!canSave}
        loading={isLoading && !arrived}
        onClick={() => input.current?.click()}
      >
        Import
      </Button>
      <input
        ref={input}
        type="file"
        accept=".json,application/json"
        hidden
        aria-label="A workflow file"
        onChange={({ target }) => {
          const [file] = target.files ?? [];
          target.value = '';
          if (file) void read(file);
        }}
      />
      {look && (
        <Dialog title={`Import “${look.workflow.title}”?`} onClose={() => setArrived(undefined)}>
          <div className={styles.arrived}>
            <p>This is what it does. Somebody else made it, so read it first.</p>
            <ol>
              {look.sentences.map(({ step, number, text }) => (
                <li key={step}>
                  <span>{number}</span> {text}
                </li>
              ))}
            </ol>
            {look.others.length > 0 && <p>It also brings: {look.others.join(', ')}.</p>}
            {look.assistants.length > 0 && (
              <p>
                And these assistants, switched off:{' '}
                {look.assistants.map(({ title }) => title).join(', ')}.
              </p>
            )}
            {look.missing.length > 0 && <p>Not on this computer: {look.missing.join(', ')}.</p>}
            {look.warnings.map((warning) => (
              <Notice key={warning} tone="warning" icon="shield-alert" title="Be careful.">
                {warning}
              </Notice>
            ))}
            <p>It arrives switched off. You simulate it before it can run.</p>
            <div className={styles.buttons}>
              <Button loading={isLoading} onClick={() => void add()} data-autofocus>
                Add it
              </Button>
              <Button variant="ghost" onClick={() => setArrived(undefined)}>
                Cancel
              </Button>
            </div>
          </div>
        </Dialog>
      )}
    </>
  );
}
