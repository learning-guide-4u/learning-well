import { useRef, useState, type KeyboardEvent } from 'react';
import { Link, useNavigate, useSearchParams } from 'react-router';
import {
  useContinueReplyMutation,
  useGetChatsQuery,
  useGetMessagesQuery,
  useSendMessageMutation,
  useStopReplyMutation,
} from '@/api/workApi';
import inbox from '@/assets/illustrations/ill-empty-inbox.svg';
import errorImage from '@/assets/illustrations/ill-error.svg';
import { Button } from '@/components/atoms/Button/Button';
import { Icon } from '@/components/atoms/Icon/Icon';
import { ListNotice, ListSkeleton, ListState } from '@/components/molecules/ListState/ListState';
import { Notice } from '@/components/molecules/Notice/Notice';
import { ChatThread, Reply, UserMessage } from '@/components/organisms/ChatThread/ChatThread';
import { useToast } from '@/components/organisms/Toaster/Toaster';
import { useNow } from '@/hooks/useBrowser';
import { useTrash } from '@/hooks/useRecords';
import { useReply } from '@/hooks/useReply';
import { useSkeleton } from '@/hooks/useSkeleton';
import { addFiles } from '@/hooks/useUploads';
import { selectConnectionStatus } from '@/store/connectionSlice';
import { useAppSelector } from '@/store/store';
import type { Failure } from '@/types/failure';
import type { Message } from '@/types/work';
import { clearDraft, loadDraft, saveDraft } from '@/utils/draft';
import { saveWithRetry, toFailure } from '@/utils/saveWithRetry';
import { whenOf } from '@/utils/work';
import styles from './ChatPage.module.scss';

const PAGE = 30;
const MOST_CHATS = 100;
const LONGEST = 100_000;

/** A message that is on its way. The save id makes sure that it is never sent twice. */
interface Outgoing {
  saveId: string;
  chatId: string | null;
  text: string;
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
  const [stopReply, { isLoading: isStopping }] = useStopReplyMutation();
  const toast = useToast();
  const [outgoing, setOutgoing] = useState<Outgoing | null>(null);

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
            <h2>What can I look up for you?</h2>
            <p>Lumi answers from your own notes and tasks. Everything stays on this computer.</p>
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
          draftName={`chat.${chatId ?? 'new'}`}
          mustFocus={Boolean(outgoing)}
          isBusy={Boolean(data?.writing) || Boolean(pending && !pending.failure)}
          isStopping={isStopping}
          onStop={data?.writing ? () => void stop(data.writing ?? '') : undefined}
          onSend={(text) => void send({ saveId: crypto.randomUUID(), chatId, text, failure: null })}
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
  const { messages, writing, has_more: hasMore } = data;
  return (
    <ChatThread label="Messages">
      {hasMore && messages[0] && <Earlier chatId={chatId} before={messages[0].id} />}
      {messages.map((message, index) => (
        <OneMessage
          key={message.id}
          message={message}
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
        <OneMessage key={message.id} message={message} isWriting={false} isLast={false} />
      ))}
    </>
  );
}

interface OneMessageProps {
  message: Message;
  isWriting: boolean;
  isLast: boolean;
}

function OneMessage(props: OneMessageProps) {
  const { role, text } = props.message;
  return role === 'user' ? <UserMessage text={text} /> : <LiveReply {...props} />;
}

function LiveReply({ message, isWriting, isLast }: OneMessageProps) {
  const reply = useReply(message, isWriting);
  const [continueReply] = useContinueReplyMutation();
  const toast = useToast();
  return (
    <Reply
      reply={reply}
      isLast={isLast}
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

const Pending = ({ message }: { message: Outgoing }) => (
  <UserMessage text={message.text} note={message.failure ? 'Not sent' : 'Sending…'} />
);

interface ComposerProps {
  draftName: string;
  mustFocus: boolean;
  /** A reply is on its way. The user can type meanwhile, but not send. */
  isBusy: boolean;
  isStopping: boolean;
  onStop: (() => void) | undefined;
  onSend: (text: string) => void;
}

function Composer({ draftName, mustFocus, isBusy, isStopping, onStop, onSend }: ComposerProps) {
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
