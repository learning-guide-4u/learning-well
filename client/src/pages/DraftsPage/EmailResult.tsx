import { useState, type SyntheticEvent } from 'react';
import { Link } from 'react-router';
import { useSaveEmailDraftMutation } from '@/api/runsApi';
import { Button } from '@/components/atoms/Button/Button';
import { Icon } from '@/components/atoms/Icon/Icon';
import { Pill } from '@/components/atoms/Pill/Pill';
import { TextArea } from '@/components/atoms/TextInput/TextInput';
import { FormField } from '@/components/molecules/FormField/FormField';
import { ListNotice } from '@/components/molecules/ListState/ListState';
import { useToast } from '@/components/organisms/Toaster/Toaster';
import { selectConnectionStatus } from '@/store/connectionSlice';
import { useAppSelector } from '@/store/store';
import type { Email, EmailDraft, OpenRun } from '@/types/runs';
import { saveWithRetry } from '@/utils/saveWithRetry';
import styles from './DraftsPage.module.scss';

/** A message with what is suspicious about it, and the draft. There is no button to send it. */
export function EmailResult({ open: { run, result } }: { open: OpenRun<Email> }) {
  const isOffline = useAppSelector(selectConnectionStatus) === 'unreachable';
  const [saveDraft, { isLoading }] = useSaveEmailDraftMutation();
  const [isEditing, setIsEditing] = useState(false);
  const toast = useToast();
  if (!result) return null;
  const { from, about, message, warnings, draft, remarks, sources } = result;

  async function copy({ subject, text }: EmailDraft) {
    try {
      await navigator.clipboard.writeText(`Subject: ${subject}\n\n${text}`);
      toast({ text: 'Copied. Paste it into your mail app.' });
    } catch {
      toast({ tone: 'error', text: 'The browser did not allow copying.' });
    }
  }

  async function save(event: SyntheticEvent<HTMLFormElement>) {
    event.preventDefault();
    if (isLoading) return;
    const values = new FormData(event.currentTarget);
    const body = { subject: String(values.get('subject')), text: String(values.get('text')) };
    const saved = await saveWithRetry(() => saveDraft({ id: run.id, ...body }));
    if ('failure' in saved) toast({ tone: 'error', text: `Not saved. ${saved.failure.title}` });
    else setIsEditing(false);
  }

  return (
    <div className={styles.result}>
      <div className={styles.about}>
        <div>
          <strong>{from || 'Unknown sender'}</strong>
          <span>{about || 'No subject'}</span>
        </div>
        <Pill tone={draft ? 'success' : 'warning'} dot>
          {!draft ? 'Needs reply' : draft.needs_reply ? 'Draft ready' : 'No reply needed'}
        </Pill>
      </div>
      {warnings.length > 0 && (
        <div role="note" className={styles.warnings}>
          <strong>
            <Icon name="shield-alert" /> Be careful with this message
          </strong>
          <ul>
            {warnings.map(({ quote, why }, index) => (
              <li key={index}>
                {why} {quote && <q>{quote}</q>}
              </li>
            ))}
          </ul>
        </div>
      )}
      <details>
        <summary>The message</summary>
        <p className={styles.letter}>{message}</p>
      </details>
      <p className={styles.shield}>
        <Icon name="info" />
        Nothing is ever sent from here. Copy the draft into your mail app.
      </p>
      {draft &&
        (isEditing ? (
          <form className={styles.form} onSubmit={(event) => void save(event)}>
            <FormField
              label="Subject"
              name="subject"
              maxLength={300}
              defaultValue={draft.subject}
              autoComplete="off"
            />
            <FormField label="Text">
              {(control) => (
                <TextArea
                  {...control}
                  name="text"
                  rows={10}
                  maxLength={20_000}
                  defaultValue={draft.text}
                />
              )}
            </FormField>
            <div className={styles.actions}>
              <Button type="submit" icon="check" loading={isLoading} disabled={isOffline}>
                Save
              </Button>
              <Button variant="ghost" onClick={() => setIsEditing(false)}>
                Cancel
              </Button>
            </div>
          </form>
        ) : (
          <>
            <article className={styles.draft} aria-label="Draft">
              <strong>{draft.subject}</strong>
              <p className={styles.letter}>{draft.text || 'This message needs no answer.'}</p>
            </article>
            <div className={styles.actions}>
              <Button icon="copy" onClick={() => void copy(draft)}>
                Copy draft
              </Button>
              <Button variant="secondary" icon="pencil" onClick={() => setIsEditing(true)}>
                Edit
              </Button>
            </div>
          </>
        ))}
      {draft && draft.open.length > 0 && (
        <ListNotice icon="circle-help">Only you can answer this: {draft.open.join(' ')}</ListNotice>
      )}
      {remarks.length > 0 && (
        <ListNotice icon="triangle-alert">Check before you send it: {remarks.join(' ')}</ListNotice>
      )}
      {sources.length > 0 && (
        <p>
          Facts from:{' '}
          {sources.map((source, index) => (
            <span key={source.key}>
              {index > 0 && ', '}
              <Link to={`/ask?passage=${encodeURIComponent(source.key)}`}>{source.from}</Link>
            </span>
          ))}
        </p>
      )}
    </div>
  );
}
