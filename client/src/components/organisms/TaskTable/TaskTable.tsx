import { Marked } from '@/components/atoms/Marked';
import { Pill, type Tone } from '@/components/atoms/Pill/Pill';
import type { Found, Priority, Task } from '@/types/api';
import { classNames } from '@/utils/classNames';
import { formatDue, isPast } from '@/utils/dates';
import styles from './TaskTable.module.scss';

const PRIORITIES: Record<Priority, [Tone, string]> = {
  high: ['error', 'High'],
  medium: ['warning', 'Medium'],
  low: ['neutral', 'Low'],
};

interface TaskTableProps {
  items: Found<Task>[];
  /** The names by id. A project in the trash is missing here, and is not shown. */
  projects: Map<string, string>;
  openId: string | null;
  canSave: boolean;
  onOpen: (task: Task) => void;
  onToggle: (task: Task) => void;
}

export function TaskTable(props: TaskTableProps) {
  const { items, projects, openId, canSave, onOpen, onToggle } = props;
  return (
    <div className={styles.card}>
      <table>
        <caption className="visually-hidden">Tasks</caption>
        <thead>
          <tr>
            <th scope="col">
              <span className="visually-hidden">Done</span>
            </th>
            <th scope="col">Task</th>
            <th scope="col">Project</th>
            <th scope="col">Due</th>
            <th scope="col">Priority</th>
          </tr>
        </thead>
        <tbody>
          {items.map(({ record: task, title, extract }) => {
            const isDone = task.status === 'done';
            const isLate = !isDone && task.due !== null && isPast(task.due);
            const [tone, priority] = PRIORITIES[task.priority];
            return (
              <tr key={task.id} className={classNames(task.id === openId && styles.open)}>
                <td>
                  <label className={styles.check}>
                    <input
                      type="checkbox"
                      aria-label={`Done: ${task.title}`}
                      checked={isDone}
                      disabled={!canSave}
                      onChange={() => onToggle(task)}
                    />
                  </label>
                </td>
                <th scope="row">
                  <button
                    type="button"
                    className={classNames(styles.title, isDone && styles.done)}
                    aria-current={task.id === openId || undefined}
                    onClick={() => onOpen(task)}
                  >
                    <Marked parts={title} />
                  </button>
                  {extract.some((part) => part.is_match) && (
                    <p>
                      <Marked parts={extract} />
                    </p>
                  )}
                </th>
                <td>{projects.get(task.project_id ?? '')}</td>
                <td className={classNames(isLate && styles.late)}>
                  {task.due && formatDue(task.due)}
                  {isLate && <span> · Overdue</span>}
                </td>
                <td>
                  <Pill tone={tone} dot>
                    {priority}
                  </Pill>
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}
