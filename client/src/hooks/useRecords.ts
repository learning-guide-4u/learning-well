import {
  useCreateRecordMutation,
  useDeleteRecordMutation,
  useRestoreRecordMutation,
} from '@/api/lumiApi';
import { useToast } from '@/components/organisms/Toaster/Toaster';
import type { DatedItem } from '@/types/api';
import { saveWithRetry } from '@/utils/saveWithRetry';

type Item = DatedItem['record'];

/** Moves items to the trash and back, and offers to undo it. */
export function useTrash() {
  const toast = useToast();
  const [deleteRecord] = useDeleteRecordMutation();
  const [restoreRecord] = useRestoreRecordMutation();

  /** Returns what went wrong, or null. */
  async function remove(record: Item) {
    const result = await saveWithRetry(() => deleteRecord(record.id));
    if ('failure' in result) {
      toast({ tone: 'error', text: `Not deleted. ${result.failure.title}` });
      return result.failure;
    }
    toast({
      text: `“${nameOf(record)}” is in the trash`,
      action: { label: 'Undo', onClick: () => void restore(record) },
    });
    return null;
  }

  /** Returns whether the item is back. */
  async function restore(record: Item) {
    const result = await saveWithRetry(() => restoreRecord(record.id));
    if ('failure' in result) {
      toast({ tone: 'error', text: `Not restored. ${result.failure.title}` });
      return false;
    }
    toast({ text: `“${nameOf(record)}” is back` });
    return true;
  }

  return { remove, restore };
}

/** Makes an empty note, which the user then fills. Used by the Notes screen and the quick menu. */
export function useNewNote() {
  const toast = useToast();
  const [createRecord, { isLoading: isCreating }] = useCreateRecordMutation();

  /** Returns the id of the note, or null if that did not work. */
  async function create() {
    const saveId = crypto.randomUUID();
    const result = await saveWithRetry(() => createRecord({ saveId, record: { kind: 'note' } }));
    if ('data' in result) return result.data.id;
    toast({ tone: 'error', text: `No note was made. ${result.failure.title}` });
    return null;
  }

  return { create, isCreating };
}

/** Only the title of a note or a chat may be empty. A memory has a text instead of a title. */
export const nameOf = ({ kind, title, text }: Item) =>
  title || (kind === 'memory' && text?.slice(0, 80)) || `Untitled ${kind}`;
