import { useMemo } from 'react';
import { Button } from '@/components/atoms/Button/Button';
import { Select } from '@/components/atoms/Select/Select';
import type { Note, Version } from '@/types/api';
import { classNames } from '@/utils/classNames';
import { compareNotes } from '@/utils/compare';
import { formatDue } from '@/utils/dates';
import styles from './NoteHistory.module.scss';

interface NoteHistoryProps {
  versions: Version[];
  /** The two versions to compare. They are missing while they load. */
  before: Note | undefined;
  after: Note | undefined;
  beforeNumber: number;
  afterNumber: number;
  /** False: saves of the same few minutes are shown as one version. */
  everySave: boolean;
  onEverySave: (everySave: boolean) => void;
  canRestore: boolean;
  isRestoring: boolean;
  onCompare: (before: number, after: number) => void;
  onRestore: () => void;
}

export function NoteHistory(props: NoteHistoryProps) {
  const { versions, before, after, beforeNumber, afterNumber, canRestore, isRestoring } = props;
  const { everySave, onEverySave, onCompare, onRestore } = props;
  const current = versions[0]?.number ?? 0;
  const comparison = useMemo(
    () => (before && after ? compareNotes(before, after) : null),
    [before, after],
  );

  // A search can lead to a quick save that the list leaves out.
  const numbers = [...new Set([...versions.map(({ number }) => number), beforeNumber])];
  const options = numbers.map((number) => {
    const version = versions.find((item) => item.number === number);
    const when = version ? ` · ${formatDue({ at: version.saved_at, zone: '' })}` : '';
    const label = `v${number}${when}${number === current ? ' (current)' : ''}`;
    return { value: String(number), label };
  });

  return (
    <div className={styles.history}>
      <label className={styles.every}>
        <input
          type="checkbox"
          checked={everySave}
          onChange={(event) => onEverySave(event.target.checked)}
        />
        Show every save
      </label>
      <ol aria-label="Versions" className={styles.versions}>
        {versions.map(({ number, saved_at: savedAt, author, remark }) => (
          <li key={number}>
            <button
              type="button"
              aria-current={number === beforeNumber || undefined}
              onClick={() => onCompare(number, current)}
            >
              <strong>v{number}</strong> {formatDue({ at: savedAt, zone: '' })}
              <span>
                {author === 'user' ? 'You' : 'Lumi'}
                {remark && ` · ${remark}`}
                {number === current && ' · current'}
              </span>
            </button>
          </li>
        ))}
      </ol>
      <div className={styles.comparison}>
        <div className={styles.bar}>
          <Select
            aria-label="Older version"
            value={beforeNumber}
            options={options}
            onChange={(event) => onCompare(Number(event.target.value), afterNumber)}
          />
          <span aria-hidden="true">→</span>
          <Select
            aria-label="Newer version"
            value={afterNumber}
            options={options}
            onChange={(event) => onCompare(beforeNumber, Number(event.target.value))}
          />
          <Button
            icon="rotate-ccw"
            disabled={!canRestore || !before || beforeNumber === current}
            loading={isRestoring}
            onClick={onRestore}
          >
            Restore v{beforeNumber}
          </Button>
        </div>
        <p className={styles.help}>
          Restoring makes a new version with the old text. Nothing is deleted from the history.
        </p>
        {comparison && (
          <>
            <p role="status">
              {versions.length === 1
                ? 'There is no earlier version in this list.'
                : comparison.added + comparison.removed === 0
                  ? 'These versions are the same.'
                  : `+${comparison.added} added · −${comparison.removed} removed`}
            </p>
            {/* It can scroll, so the keyboard must be able to reach it. */}
            <div className={styles.lines} tabIndex={0} role="region" aria-label="Comparison">
              <table>
                <thead>
                  <tr>
                    <th scope="col">Version {beforeNumber}</th>
                    <th scope="col">Version {afterNumber}</th>
                  </tr>
                </thead>
                <tbody>
                  {comparison.lines.map((line, index) => (
                    <tr key={index}>
                      <Side text={line.old} change={line.isSame ? null : 'removed'} />
                      <Side text={line.new} change={line.isSame ? null : 'added'} />
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </>
        )}
      </div>
    </div>
  );
}

interface SideProps {
  text: string | null;
  change: 'added' | 'removed' | null;
}

function Side({ text, change }: SideProps) {
  if (text === null) return <td className={styles.missing} />;
  if (!change) return <td>{text}</td>;
  return (
    <td className={classNames(styles[change])}>
      <span aria-hidden="true">{change === 'added' ? '+ ' : '− '}</span>
      <span className="visually-hidden">{change}: </span>
      {text}
    </td>
  );
}
