import { useState, type SyntheticEvent } from 'react';
import { useCreateRecordMutation, useUpdateRecordMutation } from '@/api/lumiApi';
import {
  useCancelJobMutation,
  useGetRemindersQuery,
  useGetUploadsQuery,
  useRemoveUploadMutation,
} from '@/api/workApi';
import emptyList from '@/assets/illustrations/ill-empty-list.svg';
import errorImage from '@/assets/illustrations/ill-error.svg';
import { Button } from '@/components/atoms/Button/Button';
import { Pill } from '@/components/atoms/Pill/Pill';
import { FormField } from '@/components/molecules/FormField/FormField';
import { ListNotice, ListSkeleton, ListState } from '@/components/molecules/ListState/ListState';
import { ReminderForm } from '@/components/organisms/ReminderForm/ReminderForm';
import { useToast } from '@/components/organisms/Toaster/Toaster';
import { UploadPanel } from '@/components/organisms/UploadPanel/UploadPanel';
import { useNow } from '@/hooks/useBrowser';
import { useTrash } from '@/hooks/useRecords';
import { useSkeleton } from '@/hooks/useSkeleton';
import { addFiles, forgetUpload, pauseUpload, resumeUpload, useSending } from '@/hooks/useUploads';
import { selectConnectionStatus } from '@/store/connectionSlice';
import { useAppSelector } from '@/store/store';
import type { Job, Reminder, ReminderItem, ReminderValues } from '@/types/work';
import { localZone, toInstant, today } from '@/utils/dates';
import { saveWithRetry, toFailure } from '@/utils/saveWithRetry';
import { clockOf, explainJob, RULES, showLength, showRule, toRepeat, whenOf } from '@/utils/work';
import styles from './RemindersPage.module.scss';

/** The briefing is made only once, even if two windows turn it on at the same time. */
const BRIEFING_ID = '3b1f7a52-9c0e-4f0a-8d55-0a7c1e2b4d60';
// The live feed brings the news. Asking again is only for the case that the feed has a problem.
const FRESH = {
  refetchOnFocus: true,
  refetchOnMountOrArgChange: true,
  pollingInterval: 15_000,
  skipPollingIfUnfocused: true,
};

