import { useEffect, useRef } from 'react';
import { Link } from 'react-router';
import { useGetPassageQuery } from '@/api/documentsApi';
import { Marked } from '@/components/atoms/Marked';
import { Dialog } from '@/components/molecules/Dialog/Dialog';
import { ListSkeleton } from '@/components/molecules/ListState/ListState';
import { Notice } from '@/components/molecules/Notice/Notice';
import { linkToFile } from '@/utils/files';
import { toFailure } from '@/utils/saveWithRetry';
import { whenOf } from '@/utils/work';
import styles from './PassageDialog.module.scss';

interface PassageDialogProps {
  passageKey: string;
  /** The words to mark. */
  marked: string;
  onClose: () => void;
}

/** A source as it is in the document, with the matching words marked and the text around it. */
export function PassageDialog({ passageKey, marked, onClose }: PassageDialogProps) {
  const { currentData: data, error } = useGetPassageQuery({ key: passageKey, marked });
  const text = useRef<HTMLDivElement>(null);
  const hasMatch = data?.parts.some(({ is_match: isMatch }) => isMatch);

  useEffect(() => {
    // A match can be far down in a long passage.
    const target = text.current?.querySelector('mark') ?? text.current?.querySelector('section');
    target?.scrollIntoView?.({ block: 'center' });
  }, [data]);

  return (
    <Dialog title={data?.passage.name ?? 'Source'} size="wide" onClose={onClose}>
      {error ? (
        <Notice tone="error" icon="circle-alert" title="This source cannot be opened.">
          {toFailure(error).title} {toFailure(error).message}
        </Notice>
      ) : !data ? (
        <ListSkeleton label="Opening the source…" rows={3} />
      ) : (
        <div className={styles.passage}>
          <p>
            {[data.passage.folder, data.passage.place, data.passage.heading]
              .filter(Boolean)
              .join(' · ')}{' '}
            · changed {whenOf(data.passage.changed_at)}
          </p>
          <div ref={text} className={styles.text} role="group" aria-label="Text" tabIndex={0}>
            {data.before && <p>{data.before}</p>}
            <section aria-label="The source">
              <Marked parts={data.parts} />
            </section>
            {data.after && <p>{data.after}</p>}
          </div>
          <p>
            {hasMatch ? 'The matching words are marked. ' : ''}
            {(data.before || data.after) && 'The paler text stands around the source. '}
            <Link to={linkToFile(data.passage.path)}>Open the file</Link>
          </p>
        </div>
      )}
    </Dialog>
  );
}
