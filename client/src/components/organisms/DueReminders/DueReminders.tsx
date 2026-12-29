import { Button } from '@/components/atoms/Button/Button';
import { Icon } from '@/components/atoms/Icon/Icon';
import type { Job } from '@/types/work';
import { explainJob, whenOf } from '@/utils/work';
import styles from './DueReminders.module.scss';

interface DueRemindersProps {
  reminders: Job[];
  onSeen: (reminder: Job) => void;
}

/** Reminders that rang. They stay on every screen until the user has seen them. */
export function DueReminders({ reminders, onSeen }: DueRemindersProps) {
  return (
    // Always present, because screen readers announce only changes inside a known region.
    <div role="status" className={reminders.length ? styles.box : undefined}>
      {reminders.length > 0 && (
        <ul>
          {reminders.map((job) => {
            const reason = explainJob(job, Date.parse(job.finished_at ?? job.due_at));
            return (
              <li key={job.id}>
                <Icon name="bell-ring" />
                <p>
                  <strong>{job.title}</strong> <span>{reason || whenOf(job.due_at)}</span>
                </p>
                <Button
                  variant="secondary"
                  icon="check"
                  aria-label={`Got it: ${job.title}`}
                  onClick={() => onSeen(job)}
                >
                  Got it
                </Button>
              </li>
            );
          })}
        </ul>
      )}
    </div>
  );
}
