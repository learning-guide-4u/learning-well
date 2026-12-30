import { useRef, useState, type KeyboardEvent, type ReactNode } from 'react';
import { Link, useNavigate, useSearchParams } from 'react-router';
import { useGetReplyCallsQuery } from '@/api/modelsApi';
import { useGetExtensionsQuery } from '@/api/workflowsApi';
import {
  useContinueReplyMutation,
  useGetChatsQuery,
  useGetMessagesQuery,
  usePauseLearningMutation,
  useSendMessageMutation,
  useStopReplyMutation,
} from '@/api/workApi';
import inbox from '@/assets/illustrations/ill-empty-inbox.svg';
import errorImage from '@/assets/illustrations/ill-error.svg';
import { Button } from '@/components/atoms/Button/Button';
import { Icon } from '@/components/atoms/Icon/Icon';
import { Pill } from '@/components/atoms/Pill/Pill';
import { Select } from '@/components/atoms/Select/Select';
import { ListNotice, ListSkeleton, ListState } from '@/components/molecules/ListState/ListState';
import { Notice } from '@/components/molecules/Notice/Notice';
import { CallList } from '@/components/organisms/CallList/CallList';
import { ChatThread, Reply, UserMessage } from '@/components/organisms/ChatThread/ChatThread';
import { Correct, RoutePanel, useNameOf } from '@/components/organisms/ChatThread/RoutePanel';
import { useToast } from '@/components/organisms/Toaster/Toaster';
import { useNow } from '@/hooks/useBrowser';
import { useTrash } from '@/hooks/useRecords';
import { useReply, type ReplyView } from '@/hooks/useReply';
import { CallTextDialog } from '@/pages/UsagePage/CallTextDialog';
import { useSkeleton } from '@/hooks/useSkeleton';
import { addFiles } from '@/hooks/useUploads';
import { selectConnectionStatus } from '@/store/connectionSlice';
import { useAppSelector } from '@/store/store';
import type { Failure } from '@/types/failure';
import type { ModelCall } from '@/types/models';
import type { Assistant, Message, ReplyCost } from '@/types/work';
import { clearDraft, loadDraft, saveDraft } from '@/utils/draft';
import { modelName, showCount, showUsd } from '@/utils/money';
import { saveWithRetry, toFailure } from '@/utils/saveWithRetry';
import { whenOf } from '@/utils/work';
import styles from './ChatPage.module.scss';

const PAGE = 30;
const MOST_CHATS = 100;
const LONGEST = 100_000;

const ABOUT: Record<string, string> = {
  auto: 'Lumi works out who should help, and says why.',
  general: 'Questions, ideas and texts. It can look at your data, but changes nothing.',
  personal: 'Your whole day: calendar, tasks and notes. It knows your habits.',
  calendar: 'Finds, adds, moves and cancels events.',
  tasks: 'Finds, adds, changes and finishes tasks.',
  documents: 'Answers from your own files, and shows where it found it.',
  research: 'Larger questions, answered from several files.',
  tables: 'Adds up, counts and compares your Excel and CSV files.',
};

/** A message that is on its way. The save id makes sure that it is never sent twice. */
interface Outgoing {
  saveId: string;
  chatId: string | null;
  text: string;
  assistant: Assistant;
  failure: Failure | null;
}