/** Reminders, the daily briefing, and files on their way into Lumi. */
export default function RemindersPage() {
  const isOffline = useAppSelector(selectConnectionStatus) === 'unreachable';
  const { data, error, isLoading, refetch } = useGetRemindersQuery(undefined, FRESH);
  const uploads = useGetUploadsQuery(undefined, FRESH);
  const sending = useSending();
  const showSkeleton = useSkeleton(isLoading);
  const isImporting = uploads.data?.some(({ job }) => job?.status === 'running');
  const now = useNow(isImporting ? 1_000 : 30_000);
  const [form, setForm] = useState<{ reminder: Reminder | null; saveId: string } | null>(null);
  const [createRecord] = useCreateRecordMutation();
  const [updateRecord] = useUpdateRecordMutation();
  const [removeUpload] = useRemoveUploadMutation();
  const [cancelJob] = useCancelJobMutation();
  const { remove } = useTrash();
  const toast = useToast();

  /** Returns what went wrong, or null. */
  async function save(
    reminder: Reminder | null,
    changes: Partial<Reminder> | ReminderValues,
    saveId: string,
  ) {
    const result = await saveWithRetry<unknown>(() =>
      reminder
        ? updateRecord({ id: reminder.id, saveId, baseVersion: reminder.version, changes })
        : createRecord({ saveId, record: { kind: 'reminder', ...changes } }),
    );
    return 'failure' in result ? result.failure : null;
  }

  async function run(work: () => Promise<{ data?: unknown; error?: unknown }>, problem: string) {
    const result = await saveWithRetry(work);
    if ('failure' in result) toast({ tone: 'error', text: `${problem} ${result.failure.title}` });
  }

  async function dropUpload(id: string) {
    forgetUpload(id);
    if (uploads.data?.some((upload) => upload.id === id)) {
      await run(() => removeUpload(id), 'Not removed.');
    } else {
      // It may have reached the backend a moment ago.
      const { data: latest } = await uploads.refetch();
      if (latest?.some((upload) => upload.id === id)) {
        await run(() => removeUpload(id), 'Not removed.');
      }
    }
  }

  if (showSkeleton) return <ListSkeleton label="Loading your reminders…" />;
  if (!data) {
    if (!error) return null;
    return (
      <ListState
        isProblem
        image={errorImage}
        title="Could not load your reminders"
        action={
          <Button variant="secondary" icon="refresh-cw" onClick={() => void refetch()}>
            Try again
          </Button>
        }
      >
        {toFailure(error).title} {toFailure(error).message}
      </ListState>
    );
  }

  const reminders = data.filter(({ reminder }) => reminder.what === 'reminder');
  const briefing = data.find(({ reminder }) => reminder.what === 'briefing');
  return (
    <div className={styles.page}>
      {isOffline && (
        <ListNotice icon="wifi-off">
          The backend cannot be reached. This is what Lumi last saw.
        </ListNotice>
      )}
      <div>
        <section className={styles.card} aria-labelledby="reminders">
          <header>
            <h2 id="reminders">Reminders</h2>
            <NotifyButton />
            <Button
              icon="plus"
              data-shortcut="n"
              onClick={() => setForm({ reminder: null, saveId: crypto.randomUUID() })}
            >
              New reminder
            </Button>
          </header>
          {reminders.length === 0 ? (
            <ListState image={emptyList} title="No reminders yet">
              Lumi can remind you once, or again and again.
            </ListState>
          ) : (
            <ul>
              {reminders.map((item) => (
                <ReminderRow
                  key={item.reminder.id}
                  item={item}
                  now={now}
                  onOpen={() => setForm({ reminder: item.reminder, saveId: crypto.randomUUID() })}
                />
              ))}
            </ul>
          )}
        </section>
        <Briefing
          key={briefing?.reminder.version}
          item={briefing}
          now={now}
          canSave={!isOffline}
          onSave={async (changes) => {
            const id = briefing ? crypto.randomUUID() : BRIEFING_ID;
            const failure = await save(briefing?.reminder ?? null, changes, id);
            toast(
              failure
                ? { tone: 'error', text: `Not saved. ${failure.title}` }
                : { text: 'The daily briefing is saved' },
            );
          }}
        />
      </div>
      <UploadPanel
        sending={sending}
        uploads={uploads.data ?? []}
        now={now}
        onAdd={addFiles}
        onPause={pauseUpload}
        onResume={resumeUpload}
        onRemove={(id) => void dropUpload(id)}
        onCancelJob={(id) => void run(() => cancelJob(id), 'Not cancelled.')}
      />
      {form && (
        <ReminderForm
          reminder={form.reminder}
          canSave={!isOffline}
          onSave={async (values, force) => {
            const latest = data.find(({ reminder }) => reminder.id === form.reminder?.id);
            const base = force ? (latest?.reminder ?? form.reminder) : form.reminder;
            const saveId = force ? crypto.randomUUID() : form.saveId;
            const failure = await save(base, values, saveId);
            if (failure) {
              // The next try has other content, so it needs an id of its own.
              if (form.reminder) setForm({ ...form, saveId: crypto.randomUUID() });
              if (failure.kind === 'changed_elsewhere') void refetch();
              return failure;
            }
            toast({ text: `“${values.title}” is saved` });
            setForm(null);
            return null;
          }}
          onDelete={async () => {
            const failure = form.reminder && (await remove(form.reminder));
            if (!failure) setForm(null);
            return failure;
          }}
          onClose={() => setForm(null)}
        />
      )}
    </div>
  );
}

interface ReminderRowProps {
  item: ReminderItem;
  now: number;
  onOpen: () => void;
}

