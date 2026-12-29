import { useRef, useState, type ReactNode, type SyntheticEvent } from 'react';
import { Link, useSearchParams } from 'react-router';
import { useGetRunQuery, useGetRunsQuery, useStartRunMutation, type StartRun } from '@/api/runsApi';
import { Button } from '@/components/atoms/Button/Button';
import { Icon } from '@/components/atoms/Icon/Icon';
import { Pill } from '@/components/atoms/Pill/Pill';
import { Select } from '@/components/atoms/Select/Select';
import { TextArea } from '@/components/atoms/TextInput/TextInput';
import { FormField } from '@/components/molecules/FormField/FormField';
import { ListNotice, ListSkeleton, NotLoaded } from '@/components/molecules/ListState/ListState';
import { Notice } from '@/components/molecules/Notice/Notice';
import { AgainDialog, RunPanel } from '@/components/organisms/RunPanel/RunPanel';
import { useSkeleton } from '@/hooks/useSkeleton';
import { selectConnectionStatus } from '@/store/connectionSlice';
import { useAppSelector } from '@/store/store';
import type { Failure } from '@/types/failure';
import type { Email, OpenRun, Presentation, Run, RunKind, Template } from '@/types/runs';
import { isActive, RUN_STATUS, TEMPLATES } from '@/utils/runs';
import { saveWithRetry } from '@/utils/saveWithRetry';
import { whenOf } from '@/utils/work';
import styles from './DraftsPage.module.scss';
import { EmailResult } from './EmailResult';

const COUNTS = ['4', '6', '8', '10', '12', '15'];

/** Presentations in a closed frame, and drafts of emails that nobody but the user can send. */
export default function DraftsPage() {
  const isOffline = useAppSelector(selectConnectionStatus) === 'unreachable';
  return (
    <div className={styles.page}>
      {isOffline && (
        <ListNotice icon="wifi-off">This page may be out of date. Lumi tries again.</ListNotice>
      )}
      <Assistant
        kind="slides"
        title="Presentation"
        badge="Sandboxed preview"
        form={(props) => <SlidesForm {...props} />}
        show={(open) => <SlidesResult open={open as OpenRun<Presentation>} />}
      />
      <Assistant
        kind="email"
        title="Email assistant"
        badge="Drafts only"
        form={(props) => <EmailForm {...props} />}
        show={(open) => <EmailResult key={open.run.id} open={open as OpenRun<Email>} />}
      />
    </div>
  );
}

interface FormProps {
  isBusy: boolean;
  canStart: boolean;
  onStart: (run: Omit<Extract<StartRun, { kind: 'slides' }>, 'save_id'> | EmailStart) => void;
}
type EmailStart = Omit<Extract<StartRun, { kind: 'email' }>, 'save_id'>;

interface AssistantProps {
  kind: Exclude<RunKind, 'meeting'>;
  title: string;
  badge: string;
  form: (props: FormProps) => ReactNode;
  show: (open: OpenRun) => ReactNode;
}