/** Chats with Lumi. A reply appears as it is written, and can be stopped and continued. */
export default function ChatPage() {
  const [address] = useSearchParams();
  const chatId = address.get('id');
  const navigate = useNavigate();
  const isOffline = useAppSelector(selectConnectionStatus) === 'unreachable';
  const { data } = useGetMessagesQuery({ chatId: chatId ?? '' }, { skip: !chatId });
  const [sendMessage] = useSendMessageMutation();
  const [pauseLearning] = usePauseLearningMutation();
  const [stopReply, { isLoading: isStopping }] = useStopReplyMutation();
  const toast = useToast();
  const nameOf = useNameOf();
  const [outgoing, setOutgoing] = useState<Outgoing | null>(null);
  const [choice, setChoice] = useState<{ chatId: string | null; assistant: Assistant }>();
  const latest = data?.messages.findLast((message) => message.assistant)?.assistant;
  const assistant = (choice?.chatId === chatId && choice.assistant) || latest || 'auto';
  const { data: extensions } = useGetExtensionsQuery();
  const own = extensions?.assistants.find(({ id }) => assistant === `own:${id}`);

  async function send(message: Outgoing) {
    setOutgoing({ ...message, failure: null });
    const result = await saveWithRetry(() => sendMessage(message));
    if ('failure' in result) {
      setOutgoing({ ...message, failure: result.failure });
      return;
    }
    if (!message.chatId) {
      void navigate(`/chat?id=${result.data.message.conversation_id}`, { replace: true });
    }
  }

  async function stop(id: string) {
    const result = await saveWithRetry(() => stopReply(id));
    if ('failure' in result) toast({ tone: 'error', text: `Not stopped. ${result.failure.title}` });
  }

  async function learn(isPaused: boolean) {
    const result = await saveWithRetry(() => pauseLearning({ chatId: chatId ?? '', isPaused }));
    if ('failure' in result) toast({ tone: 'error', text: `Not saved. ${result.failure.title}` });
  }

  const isSaved = data?.messages.some(({ id }) => id === outgoing?.saveId);
  const pending = outgoing && !isSaved && outgoing.chatId === chatId ? outgoing : null;
  return (
    <div className={styles.page}>
      <ChatList openId={chatId} />
      <div className={styles.chat}>
        {isOffline && (
          <ListNotice icon="wifi-off">
            The backend cannot be reached. You can go on typing, and send it later.
          </ListNotice>
        )}
        {chatId ? (
          <Messages key={`read-${chatId}`} chatId={chatId} pending={pending} />
        ) : pending ? (
          <ChatThread label="Messages">
            <Pending message={pending} />
          </ChatThread>
        ) : (
          <div className={styles.welcome}>
            <img src={inbox} alt="" width={200} height={150} />
            <h2>What can I do for you?</h2>
            <p>
              Ask about your day, or say what to add, move or finish. Your data stays on this
              computer. Only what a question needs goes to the language model you chose.
            </p>
          </div>
        )}
        {pending?.failure && (
          <Notice tone="error" icon="circle-alert" title="Your message was not sent.">
            {pending.failure.title} {pending.failure.message}{' '}
            <Button variant="ghost" icon="refresh-cw" onClick={() => void send(pending)}>
              Send again
            </Button>
          </Notice>
        )}
        <Composer
          key={`write-${chatId}`}
          assistant={
            <div className={styles.assistant}>
              <Select
                aria-label="Assistant"
                value={assistant}
                options={[
                  { value: 'auto', label: 'Lumi chooses' },
                  ...Object.entries(extensions?.names ?? { [assistant]: nameOf(assistant) })
                    .filter(([value]) => value !== 'auto')
                    .map(([value, label]) => ({ value, label })),
                ]}
                onChange={({ target }) => setChoice({ chatId, assistant: target.value })}
              />
              <p role="status">{ABOUT[assistant] ?? own?.purpose}</p>
              {data && (
                <label title="What you say here meanwhile is never learned later, either.">
                  <input
                    type="checkbox"
                    checked={!data.learning_paused}
                    disabled={isOffline}
                    onChange={(event) => void learn(!event.target.checked)}
                  />{' '}
                  Learn about me from this chat
                </label>
              )}
            </div>
          }
          draftName={`chat.${chatId ?? 'new'}`}
          mustFocus={Boolean(outgoing)}
          isBusy={Boolean(data?.writing) || Boolean(pending && !pending.failure)}
          isStopping={isStopping}
          onStop={data?.writing ? () => void stop(data.writing ?? '') : undefined}
          onSend={(text) =>
            void send({ saveId: crypto.randomUUID(), chatId, text, assistant, failure: null })
          }
        />
      </div>
    </div>
  );
}

function ChatList({ openId }: { openId: string | null }) {
  const [limit, setLimit] = useState(PAGE);
  const { data } = useGetChatsQuery(limit, { refetchOnMountOrArgChange: true });
  const { remove } = useTrash();
  const navigate = useNavigate();
  const now = useNow();
  return (
    <nav className={styles.list} aria-label="Chats">
      <Button
        variant="secondary"
        icon="plus"
        data-shortcut="n"
        onClick={() => void navigate('/chat')}
      >
        New chat
      </Button>
      <ul>
        {data?.chats.map(({ id, title, used_at: usedAt }) => (
          <li key={id}>
            <Link to={`/chat?id=${id}`} aria-current={id === openId ? 'page' : undefined}>
              <strong>{title || 'Untitled chat'}</strong>
              <span>{whenOf(usedAt, now)}</span>
            </Link>
            <button
              type="button"
              aria-label={`Delete ${title || 'Untitled chat'}`}
              onClick={() => {
                void remove({ id, kind: 'chat', title }).then((failure) => {
                  if (!failure && id === openId) void navigate('/chat');
                });
              }}
            >
              <Icon name="trash-2" />
            </button>
          </li>
        ))}
      </ul>
      {data && data.total > data.chats.length && limit < MOST_CHATS && (
        <Button variant="ghost" onClick={() => setLimit(MOST_CHATS)}>
          Show more
        </Button>
      )}
    </nav>
  );
}

