import { useState, type SyntheticEvent } from 'react';
import { Link, useNavigate } from 'react-router';
import { useSendMessageMutation } from '@/api/workApi';
import inbox from '@/assets/illustrations/ill-empty-inbox.svg';
import offline from '@/assets/illustrations/ill-offline.svg';
import { Button } from '@/components/atoms/Button/Button';
import { Notice } from '@/components/molecules/Notice/Notice';
import { selectConnectionStatus } from '@/store/connectionSlice';
import { useAppSelector } from '@/store/store';
import type { Failure } from '@/types/failure';
import { clearDraft, loadDraft, saveDraft } from '@/utils/draft';
import { saveWithRetry } from '@/utils/saveWithRetry';
import styles from './HomePage.module.scss';

const LONGEST = 100_000;
const DRAFT = 'home';
const EXAMPLES = [
  'What is on today?',
  'Sort out my week',
  'Remind me tomorrow at 9 to call the bank',
];

export function HomePage() {
  const isOffline = useAppSelector(selectConnectionStatus) === 'unreachable';
  return (
    <div className={styles.page}>
      <img src={isOffline ? offline : inbox} alt="" width={200} height={150} />
      <h2>{isOffline ? 'Lumi cannot reach its backend' : greeting(new Date().getHours())}</h2>
      <p>
        {isOffline
          ? 'Start the backend from its folder. This page reconnects by itself.'
          : 'Ask or say anything here. Lumi works out which assistant should help.'}
      </p>
      <EntryBox isOffline={isOffline} />
    </div>
  );
}

/** One box for everything. The message starts a new chat, and Lumi chooses who answers. */
function EntryBox({ isOffline }: { isOffline: boolean }) {
  const [text, setText] = useState(() => loadDraft<string>(DRAFT) ?? '');
  // The same id for the same text, so that a second try cannot send it twice.
  const [saveId, setSaveId] = useState(() => crypto.randomUUID());
  const [failure, setFailure] = useState<Failure | null>(null);
  const [isSending, setIsSending] = useState(false);
  const [sendMessage] = useSendMessageMutation();
  const navigate = useNavigate();
  const canSend = !isOffline && !isSending && text.trim() !== '' && text.length <= LONGEST;

  function change(next: string) {
    setText(next);
    setSaveId(crypto.randomUUID());
    saveDraft(DRAFT, next);
  }

  async function send() {
    if (!canSend) return;
    setIsSending(true);
    const result = await saveWithRetry(() =>
      sendMessage({ saveId, chatId: null, text, assistant: 'auto' }),
    );
    setIsSending(false);
    if ('failure' in result) {
      setFailure(result.failure);
      return;
    }
    clearDraft(DRAFT);
    void navigate(`/chat?id=${result.data.message.conversation_id}`);
  }

  return (
    <>
      <form
        className={styles.box}
        onSubmit={(event: SyntheticEvent) => {
          event.preventDefault();
          void send();
        }}
      >
        <textarea
          aria-label="Ask anything"
          placeholder="Ask anything…"
          rows={1}
          readOnly={isSending}
          value={text}
          onChange={({ target }) => change(target.value)}
          onKeyDown={(event) => {
            if (event.key !== 'Enter' || event.shiftKey || event.nativeEvent.isComposing) return;
            event.preventDefault();
            void send();
          }}
        />
        <Button type="submit" icon="send" loading={isSending} disabled={!canSend && !isSending}>
          Go
        </Button>
      </form>
      {failure && (
        <Notice tone="error" icon="circle-alert" title="Your message was not sent.">
          {failure.title} {failure.message}
        </Notice>
      )}
      {text.length > LONGEST && <p role="status">This is too long for one message.</p>}
      <ul className={styles.examples} aria-label="Examples">
        {EXAMPLES.map((example) => (
          <li key={example}>
            <button type="button" onClick={() => change(example)}>
              {example}
            </button>
          </li>
        ))}
      </ul>
      <p className={styles.more}>
        <Link to="/assistants">Your assistants and tools</Link>
        <Link to="/workflows">Your workflows</Link>
      </p>
    </>
  );
}

function greeting(hour: number): string {
  if (hour < 12) return 'Good morning';
  return hour < 18 ? 'Good afternoon' : 'Good evening';
}
