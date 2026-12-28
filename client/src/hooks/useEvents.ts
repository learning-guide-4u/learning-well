import { useState } from 'react';
import {
  useChangeEventMutation,
  useCreateEventMutation,
  useDeleteRecordMutation,
  useRestoreVersionMutation,
  useUnderstandMutation,
} from '@/api/lumiApi';
import { useToast } from '@/components/organisms/Toaster/Toaster';
import type { CalendarEvent, EventChanges, Outcome, Scope } from '@/types/api';
import { localZone } from '@/utils/dates';
import { saveWithRetry, type SaveResult } from '@/utils/saveWithRetry';
import { useTrash } from './useRecords';

/** A change to one time of an event. For a repeating event, the user still has to say to which. */
export interface EventChange {
  event: CalendarEvent;
  /** The day that names this time. */
  day: string;
  action: 'change' | 'delete' | 'undo';
  changes: EventChanges;
  onRetry?: (attempt: number) => void;
}

export interface Choice {
  scope: Scope;
  reason: string;
}

export type EventSave = SaveResult<Outcome & { scope: Scope }>;

/** A preview needs a save id too, but nothing is saved with it. */
const NO_SAVE = '00000000-0000-4000-8000-000000000000';
const DONE = { change: 'Event saved', delete: 'Event deleted', undo: 'Back to normal' };

const bodyOf = ({ event, day, action, changes }: EventChange, { scope, reason }: Choice) => ({
  id: event.id,
  baseVersion: event.version,
  day,
  scope,
  action,
  changes: reason && scope === 'this' ? { ...changes, reason } : changes,
});

/**
 * The one way in which the calendar changes events. The form, dragging, deleting and "Undo" all
 * come through here, so all of them ask the same question and can be undone.
 */
export function useEvents() {
  const toast = useToast();
  const { remove } = useTrash();
  const [createEvent] = useCreateEventMutation();
  const [changeEvent] = useChangeEventMutation();
  const [understand] = useUnderstandMutation();
  const [deleteRecord] = useDeleteRecordMutation();
  const [restoreVersion] = useRestoreVersionMutation();
  const [question, setQuestion] = useState<{
    change: EventChange;
    answer: (choice: Choice | null) => void;
  } | null>(null);

  async function choose(change: EventChange): Promise<Choice | null> {
    if (change.action === 'undo') return { scope: 'this', reason: '' };
    if (!change.event.repeat) return { scope: 'all', reason: '' };
    const choice = await new Promise<Choice | null>((answer) => setQuestion({ change, answer }));
    setQuestion(null);
    return choice;
  }

  /** Returns null if the user changed their mind. */
  async function change(wanted: EventChange): Promise<EventSave | null> {
    const choice = await choose(wanted);
    if (!choice) return null;
    const { scope } = choice;
    if (wanted.action === 'delete' && scope === 'all') {
      const failure = await remove(wanted.event);
      const data = { event: null, new_event: null, dropped: [], clashes: [], scope };
      return failure ? { failure } : { data };
    }
    const saveId = crypto.randomUUID();
    const result = await saveWithRetry(
      () => changeEvent({ ...bodyOf(wanted, choice), saveId }),
      wanted.onRetry,
    );
    if ('failure' in result) return result;
    toast({
      text: DONE[wanted.action],
      action: { label: 'Undo', onClick: () => void takeBack(result.data) },
    });
    return { data: { ...result.data, scope } };
  }

  /** The same for a change without a form, where a failure has no other place to be shown. */
  async function changeNow(wanted: EventChange) {
    const result = await change(wanted);
    if (result && 'failure' in result) {
      toast({ tone: 'error', text: `Not saved. ${result.failure.title}` });
    }
    return result && 'data' in result ? result.data : null;
  }

  /** Brings back the version from before a change. A split also made a new series, which goes. */
  async function takeBack({ event, new_event: added }: Outcome) {
    if (!event) return;
    const saveId = crypto.randomUUID();
    const { id, version } = event;
    const target = { id, number: version - 1, baseVersion: version, saveId };
    let result: SaveResult<unknown> = await saveWithRetry(() => restoreVersion(target));
    if (added && 'data' in result) result = await saveWithRetry(() => deleteRecord(added.id));
    toast(
      'failure' in result
        ? { tone: 'error', text: `Not undone. ${result.failure.title}` }
        : { text: 'The change is undone' },
    );
  }

  async function create(
    saveId: string,
    event: EventChanges,
    onRetry: (attempt: number) => void,
  ): Promise<EventSave> {
    const result = await saveWithRetry(() => createEvent({ saveId, event }), onRetry);
    if ('failure' in result) return result;
    toast({ text: 'Event saved' });
    return { data: { ...result.data, scope: 'all' } };
  }

  /** What would happen. A problem is not reported, because saving reports it. */
  async function preview(wanted: EventChange, scope: Scope): Promise<Outcome | null> {
    const body = bodyOf(wanted, { scope, reason: '' });
    return (await changeEvent({ ...body, saveId: NO_SAVE, preview: true })).data ?? null;
  }

  async function previewNew(event: EventChanges): Promise<Outcome | null> {
    return (await createEvent({ saveId: NO_SAVE, event, preview: true })).data ?? null;
  }

  /** Not repeated after a failure, because the user may already have typed something else. */
  const read = (text: string) => understand({ text, zone: localZone() });

  return { question, change, changeNow, create, preview, previewNew, read };
}
