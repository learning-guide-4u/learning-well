import { useEffect, useRef } from 'react';
import image from '@/assets/illustrations/ill-conflict.svg';
import { Button } from '@/components/atoms/Button/Button';
import { Dialog } from '@/components/molecules/Dialog/Dialog';
import type { CalendarEvent, Conflict, Due, LumiRecord } from '@/types/api';
import { showMoment, showRepeat } from '@/utils/calendar';
import { formatDue, localZone } from '@/utils/dates';
import styles from './ConflictDialog.module.scss';

interface ConflictDialogProps {
  conflict: Conflict;
  /** The names of the projects by id. */
  projects?: Map<string, string>;
  onChoose: (choice: 'mine' | 'theirs' | 'combined') => void;
  /** Decides later. Nothing is saved, and the text stays in the form. */
  onClose: () => void;
}

const LABELS: Record<string, string> = {
  project_id: 'Project',
  due: 'Due date',
  attendees: 'People',
};
const labelOf = (field: string) => LABELS[field] ?? field.charAt(0).toUpperCase() + field.slice(1);
const isLongText = (field: string) => field === 'text' || field === 'notes';

/** Shows two changes to the same item side by side. The user decides what to keep. */
export function ConflictDialog({ conflict, projects, onChoose, onClose }: ConflictDialogProps) {
  const { mine, theirs, fields, combined, lines_to_check: toCheck } = conflict;

  function show(record: LumiRecord, field: string): string {
    const value = (record as unknown as Record<string, unknown>)[field];
    if (field === 'due' && value) return formatDue(value as string);
    if (field === 'start' || field === 'end') return showMoment(value as Due, localZone());
    if (field === 'repeat') {
      const { start, repeat } = record as CalendarEvent;
      return repeat ? showRepeat({ start }, repeat) : 'Does not repeat';
    }
    if (field === 'exceptions') {
      const { exceptions } = record as CalendarEvent;
      return exceptions
        .map(
          ({ day, skipped }) => `${showMoment(day, 'UTC')}: ${skipped ? 'skipped' : 'different'}`,
        )
        .join('\n');
    }
    if (field === 'project_id') return projects?.get(String(value)) ?? 'No project';
    return (Array.isArray(value) ? value.join(', ') : String(value ?? '')) || '(empty)';
  }

  const long = fields.find(isLongText);
  const short = fields.filter((field) => !isLongText(field)).map(labelOf);

  return (
    <Dialog title={`This ${theirs.kind} changed somewhere else`} size="wide" onClose={onClose}>
      <div className={styles.intro}>
        <img src={image} alt="" width={96} height={72} />
        <p>
          While you were editing, version {theirs.version} was saved. Nothing of yours is lost or
          saved yet. Choose what to keep.
        </p>
      </div>
      {fields.map((field) => (
        <section key={field}>
          <h3>{labelOf(field)}</h3>
          <div className={styles.sides}>
            <div>
              <h4>Yours, not saved</h4>
              <Lines
                text={show(mine, field)}
                label="Different"
                isMarked={isNotIn(show(theirs, field))}
              />
            </div>
            <div>
              <h4>Elsewhere, version {theirs.version}</h4>
              <Lines
                text={show(theirs, field)}
                label="Different"
                isMarked={isNotIn(show(mine, field))}
              />
            </div>
          </div>
        </section>
      ))}
      {combined ? (
        <section>
          <h3>If you combine them</h3>
          {long && (
            <>
              <p className={styles.check}>
                {toCheck.length === 0
                  ? 'Both changes fit together.'
                  : `${toCheck.length} ${toCheck.length === 1 ? 'line' : 'lines'} to check. Both versions of a line are kept, so you can remove one afterwards.`}
              </p>
              <Lines
                text={show(combined, long)}
                label="Check"
                isMarked={(_, number) => toCheck.includes(number)}
              />
            </>
          )}
          {short.length > 0 && (
            <p className={styles.check}>Yours is used for: {short.join(', ')}.</p>
          )}
        </section>
      ) : (
        theirs.kind !== 'event' && (
          <p className={styles.check}>These two cannot be combined automatically.</p>
        )
      )}
      <div className={styles.actions}>
        <Button variant="secondary" onClick={() => onChoose('mine')}>
          Keep mine
        </Button>
        <Button variant="secondary" onClick={() => onChoose('theirs')}>
          Take theirs
        </Button>
        {combined && (
          <Button icon="merge" data-autofocus onClick={() => onChoose('combined')}>
            Combine
          </Button>
        )}
      </div>
    </Dialog>
  );
}

function isNotIn(other: string) {
  const lines = new Set(other.split('\n'));
  return (line: string) => line !== '' && !lines.has(line);
}

interface LinesProps {
  text: string;
  /** What a marked line means, for users who cannot see the colour. */
  label: string;
  isMarked: (line: string, number: number) => boolean;
}

/** A text with some lines marked. It opens at the first of them, even in a long text. */
function Lines({ text, label, isMarked }: LinesProps) {
  const box = useRef<HTMLPreElement>(null);
  useEffect(() => {
    const first = box.current?.querySelector('mark');
    if (box.current && first) box.current.scrollTop = first.offsetTop - 30;
  }, []);
  return (
    <pre ref={box} tabIndex={0}>
      {text
        .replace(/\n$/, '')
        .split('\n')
        .map((line, index) =>
          isMarked(line, index + 1) ? (
            <mark key={index}>
              <span className="visually-hidden">{label}: </span>
              {`● ${line}\n`}
            </mark>
          ) : (
            `${line}\n`
          ),
        )}
    </pre>
  );
}