function ReminderRow({ item: { reminder, next_at: nextAt, last }, now, onOpen }: ReminderRowProps) {
  const rule = showRule(reminder);
  return (
    <li>
      <div>
        <button type="button" className={styles.title} onClick={onOpen}>
          {reminder.title}
        </button>
        <p>
          {nextAt ? `${whenOf(nextAt, now)} · ${rule}` : `Over · ${rule}`}
          {reminder.start.zone !== localZone() && ` · set in ${reminder.start.zone}`}
        </p>
        {last && <Missed job={last} now={now} />}
      </div>
      <Pill>{RULES[reminder.missed]}</Pill>
    </li>
  );
}

/** What happened to a time that was missed, or when it rang last. */
function Missed({ job, now }: { job: Job; now: number }) {
  if (!job.missed) return <p>Last time: {whenOf(job.finished_at ?? job.due_at, now)}</p>;
  const at = job.status === 'done' && job.finished_at;
  return (
    <p className={styles.missed}>
      {explainJob({ ...job, note: '' }, now)}
      {at && ` It ran ${whenOf(at, now)}.`}
    </p>
  );
}

interface BriefingProps {
  item: ReminderItem | undefined;
  now: number;
  canSave: boolean;
  onSave: (changes: Partial<Reminder>) => Promise<void>;
}

function Briefing({ item, now, canSave, onSave }: BriefingProps) {
  const [isSaving, setIsSaving] = useState(false);
  const isOn = item?.reminder.is_on ?? false;
  const last = item?.last;
  const took =
    last?.started_at && last.finished_at
      ? Date.parse(last.finished_at) - Date.parse(last.started_at)
      : null;

  async function save(changes: Partial<Reminder>) {
    setIsSaving(true);
    await onSave(changes);
    setIsSaving(false);
  }

  /** The briefing begins today, at this time on the clock of wherever the user is. */
  function at(time: string): Partial<Reminder> {
    const zone = localZone();
    const start = toInstant(today(), time, zone) ?? new Date().toISOString();
    return {
      title: 'Daily briefing',
      what: 'briefing',
      start: { at: start, zone },
      repeat: toRepeat('day'),
      is_on: true,
    };
  }

  function submit(event: SyntheticEvent<HTMLFormElement>) {
    event.preventDefault();
    const time = String(new FormData(event.currentTarget).get('time'));
    if (time) void save(at(time));
  }

  return (
    <section className={styles.card} aria-labelledby="briefing">
      <header>
        <h2 id="briefing">Daily briefing</h2>
        <Pill tone={isOn ? 'success' : 'neutral'} dot>
          {isOn ? 'On' : 'Off'}
        </Pill>
      </header>
      <p>
        Your calendar, what is due and what is late, every day at your local time, wherever you are.
        If the laptop was off, a morning briefing comes late, but only until 12:00.
      </p>
      <form className={styles.time} onSubmit={submit}>
        <FormField
          label="Every day at"
          name="time"
          type="time"
          required
          defaultValue={item ? clockOf(item.reminder.start) : '07:30'}
        />
        <Button type="submit" variant="secondary" loading={isSaving} disabled={!canSave}>
          {isOn ? 'Change time' : 'Turn on'}
        </Button>
        {isOn && (
          <Button variant="ghost" disabled={!canSave} onClick={() => void save({ is_on: false })}>
            Turn off
          </Button>
        )}
      </form>
      {isOn && item?.next_at && <p>Next: {whenOf(item.next_at, now)}</p>}
      {last && <Missed job={last} now={now} />}
      {last?.status === 'done' && (
        <details open>
          <summary>
            The briefing from {whenOf(last.finished_at ?? last.due_at, now)}
            {took !== null && ` (took ${showLength(took)})`}
          </summary>
          <p className={styles.briefing}>{last.note}</p>
        </details>
      )}
    </section>
  );
}

/** Asks the browser for permission, but only when the user wants it. */
function NotifyButton() {
  const [state, setState] = useState(() =>
    'Notification' in window ? Notification.permission : 'denied',
  );
  if (state !== 'default') return null;
  return (
    <Button
      variant="ghost"
      icon="bell-ring"
      onClick={() => void Notification.requestPermission().then(setState)}
    >
      Also ring when Lumi is hidden
    </Button>
  );
}