/** One half of the page: the form, the earlier results, and the open one. */
function Assistant({ kind, title, badge, form, show }: AssistantProps) {
  const isOffline = useAppSelector(selectConnectionStatus) === 'unreachable';
  const [address, setAddress] = useSearchParams();
  const { data } = useGetRunsQuery(
    { kind, only_main: true, limit: 30 },
    { refetchOnMountOrArgChange: true },
  );
  const [startRun, { isLoading }] = useStartRunMutation();
  const [failure, setFailure] = useState<Failure | null>(null);
  const [isAgain, setIsAgain] = useState(false);
  const runs = data?.runs ?? [];
  const openId = address.get(kind) ?? runs[0]?.id ?? '';
  const run = useGetRunQuery(openId, {
    skip: !openId,
    refetchOnMountOrArgChange: true,
    pollingInterval: 15_000,
    skipPollingIfUnfocused: true,
  });
  const open = run.currentData;
  const showSkeleton = useSkeleton(Boolean(openId) && !open && !run.error);

  /** The other half of the page keeps what it shows. */
  function choose(id: string) {
    setAddress((values) => {
      values.set(kind, id);
      return values;
    });
  }

  const onStart: FormProps['onStart'] = async (values) => {
    const body = { ...values, save_id: crypto.randomUUID() };
    const result = await saveWithRetry(() => startRun(body));
    if ('failure' in result) {
      setFailure(result.failure);
      return;
    }
    setFailure(null);
    choose(result.data.run.id);
  };

  return (
    <section className={styles.card} aria-labelledby={`${kind}-title`}>
      <header>
        <h2 id={`${kind}-title`}>{title}</h2>
        <Pill tone="success" dot>
          {badge}
        </Pill>
      </header>
      {form({ isBusy: isLoading, canStart: !isOffline, onStart: (body) => void onStart(body) })}
      {failure && (
        <Notice tone="error" icon="circle-alert" title="Not started.">
          {failure.title} {failure.message}
        </Notice>
      )}
      {runs.length > 1 && (
        <FormField label={kind === 'slides' ? 'Your presentations' : 'Your messages'}>
          {(control) => (
            <Select
              {...control}
              value={runs.find(({ id }) => id === openId || id === open?.run.root_id)?.id ?? ''}
              options={runs.map((item) => ({ value: item.id, label: describe(item) }))}
              onChange={(event) => choose(event.target.value)}
            />
          )}
        </FormField>
      )}
      {showSkeleton && <ListSkeleton label="Loading the result…" rows={3} />}
      {run.error && !open && (
        <NotLoaded title="Could not load this result" error={run.error} onRetry={run.refetch} />
      )}
      {open && (
        <>
          <RunPanel open={open} />
          {open.result !== null && show(open)}
          <footer>
            <Button
              variant="secondary"
              icon={kind === 'slides' ? 'pencil' : 'refresh-cw'}
              disabled={isOffline || isActive(open.run)}
              onClick={() => setIsAgain(true)}
            >
              {kind === 'slides' ? 'Make changes' : 'Regenerate'}
            </Button>
            <Link to={`/runs?id=${open.run.id}`}>
              Steps<span className="visually-hidden"> of {open.run.title}</span>
            </Link>
          </footer>
        </>
      )}
      {isAgain && open && (
        <AgainDialog
          run={open.run}
          onStarted={({ id }) => choose(id)}
          onClose={() => setIsAgain(false)}
        />
      )}
    </section>
  );
}

function describe({ title, status, kind, created_at: createdAt }: Run): string {
  const state = kind === 'email' && status === 'done' ? 'Draft ready' : RUN_STATUS[status][1];
  return `${title} · ${whenOf(createdAt)} · ${state}`;
}

function SlidesForm({ isBusy, canStart, onStart }: FormProps) {
  const [isMissing, setIsMissing] = useState(false);

  function start(event: SyntheticEvent<HTMLFormElement>) {
    event.preventDefault();
    const values = new FormData(event.currentTarget);
    const read = (name: string) => String(values.get(name) ?? '').trim();
    setIsMissing(!read('topic'));
    if (!read('topic') || isBusy) return;
    onStart({
      kind: 'slides',
      topic: read('topic'),
      text: read('text'),
      use_documents: values.has('documents'),
      count: Number(read('count')),
      template: read('template') as Template,
      wish: '',
    });
  }

  return (
    <form className={styles.form} noValidate onSubmit={start}>
      <FormField
        label="Topic"
        name="topic"
        required
        maxLength={500}
        placeholder="Alpha steering update"
        autoComplete="off"
        error={isMissing ? 'Enter a topic.' : undefined}
      />
      <div className={styles.pair}>
        <FormField label="Template">
          {(control) => <Select {...control} name="template" options={TEMPLATES} />}
        </FormField>
        <FormField label="Slides">
          {(control) => <Select {...control} name="count" options={COUNTS} defaultValue="6" />}
        </FormField>
      </div>
      <details>
        <summary>Add a text to make it from</summary>
        <TextArea name="text" aria-label="Text to make it from" rows={5} maxLength={400_000} />
      </details>
      <label className={styles.check}>
        <input type="checkbox" name="documents" defaultChecked /> Look up facts in my documents
      </label>
      <Button type="submit" icon="presentation" loading={isBusy} disabled={!canStart}>
        Create presentation
      </Button>
    </form>
  );
}

