import { useEffect, useState } from 'react';
import { Button } from '@/components/atoms/Button/Button';
import { Icon } from '@/components/atoms/Icon/Icon';
import { Dialog } from '@/components/molecules/Dialog/Dialog';
import { FormField } from '@/components/molecules/FormField/FormField';
import type { Choice, EventChange } from '@/hooks/useEvents';
import type { Outcome, Scope } from '@/types/api';
import { showMoment, showRepeat, showTimes } from '@/utils/calendar';
import { localZone, showDay } from '@/utils/dates';
import { describeClashes } from './EventForm';
import styles from './EventForm.module.scss';

interface ScopeDialogProps {
  change: EventChange;
  onPreview: (change: EventChange, scope: Scope) => Promise<Outcome | null>;
  /** Null if the user changed their mind. */
  onAnswer: (choice: Choice | null) => void;
}

/** Asks which times of a repeating event should change, and says what that would do. */
export function ScopeDialog({ change, onPreview, onAnswer }: ScopeDialogProps) {
  const { event, day, action, changes } = change;
  const isDelete = action === 'delete';
  const isShared = 'repeat' in changes || 'attendees' in changes || 'project_id' in changes;
  const isFirst =
    day === (typeof event.start === 'string' ? event.start : event.start.at.slice(0, 10));
  const [scope, setScope] = useState<Scope>(isShared ? (isFirst ? 'all' : 'following') : 'this');
  const [reason, setReason] = useState('');
  const [result, setResult] = useState<{ scope: Scope; outcome: Outcome | null }>();
  const outcome = result?.scope === scope ? result.outcome : null;
  const zone = localZone();
  const date = showMoment(day, zone);

  useEffect(() => {
    let isCurrent = true;
    void onPreview(change, scope).then((found) => {
      if (isCurrent) setResult({ scope, outcome: found });
    });
    return () => {
      isCurrent = false;
    };
    // The question stays the same while the window is open.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [scope]);

  const options: { value: Scope; label: string; help: string; isOff?: boolean }[] = [
    {
      value: 'this',
      label: 'Only this event',
      help: isShared
        ? 'Not possible, because the repeat, the people and the project are the same for all'
        : isDelete
          ? `${date} is skipped`
          : `${date} becomes an exception`,
      isOff: isShared,
    },
    {
      value: 'following',
      label: 'This and following events',
      help: isDelete ? `The series ends before ${date}` : `Starts a new series from ${date}`,
    },
    {
      value: 'all',
      label: 'All events',
      help: isDelete ? 'Moves the whole series to the trash' : 'Exceptions are kept',
    },
  ];
  const changed = scope === 'this' ? null : (outcome?.new_event ?? outcome?.event);

  return (
    <Dialog
      title={isDelete ? 'Delete repeating event' : 'Edit repeating event'}
      onClose={() => onAnswer(null)}
    >
      <form
        className={styles.form}
        onSubmit={(submit) => {
          submit.preventDefault();
          onAnswer({ scope, reason: reason.trim() });
        }}
      >
        <p>
          {changes.start && changes.end
            ? `You changed the time to ${showTimes({ start: changes.start, end: changes.end }, zone)}. `
            : ''}
          Which events should {isDelete ? 'be deleted' : 'change'}?
        </p>
        <div role="radiogroup" aria-label="Which events" className={styles.scopes}>
          {options
            // From the first event on, "following" is the same as "all".
            .filter(({ value }) => value !== 'following' || !isFirst)
            .map(({ value, label, help, isOff }) => (
              <label key={value}>
                <input
                  type="radio"
                  name="scope"
                  data-autofocus={scope === value || undefined}
                  checked={scope === value}
                  disabled={isOff}
                  onChange={() => setScope(value)}
                />
                <span>
                  <strong>{label}</strong>
                  <span>{help}</span>
                </span>
              </label>
            ))}
        </div>
        {scope === 'this' && (
          <FormField
            label="Reason (optional)"
            autoComplete="off"
            maxLength={200}
            placeholder="travel"
            value={reason}
            onChange={(event) => setReason(event.target.value)}
          />
        )}
        <div role="status" className={styles.form}>
          {changed?.repeat && !isDelete && (
            <p className={styles.note}>
              <Icon name="repeat" /> {showRepeat(changed, changed.repeat)}
            </p>
          )}
          {outcome && outcome.dropped.length > 0 && (
            <p className={styles.clash}>
              <Icon name="triangle-alert" /> These exceptions are lost, because the event no longer
              takes place then:{' '}
              {outcome.dropped
                .map((lost) => showDay(lost.day, { day: 'numeric', month: 'short' }))
                .join(', ')}
            </p>
          )}
          {outcome && outcome.clashes.length > 0 && (
            <p className={styles.clash}>
              <Icon name="triangle-alert" /> Clashes with {describeClashes(outcome.clashes, zone)}.
              You can still save.
            </p>
          )}
        </div>
        <div className={styles.actions}>
          <Button variant="secondary" onClick={() => onAnswer(null)}>
            Cancel
          </Button>
          <Button type="submit" variant={isDelete ? 'danger' : 'primary'}>
            {isDelete ? 'Delete' : 'Apply'}
          </Button>
        </div>
      </form>
    </Dialog>
  );
}
