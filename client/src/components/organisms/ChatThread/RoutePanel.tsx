import { useId, useState } from 'react';
import { useCorrectReplyMutation, useGetExtensionsQuery } from '@/api/workflowsApi';
import { Button } from '@/components/atoms/Button/Button';
import { Icon } from '@/components/atoms/Icon/Icon';
import { Select } from '@/components/atoms/Select/Select';
import { useToast } from '@/components/organisms/Toaster/Toaster';
import type { Route } from '@/types/work';
import { saveWithRetry } from '@/utils/saveWithRetry';
import styles from './ChatThread.module.scss';

/** The name of an assistant. One that was deleted meanwhile keeps a plain name. */
export function useNameOf(): (assistant: string) => string {
  const { data } = useGetExtensionsQuery();
  return (assistant) =>
    data?.names[assistant] ??
    (assistant.startsWith('own:')
      ? 'An own assistant'
      : `${assistant.charAt(0).toUpperCase()}${assistant.slice(1)} assistant`);
}

interface RoutePanelProps {
  replyId: string;
  routes: Route[];
  /** Only a finished reply can be corrected. */
  canCorrect: boolean;
}

/** Who took the message, or which part of it, and why. A wrong choice can be put right. */
export function RoutePanel({ replyId, routes, canCorrect }: RoutePanelProps) {
  const [isOpen, setIsOpen] = useState(false);
  const nameOf = useNameOf();
  const listId = useId();
  if (!routes.length) return null;
  const names = routes.map(({ assistant }) => nameOf(assistant));
  return (
    <div className={styles.routes}>
      <p>
        <Icon name="route" size={14} />
        <span>
          Sent to {routes.length > 1 && `${routes.length} assistants: `}
          {names.join(', ')}
        </span>
        <button
          type="button"
          aria-expanded={isOpen}
          aria-controls={listId}
          onClick={() => setIsOpen(!isOpen)}
        >
          {isOpen ? 'Hide' : 'Why?'}
        </button>
      </p>
      <div id={listId} hidden={!isOpen}>
        <ul>
          {routes.map(({ assistant, part, why }) => (
            <li key={assistant}>
              <strong>{nameOf(assistant)}</strong>
              <span>
                “{part.length > 160 ? `${part.slice(0, 159)}…` : part}”{why && ` · ${why}`}
              </span>
            </li>
          ))}
        </ul>
        {canCorrect && (
          <Correct replyId={replyId} taken={routes.map(({ assistant }) => assistant)} />
        )}
      </div>
    </div>
  );
}

interface CorrectProps {
  replyId: string;
  taken: string[];
}

/** Sends the same message to another assistant. */
export function Correct({ replyId, taken }: CorrectProps) {
  const { data } = useGetExtensionsQuery();
  const [correct, { isLoading }] = useCorrectReplyMutation();
  // The same id for the same choice, so that a second try cannot send it twice.
  const [saveId, setSaveId] = useState(() => crypto.randomUUID());
  const toast = useToast();
  // With several, one of them can still be the right one for everything.
  const others = Object.entries(data?.names ?? {}).filter(
    ([name]) => taken.length > 1 || !taken.includes(name),
  );
  const [chosen, setChosen] = useState('');
  const assistant = chosen || (others[0]?.[0] ?? '');
  if (!others.length) return null;

  async function send() {
    const result = await saveWithRetry(() => correct({ id: replyId, saveId, assistant }));
    if ('failure' in result) {
      const { title, message } = result.failure;
      toast({ tone: 'error', text: `Not sent. ${message || title}` });
    } else toast({ text: 'Sent again. Lumi remembers this for the next time.' });
  }

  return (
    <div className={styles.correct}>
      <span>Wrong choice?</span>
      <Select
        aria-label="The right assistant"
        value={assistant}
        options={others.map(([value, label]) => ({ value, label }))}
        onChange={({ target }) => {
          setChosen(target.value);
          setSaveId(crypto.randomUUID());
        }}
      />
      <Button variant="secondary" icon="refresh-cw" loading={isLoading} onClick={() => void send()}>
        Send to this one
      </Button>
      <span>Lumi learns from this.</span>
    </div>
  );
}