function EmailForm({ isBusy, canStart, onStart }: FormProps) {
  const [isMissing, setIsMissing] = useState(false);

  function start(event: SyntheticEvent<HTMLFormElement>) {
    event.preventDefault();
    const values = new FormData(event.currentTarget);
    const read = (name: string) => String(values.get(name) ?? '').trim();
    setIsMissing(!read('text'));
    if (!read('text') || isBusy) return;
    onStart({
      kind: 'email',
      text: read('text'),
      wish: read('wish'),
      use_documents: values.has('documents'),
    });
  }

  return (
    <form className={styles.form} noValidate onSubmit={start}>
      <FormField
        label="Message to answer"
        error={isMissing ? 'Paste the message.' : undefined}
        help="Copy it from your mail app, best with the lines From and Subject."
      >
        {(control) => <TextArea {...control} name="text" rows={5} maxLength={100_000} />}
      </FormField>
      <FormField
        label="What do you want to say? (optional)"
        name="wish"
        maxLength={2000}
        placeholder="Say yes, but not before Friday"
        autoComplete="off"
      />
      <label className={styles.check}>
        <input type="checkbox" name="documents" defaultChecked /> Look up facts in my documents
      </label>
      <Button type="submit" icon="pencil" loading={isBusy} disabled={!canStart}>
        Write a draft
      </Button>
    </form>
  );
}

/**
 * The page was written by a model, so it is shown as if it came from a stranger. The empty sandbox
 * takes everything away from it: scripts, forms, links to other pages, and any way to reach Lumi.
 */
function SlidesResult({ open: { run, result } }: { open: OpenRun<Presentation> }) {
  const frame = useRef<HTMLIFrameElement>(null);
  if (!result) return null;
  const { title, slides, remarks, sources, html } = result;
  const count = slides.length + 1; // The title slide is not in the list.

  function download() {
    const url = URL.createObjectURL(new Blob([html], { type: 'text/html' }));
    const link = document.createElement('a');
    link.href = url;
    link.download = `${title.replace(/[^\p{L}\p{N}]+/gu, '-').slice(0, 60) || 'slides'}.html`;
    link.click();
    URL.revokeObjectURL(url);
  }

  return (
    <div className={styles.result}>
      <p className={styles.shield}>
        <Icon name="shield-check" />
        Runs in an isolated frame. It cannot read Lumi's data or open other pages.
      </p>
      <iframe
        key={run.id}
        ref={frame}
        className={styles.frame}
        title={`Presentation: ${title}`}
        sandbox=""
        referrerPolicy="no-referrer"
        srcDoc={html}
      />
      <p>
        {count} slides. Scroll inside the frame to see them all.
        {sources.length > 0 && ` Made from: ${sources.join('; ')}.`}
      </p>
      {remarks.length > 0 && (
        <ListNotice icon="triangle-alert">Look at this yourself: {remarks.join(' ')}</ListNotice>
      )}
      <details>
        <summary>Notes for the speaker</summary>
        <ol>
          {slides.map((slide, index) => (
            <li key={index} value={index + 2}>
              <strong>{slide.title}</strong> {slide.notes}
            </li>
          ))}
        </ol>
      </details>
      <div className={styles.actions}>
        <Button icon="download" onClick={download}>
          Download HTML file
        </Button>
        <Button
          variant="secondary"
          icon="presentation"
          onClick={() => void frame.current?.requestFullscreen()}
        >
          Full screen
        </Button>
      </div>
    </div>
  );
}