function Messages({ chatId, pending }: { chatId: string; pending: Outgoing | null }) {
  const { data, error, isLoading, refetch } = useGetMessagesQuery(
    { chatId },
    { refetchOnMountOrArgChange: true, refetchOnReconnect: true },
  );
  const showSkeleton = useSkeleton(isLoading);
  if (showSkeleton) return <ListSkeleton label="Loading the chat…" rows={4} />;
  if (!data) {
    if (!error) return <div />;
    return (
      <ListState
        isProblem
        image={errorImage}
        title="Could not load this chat"
        action={
          <Button variant="secondary" icon="refresh-cw" onClick={() => void refetch()}>
            Try again
          </Button>
        }
      >
        {toFailure(error).message}
      </ListState>
    );
  }
  const { messages, writing, costs, has_more: hasMore } = data;
  return (
    <ChatThread label="Messages">
      {hasMore && messages[0] && <Earlier chatId={chatId} before={messages[0].id} />}
      {messages.map((message, index) => (
        <OneMessage
          key={message.id}
          message={message}
          cost={costs[message.id]}
          isWriting={message.id === writing}
          isLast={index === messages.length - 1 && !pending}
        />
      ))}
      {pending && <Pending message={pending} />}
    </ChatThread>
  );
}

/** Loads the messages before another one, and offers the ones before those. */
function Earlier({ chatId, before }: { chatId: string; before: string }) {
  const [isOpen, setIsOpen] = useState(false);
  const { data, isFetching } = useGetMessagesQuery({ chatId, before }, { skip: !isOpen });
  if (!data) {
    return (
      <Button
        variant="ghost"
        icon="history"
        className={styles.earlier}
        loading={isFetching}
        onClick={() => setIsOpen(true)}
      >
        Show earlier messages
      </Button>
    );
  }
  const [first] = data.messages;
  return (
    <>
      {data.has_more && first && <Earlier chatId={chatId} before={first.id} />}
      {data.messages.map((message) => (
        <OneMessage
          key={message.id}
          message={message}
          cost={data.costs[message.id]}
          isWriting={false}
          isLast={false}
        />
      ))}
    </>
  );
}

interface OneMessageProps {
  message: Message;
  cost: ReplyCost | undefined;
  isWriting: boolean;
  isLast: boolean;
}

function OneMessage(props: OneMessageProps) {
  const { role, text } = props.message;
  return role === 'user' ? <UserMessage text={text} /> : <LiveReply {...props} />;
}

function LiveReply({ message, cost, isWriting, isLast }: OneMessageProps) {
  const reply = useReply(message, isWriting);
  const [continueReply] = useContinueReplyMutation();
  const toast = useToast();
  return (
    <Reply
      reply={reply}
      isLast={isLast}
      header={
        <RoutePanel
          replyId={message.id}
          routes={reply.routes}
          canCorrect={reply.end !== null && !isWriting}
        />
      }
      footer={
        reply.end && (
          <>
            {isLast && !isWriting && isUnfit(reply) && <Correct replyId={message.id} taken={[]} />}
            <About message={message} text={reply.text} cost={isWriting ? undefined : cost} />
          </>
        )
      }
      onContinue={async (fromStart) => {
        const result = await saveWithRetry(() => continueReply({ id: message.id, fromStart }));
        // A refusal means that the reply was finished in the meantime. Then it is only read.
        if ('failure' in result && result.failure.kind !== 'refused') {
          toast({ tone: 'error', text: `Not possible yet. ${result.failure.title}` });
        } else reply.readAgain();
      }}
    />
  );
}

/** Whether Lumi has said that no assistant fits. */
const isUnfit = ({ actions }: ReplyView) =>
  actions.some(({ record_kind: kind }) => kind === 'nobody');

interface AboutProps {
  message: Message;
  text: string;
  cost: ReplyCost | undefined;
}

