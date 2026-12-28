import type { Due, Priority, Task, TaskChanges } from '@/types/api';
import { localZone, toInstant } from './dates';
import { z } from './schema';

export const MAX_NOTES = 2000;

/** What the user types. The due date is in parts, because the time is optional. */
export interface TaskValues {
  title: string;
  date: string;
  time: string;
  zone: string;
  project_id: string;
  priority: Priority;
  notes: string;
}

export const taskSchema = z
  .object({
    title: z.string().check(
      z.refine((text) => text.trim() !== '', 'Enter a title'),
      z.maxLength(200, 'Use up to 200 characters'),
    ),
    date: z.string(),
    time: z.string(),
    zone: z.string(),
    project_id: z.string(),
    priority: z.enum(['low', 'medium', 'high']),
    notes: z.string().check(z.maxLength(MAX_NOTES, `Use up to ${MAX_NOTES} characters`)),
  })
  .check(
    z.refine(({ date, time }) => !time || Boolean(date), {
      path: ['date'],
      message: 'Choose a date for this time',
    }),
    z.refine(({ date, time, zone }) => !date || !time || toInstant(date, time, zone) !== null, {
      path: ['time'],
      message: 'The clocks change here, so this time does not exist on that day',
    }),
  );

export function toValues(task: Task | null): TaskValues {
  const due = task?.due ?? null;
  const moment = typeof due === 'string' ? null : due;
  return {
    title: task?.title ?? '',
    // The backend writes the moment in its own zone, so these are the numbers on that clock.
    date: moment ? moment.at.slice(0, 10) : typeof due === 'string' ? due : '',
    time: moment ? moment.at.slice(11, 16) : '',
    zone: moment?.zone ?? localZone(),
    project_id: task?.project_id ?? '',
    priority: task?.priority ?? 'medium',
    notes: task?.notes ?? '',
  };
}

/** The fields that differ from the saved task, in the form that the backend expects. */
export function toChanges(values: TaskValues, saved: TaskValues): TaskChanges {
  const { title, project_id: project, priority, notes } = values;
  const changes: TaskChanges = {};
  if (title !== saved.title) changes.title = title;
  if (project !== saved.project_id) changes.project_id = project || null;
  if (priority !== saved.priority) changes.priority = priority;
  if (notes !== saved.notes) changes.notes = notes;
  const isSameZone = values.zone === saved.zone || !values.time;
  if (values.date !== saved.date || values.time !== saved.time || !isSameZone) {
    changes.due = toDue(values);
  }
  return changes;
}

function toDue({ date, time, zone }: TaskValues): Due | null {
  if (!date || !time) return date || null;
  return { at: toInstant(date, time, zone) ?? '', zone };
}
