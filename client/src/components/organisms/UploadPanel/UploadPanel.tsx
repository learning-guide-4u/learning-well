import { useRef, useState, type ReactNode } from 'react';
import { Button } from '@/components/atoms/Button/Button';
import { Icon } from '@/components/atoms/Icon/Icon';
import { Pill } from '@/components/atoms/Pill/Pill';
import type { Sending } from '@/hooks/useUploads';
import type { Upload } from '@/types/work';
import { classNames } from '@/utils/classNames';
import { showSize } from '@/utils/files';
import { explainJob, percentOf, STATUS, timeLeft } from '@/utils/work';
import styles from './UploadPanel.module.scss';

interface UploadPanelProps {
  /** What this window sends. */
  sending: Sending[];
  /** What the backend knows. */
  uploads: Upload[];
  now: number;
  onAdd: (files: File[]) => void;
  onPause: (id: string) => void;
  onResume: (id: string) => void;
  /** Cancels an upload, or takes a finished one off the list. */
  onRemove: (id: string) => void;
  onCancelJob: (jobId: string) => void;
}

const ACCEPTED = '.txt,.md,.csv,.ics,.docx,.pdf,.zip';

/** Files on their way into Lumi, and the imports that follow. */
export function UploadPanel(props: UploadPanelProps) {
  const { sending, uploads, now, onAdd, onPause, onResume, onRemove, onCancelJob } = props;
  const input = useRef<HTMLInputElement>(null);
  const [isOver, setIsOver] = useState(false);
  const own = new Set(sending.map(({ id }) => id));
  const others = uploads.filter(({ id }) => !own.has(id));

  return (
    <section className={styles.card} aria-labelledby="uploads">
      <header>
        <h2 id="uploads">Uploads and imports</h2>
        <Button variant="secondary" icon="upload" onClick={() => input.current?.click()}>
          Add files
        </Button>
      </header>
      <input
        ref={input}
        type="file"
        multiple
        hidden
        accept={ACCEPTED}
        data-testid="files"
        onChange={({ target }) => {
          onAdd([...(target.files ?? [])]);
          target.value = ''; // The same file can be chosen again.
        }}
      />
      <div
        className={classNames(styles.drop, isOver && styles.over)}
        onDragOver={(event) => {
          event.preventDefault();
          setIsOver(true);
        }}
        onDragLeave={() => setIsOver(false)}
        onDrop={(event) => {
          event.preventDefault();
          setIsOver(false);
          onAdd([...event.dataTransfer.files]);
        }}
      >
        <Icon name="upload" size={20} />
        <p>
          Drop files here. Text, Markdown, Word and PDF documents become notes, calendar files
          (.ics) become events. A .zip can hold many of them.
        </p>
      </div>
      {sending.length + others.length > 0 && (
        <ul>
          {sending.map((item) => (
            <SendingRow key={item.id} item={item} {...{ onPause, onResume, onRemove }} />
          ))}
          {others.map((upload) => (
            <UploadRow key={upload.id} {...{ upload, now, onRemove, onCancelJob }} />
          ))}
        </ul>
      )}
    </section>
  );
}

type Handlers = Pick<UploadPanelProps, 'onPause' | 'onResume' | 'onRemove' | 'onCancelJob'>;

function SendingRow(props: { item: Sending } & Omit<Handlers, 'onCancelJob'>) {
  const { item, onPause, onResume, onRemove } = props;
  const { id, name, size, received, state, reason } = item;
  const percent = percentOf(received, size);
  if (state === 'refused') {
    return (
      <Row name={name} detail={reason} status={<Pill tone="error">Not accepted</Pill>}>
        <IconButton icon="x" label={`Dismiss ${name}`} onClick={() => onRemove(id)} />
      </Row>
    );
  }
  const details = {
    sending: `${showSize(size)} · uploading`,
    paused: `${showSize(size)} · paused at ${percent}%`,
    lost: `${showSize(size)} · connection lost at ${percent}%. Lumi tries again by itself`,
  };
  return (
    <Row
      name={name}
      detail={details[state]}
      bar={{ done: received, total: size }}
      status={
        state === 'sending' ? (
          `${percent}%`
        ) : (
          <Pill tone={state === 'lost' ? 'warning' : 'neutral'} dot>
            {state === 'lost' ? 'Reconnecting' : 'Paused'}
          </Pill>
        )
      }
    >
      {state === 'paused' ? (
        <IconButton icon="play" label={`Resume ${name}`} onClick={() => onResume(id)} />
      ) : (
        <IconButton icon="pause" label={`Pause ${name}`} onClick={() => onPause(id)} />
      )}
      <IconButton icon="x" label={`Cancel ${name}`} onClick={() => onRemove(id)} />
    </Row>
  );
}

function UploadRow(
  props: { upload: Upload; now: number } & Omit<Handlers, 'onPause' | 'onResume'>,
) {
  const { upload, now, onRemove, onCancelJob } = props;
  const { id, name, size, received, status, note, job } = upload;
  const dismiss = <IconButton icon="x" label={`Dismiss ${name}`} onClick={() => onRemove(id)} />;
  if (status === 'uploading') {
    const percent = percentOf(received, size);
    return (
      <Row
        name={name}
        detail={`${showSize(size)} · interrupted at ${percent}%. Add the same file again to go on`}
        bar={{ done: received, total: size }}
        status={<Pill dot>Interrupted</Pill>}
      >
        <IconButton icon="x" label={`Cancel ${name}`} onClick={() => onRemove(id)} />
      </Row>
    );
  }
  if (!job) {
    return (
      <Row
        name={name}
        detail={note || showSize(size)}
        status={status === 'blocked' && <Pill tone="error">Safety check</Pill>}
      >
        {dismiss}
      </Row>
    );
  }
  if (job.status === 'running' && job.total > 0) {
    const what = job.total === 1 ? 'Importing' : `Importing ${job.total} documents`;
    const left = timeLeft(job, now);
    return (
      <Row
        name={name}
        detail={`${what} · ${percentOf(job.done, job.total)}%${left ? ` · ${left}` : ''}`}
        bar={{ done: job.done, total: job.total }}
      >
        <Button variant="secondary" onClick={() => onCancelJob(job.id)}>
          Cancel import
        </Button>
      </Row>
    );
  }
  const [tone, label] = STATUS[job.status];
  const isOpen = ['waiting', 'running', 'retrying'].includes(job.status);
  return (
    <Row
      name={name}
      detail={explainJob(job, now) || showSize(size)}
      status={
        <Pill tone={tone} dot>
          {label}
        </Pill>
      }
    >
      {isOpen ? (
        <Button variant="secondary" onClick={() => onCancelJob(job.id)}>
          Cancel import
        </Button>
      ) : (
        dismiss
      )}
    </Row>
  );
}

interface RowProps {
  name: string;
  detail: string;
  bar?: { done: number; total: number };
  status?: ReactNode;
  children: ReactNode;
}

const Row = ({ name, detail, bar, status, children }: RowProps) => (
  <li>
    <Icon name="file-text" size={18} />
    <div>
      <strong>{name}</strong>
      <p>{detail}</p>
      {bar && <progress aria-label={`Progress of ${name}`} max={bar.total} value={bar.done} />}
    </div>
    {status}
    {children}
  </li>
);

interface IconButtonProps {
  icon: string;
  label: string;
  onClick: () => void;
}

const IconButton = ({ icon, label, onClick }: IconButtonProps) => (
  <button type="button" className={styles.icon} aria-label={label} title={label} onClick={onClick}>
    <Icon name={icon} />
  </button>
);