/** The line below a reply: who wrote it, with which model, and what it cost. */
function About({ message: { id, assistant }, text, cost }: AboutProps) {
  const [isOpen, setIsOpen] = useState(false);
  const [openCall, setOpenCall] = useState<ModelCall | null>(null);
  const { data: calls } = useGetReplyCallsQuery(id, { skip: !isOpen });
  const toast = useToast();
  const nameOf = useNameOf();

  async function copy() {
    try {
      await navigator.clipboard.writeText(text);
      toast({ text: 'Copied' });
    } catch {
      toast({ tone: 'error', text: 'The browser did not allow copying.' });
    }
  }

  return (
    <>
      <div className={styles.about}>
        {assistant && assistant !== 'auto' && <span>{nameOf(assistant)}</span>}
        {cost && (
          <span>
            {modelName(cost.model)} · {showCount(cost.tokens)} tokens · {showUsd(cost.usd)}
          </span>
        )}
        {cost && cost.failed_tries > 0 && (
          <Pill tone="warning">
            {cost.failed_tries} failed {cost.failed_tries === 1 ? 'try' : 'tries'}
          </Pill>
        )}
        {text && (
          <button type="button" onClick={() => void copy()}>
            Copy
          </button>
        )}
        {cost && (
          <button type="button" aria-expanded={isOpen} onClick={() => setIsOpen(!isOpen)}>
            {isOpen ? 'Hide cost detail' : 'Show cost detail'}
          </button>
        )}
      </div>
      {isOpen && calls && <CallList calls={calls} usd={cost?.usd} onOpen={setOpenCall} />}
      {openCall && <CallTextDialog call={openCall} onClose={() => setOpenCall(null)} />}
    </>
  );
}

const Pending = ({ message }: { message: Outgoing }) => (
  <UserMessage text={message.text} note={message.failure ? 'Not sent' : 'Sending…'} />
);

interface ComposerProps {
  draftName: string;
  /** The choice of the assistant, above the text box. */
  assistant: ReactNode;
  mustFocus: boolean;
  /** A reply is on its way. The user can type meanwhile, but not send. */
  isBusy: boolean;
  isStopping: boolean;
  onStop: (() => void) | undefined;
  onSend: (text: string) => void;
}

function Composer(props: ComposerProps) {
  const { draftName, assistant, mustFocus, isBusy, isStopping, onStop, onSend } = props;
  const [text, setText] = useState(() => loadDraft<string>(draftName) ?? '');
  const files = useRef<HTMLInputElement>(null);
  const toast = useToast();
  const canSend = !isBusy && text.trim() !== '' && text.length <= LONGEST;

  function send() {
    if (!canSend) return;
    onSend(text);
    setText('');
    clearDraft(draftName);
  }

  function onKeyDown(event: KeyboardEvent) {
    // While a letter is put together, as in Hindi or Japanese, Enter belongs to the keyboard.
    if (event.key !== 'Enter' || event.shiftKey || event.nativeEvent.isComposing) return;
    event.preventDefault();
    send();
  }

  return (
    <div>
      {assistant}
      <form
        className={styles.composer}
        onSubmit={(event) => {
          event.preventDefault();
          send();
        }}
      >
        <button type="button" aria-label="Add files" onClick={() => files.current?.click()}>
          <Icon name="paperclip" />
        </button>
        <input
          ref={files}
          type="file"
          multiple
          hidden
          onChange={({ target }) => {
            const chosen = [...(target.files ?? [])];
            target.value = '';
            if (!chosen.length) return;
            addFiles(chosen);
            toast({ text: 'Your files are being imported. See “Reminders” for how far they are' });
          }}
        />
        <textarea
          aria-label="Message"
          aria-describedby="composer-help"
          placeholder={isBusy ? 'Waiting for the reply…' : 'Message Lumi…'}
          rows={1}
          autoFocus={mustFocus}
          value={text}
          onChange={({ target }) => {
            setText(target.value);
            saveDraft(draftName, target.value);
          }}
          onKeyDown={onKeyDown}
        />
        {onStop ? (
          <Button variant="danger" icon="square" loading={isStopping} onClick={onStop}>
            Stop
          </Button>
        ) : (
          <Button type="submit" icon="send" disabled={!canSend}>
            Send
          </Button>
        )}
      </form>
      <p id="composer-help" className={styles.help}>
        {text.length > LONGEST
          ? `This is too long. Up to ${LONGEST.toLocaleString()} characters fit in one message.`
          : 'Enter to send · Shift+Enter for a new line'}
      </p>
    </div>
  );
}
