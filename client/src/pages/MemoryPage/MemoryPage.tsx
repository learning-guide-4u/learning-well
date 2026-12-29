import { useState, type SyntheticEvent } from 'react';
import { Link } from 'react-router';
import { useGetSettingsQuery, useUpdateSettingsMutation } from '@/api/lumiApi';
import {
  useAddMemoryMutation,
  useChangeMemoryMutation,
  useCleanMemoriesMutation,
  useDecideMemoryMutation,
  useForgetMemoryMutation,
  useGetMemoriesQuery,
  useGetWhyQuery,
} from '@/api/runsApi';
import emptyInbox from '@/assets/illustrations/ill-empty-inbox.svg';
import emptySearch from '@/assets/illustrations/ill-empty-search.svg';
import { Button } from '@/components/atoms/Button/Button';
import { Pill, type Tone } from '@/components/atoms/Pill/Pill';
import { TextArea } from '@/components/atoms/TextInput/TextInput';
import { Dialog } from '@/components/molecules/Dialog/Dialog';
import { FormField } from '@/components/molecules/FormField/FormField';
import {
  ListNotice,
  ListSkeleton,
  ListState,
  NotLoaded,
} from '@/components/molecules/ListState/ListState';
import { Notice } from '@/components/molecules/Notice/Notice';
import { SearchBox } from '@/components/molecules/SearchBox/SearchBox';
import { SegmentedControl } from '@/components/molecules/SegmentedControl/SegmentedControl';
import { useToast } from '@/components/organisms/Toaster/Toaster';
import { useSettled } from '@/hooks/useBrowser';
import { useSkeleton } from '@/hooks/useSkeleton';
import { selectConnectionStatus } from '@/store/connectionSlice';
import { useAppSelector } from '@/store/store';
import type { Failure } from '@/types/failure';
import type { Memory, MemoryItem, MemoryState } from '@/types/runs';
import { saveWithRetry } from '@/utils/saveWithRetry';
import { whenOf } from '@/utils/work';
import styles from './MemoryPage.module.scss';

const VIEWS = ['all', 'conflict', 'merged', 'dropped'] as const;
type View = (typeof VIEWS)[number];
const VIEW_NAMES: Record<Exclude<View, 'all'>, string> = {
  conflict: 'Needs your choice',
  merged: 'Merged',
  dropped: 'Dropped',
};
const LABELS: Record<Exclude<MemoryState, 'active'>, [Tone, string]> = {
  conflict: ['warning', 'needs your choice'],
  merged: ['neutral', 'merged'],
  dropped: ['neutral', 'dropped'],
};

/** Everything that Lumi remembers about the user, where it came from, and the way to change it. */
export default function MemoryPage() {
  const isOffline = useAppSelector(selectConnectionStatus) === 'unreachable';
  const [words, setWords] = useState('');
  const settled = useSettled(words);
  const { data, error, isLoading, refetch } = useGetMemoriesQuery(settled.trim(), {
    refetchOnMountOrArgChange: true,
  });
  const showSkeleton = useSkeleton(isLoading);
  const [view, setView] = useState<View>('all');
  const [chosen, setChosen] = useState('');
  const [edited, setEdited] = useState<Memory | 'new' | null>(null);
  const [forgotten, setForgotten] = useState<Memory | null>(null);
  const [clean, { isLoading: isCleaning }] = useCleanMemoriesMutation();
  const toast = useToast();

  if (showSkeleton) return <ListSkeleton label="Loading what Lumi remembers…" />;
  if (!data) {
    return error ? (
      <NotLoaded title="Could not load the memories" error={error} onRetry={refetch} />
    ) : null;
  }

  const { items, counts } = data;
  // What is merged or dropped is not used any more, so it comes last.
  const shown = items.filter(({ memory }) => view === 'all' || memory.state === view);
  const open = shown.find(({ memory }) => memory.id === chosen) ?? shown[0];
  const add = (
    <Button
      variant="secondary"
      icon="plus"
      disabled={isOffline}
      onClick={() => setEdited('new')}
      data-shortcut="n"
    >
      Tell Lumi something
    </Button>
  );

  async function tidyUp() {
    const result = await saveWithRetry(() => clean());
    if ('failure' in result) {
      toast({ tone: 'error', text: `Not tidied up. ${result.failure.message}` });
      return;
    }
    const { merged, dropped, conflicts } = result.data;
    toast({
      text:
        merged + dropped + conflicts === 0
          ? 'Everything is tidy already'
          : `${merged} merged, ${dropped} dropped, ${conflicts} to decide`,
    });
  }

  return (
    <div className={styles.page}>
      <div className={styles.top}>
        <p>What Lumi remembers about you. You are in control.</p>
        {add}
        <Button
          icon="sparkles"
          loading={isCleaning}
          disabled={isOffline}
          onClick={() => void tidyUp()}
        >
          Clean up
        </Button>
      </div>
      <Learning isOn={data.is_learning} canSave={!isOffline} />
      {(isOffline || error) && (
        <ListNotice icon="wifi-off">This list may be out of date. Lumi tries again.</ListNotice>
      )}
      <div className={styles.filters}>
        <SearchBox label="Search memory" value={words} onChange={setWords} />
        <SegmentedControl
          label="Which memories"
          options={VIEWS}
          describe={(name) => (name === 'all' ? 'All' : `${VIEW_NAMES[name]} (${counts[name]})`)}
          value={view}
          onChange={setView}
        />
      </div>
      {!open ? (
        settled || view !== 'all' ? (
          <ListState image={emptySearch} title="Nothing here">
            {settled ? 'No memory has these words.' : 'No memory is in this state.'}
          </ListState>
        ) : (
          <ListState image={emptyInbox} title="Lumi remembers nothing yet" action={add}>
            Say “Remember that I like short answers” in a chat, or tell Lumi here.
          </ListState>
        )
      ) : (
        <div className={styles.columns}>
          <ul className={styles.list} aria-label="Memories">
            {shown.map((item) => (
              <Row
                key={item.memory.id}
                item={item}
                isOpen={item === open}
                canSave={!isOffline}
                onOpen={() => setChosen(item.memory.id)}
                onEdit={() => setEdited(item.memory)}
                onForget={() => setForgotten(item.memory)}
              />
            ))}
          </ul>
          <div className={styles.side}>
            <WhyPanel key={open.memory.id} id={open.memory.id} canSave={!isOffline} />
            {items.some(({ memory }) => memory.related.length > 0) && (
              <Picture items={items} openId={open.memory.id} onOpen={setChosen} />
            )}
          </div>
        </div>
      )}
      {edited && (
        <EditDialog memory={edited === 'new' ? null : edited} onClose={() => setEdited(null)} />
      )}
      {forgotten && <ForgetDialog memory={forgotten} onClose={() => setForgotten(null)} />}
    </div>
  );
}

function Learning({ isOn, canSave }: { isOn: boolean; canSave: boolean }) {
  const { data: settings } = useGetSettingsQuery();
  const [updateSettings, { isLoading }] = useUpdateSettingsMutation();
  const toast = useToast();
  const isLocked = settings?.find(({ name }) => name === 'learn_from_chats')?.locked;

  async function change(value: boolean) {
    const result = await saveWithRetry(() => updateSettings({ learn_from_chats: value }));
    if ('failure' in result) toast({ tone: 'error', text: `Not saved. ${result.failure.title}` });
  }

  return (
    <label className={styles.learning}>
      <input
        type="checkbox"
        checked={isOn}
        disabled={!canSave || isLoading || isLocked}
        onChange={(event) => void change(event.target.checked)}
      />
      <span>
        Learn about me from my chats
        <small>
          Lumi looks for lasting facts when a chat has been quiet for 5 minutes. You can also switch
          it off in a single chat.
        </small>
      </span>
    </label>
  );
}

interface RowProps {
  item: MemoryItem;
  isOpen: boolean;
  canSave: boolean;
  onOpen: () => void;
  onEdit: () => void;
  onForget: () => void;
}

function Row({ item, isOpen, canSave, onOpen, onEdit, onForget }: RowProps) {
  const { memory, uses, merged, against } = item;
  const { text, state, reason, origin, said_at: saidAt, created_at: createdAt } = memory;
  const source = `${origin === 'told' ? 'You told Lumi' : 'Noticed in a chat'} · ${whenOf(saidAt ?? createdAt)}`;
  const about =
    against.length > 0
      ? `Conflicts with: ${against.map((other) => `“${other}”`).join(', ')}`
      : reason || [source, merged > 0 && `merged with ${merged}`].filter(Boolean).join(' · ');
  return (
    <li data-gone={state === 'merged' || state === 'dropped' || undefined}>
      <button type="button" aria-pressed={isOpen} onClick={onOpen}>
        <strong>{text}</strong>
        <small>{about}</small>
      </button>
      {state === 'active' ? (
        <Pill tone={uses > 0 ? 'success' : 'neutral'} dot>
          {uses === 0 ? 'not used yet' : `used ${uses === 1 ? 'once' : `${uses} times`}`}
        </Pill>
      ) : (
        <Pill tone={LABELS[state][0]} dot>
          {LABELS[state][1]}
        </Pill>
      )}
      <span>
        <Button
          variant="ghost"
          icon="pencil"
          aria-label={`Edit “${text}”`}
          disabled={!canSave}
          onClick={onEdit}
        />
        <Button
          variant="ghost"
          icon="trash-2"
          aria-label={`Delete “${text}”`}
          disabled={!canSave}
          onClick={onForget}
        />
      </span>
    </li>
  );
}

function WhyPanel({ id, canSave }: { id: string; canSave: boolean }) {
  const { data } = useGetWhyQuery(id, { refetchOnMountOrArgChange: true });
  const [decide, { isLoading }] = useDecideMemoryMutation();
  const toast = useToast();
  if (!data) return <section className={styles.card} aria-label="Why does Lumi know this?" />;
  const { memory, answer, strength, source, uses, merged, against, versions } = data;
  const { state, proof } = memory;

  async function choose(keep: 'this' | 'both' | 'back', which = id) {
    const result = await saveWithRetry(() => decide({ id: which, keep }));
    if ('failure' in result) toast({ tone: 'error', text: result.failure.message });
  }

  return (
    <section className={styles.card} aria-labelledby="why">
      <h2 id="why">Why does Lumi know this?</h2>
      <p>
        <strong>“{memory.text}”</strong>
      </p>
      <p>{answer}</p>
      {proof && <blockquote>{proof}</blockquote>}
      {source.chat_id && (
        <Link to={`/chat?id=${source.chat_id}`}>
          Open the chat{source.title && ` “${source.title}”`}
        </Link>
      )}
      <p>
        How sure: {strength} of 100
        <meter min={0} max={100} value={strength} aria-hidden="true" />
      </p>
      {state === 'conflict' && (
        <div className={styles.decide}>
          <strong>Only one can be right. Which one?</strong>
          <Button disabled={!canSave || isLoading} onClick={() => void choose('this')}>
            Keep “{memory.text}”
          </Button>
          {against.map((other) => (
            <Button
              key={other.id}
              variant="secondary"
              disabled={!canSave || isLoading}
              onClick={() => void choose('this', other.id)}
            >
              Keep “{other.text}”
            </Button>
          ))}
          <Button
            variant="ghost"
            disabled={!canSave || isLoading}
            onClick={() => void choose('both')}
          >
            Both are right
          </Button>
        </div>
      )}
      {(state === 'merged' || state === 'dropped') && (
        <Button
          variant="secondary"
          icon="undo-2"
          disabled={!canSave || isLoading}
          onClick={() => void choose('back')}
        >
          Use it again
        </Button>
      )}
      {merged.length > 0 && (
        <p>Merged into it: {merged.map(({ text }) => `“${text}”`).join(', ')}</p>
      )}
      <p>
        {uses.length === 0
          ? 'No assistant has used it yet.'
          : `Used in: ${uses.map(({ assistant, times }) => `${assistant} (${times === 1 ? 'once' : `${times} times`})`).join(', ')}.`}
        {versions > 1 && ` Changed ${versions === 2 ? 'once' : `${versions - 1} times`}.`}
      </p>
      <p>You can edit or delete it. Deleting it also stops it being used.</p>
    </section>
  );
}

const SIDE = 300;
const MOST_SHOWN = 16;

/** A picture of the memories that belong together. The list says the same in words. */
function Picture({
  items,
  openId,
  onOpen,
}: {
  items: MemoryItem[];
  openId: string;
  onOpen: (id: string) => void;
}) {
  const known = new Set(items.map(({ memory }) => memory.id));
  const links = items.flatMap(({ memory }) =>
    memory.related
      .filter((id) => known.has(id))
      .map((id) => ({ from: memory.id, to: id, isConflict: memory.state === 'conflict' })),
  );
  const ids = new Set(links.flatMap(({ from, to }) => [from, to]));
  const nodes = items.filter(({ memory }) => ids.has(memory.id)).slice(0, MOST_SHOWN);
  const places = new Map(
    nodes.map(({ memory }, index) => {
      const angle = (2 * Math.PI * index) / nodes.length - Math.PI / 2;
      const [x, y] = [Math.cos(angle), Math.sin(angle)].map((part) => SIDE / 2 + part * 110);
      return [memory.id, { x: x ?? 0, y: y ?? 0 }];
    }),
  );
  if (nodes.length === 0) return null;
  return (
    <figure className={styles.card}>
      <figcaption>
        <h2>How memories connect</h2>
        <p>A full line: merged or replaced. A dashed line: in conflict.</p>
      </figcaption>
      <svg viewBox={`0 0 ${SIDE} ${SIDE}`} aria-hidden="true">
        {links.map(({ from, to, isConflict }) => {
          const [a, b] = [places.get(from), places.get(to)];
          return (
            a &&
            b && (
              <line
                key={`${from}-${to}`}
                x1={a.x}
                y1={a.y}
                x2={b.x}
                y2={b.y}
                strokeDasharray={isConflict ? '6 5' : undefined}
              />
            )
          );
        })}
        {nodes.map(({ memory }, index) => {
          const { x, y } = places.get(memory.id) ?? { x: 0, y: 0 };
          return (
            <g
              key={memory.id}
              data-open={memory.id === openId || undefined}
              onClick={() => onOpen(memory.id)}
            >
              <title>{memory.text}</title>
              <circle cx={x} cy={y} r={15} />
              <text x={x} y={y + 5} textAnchor="middle">
                {index + 1}
              </text>
            </g>
          );
        })}
      </svg>
      <ol>
        {nodes.map(({ memory }) => (
          <li key={memory.id}>{memory.text}</li>
        ))}
      </ol>
    </figure>
  );
}

function EditDialog({ memory, onClose }: { memory: Memory | null; onClose: () => void }) {
  const [saveId] = useState(() => crypto.randomUUID());
  const [addMemory] = useAddMemoryMutation();
  const [changeMemory] = useChangeMemoryMutation();
  const [failure, setFailure] = useState<Failure | null>(null);
  const [isMissing, setIsMissing] = useState(false);
  const [isSaving, setIsSaving] = useState(false);

  async function save(event: SyntheticEvent<HTMLFormElement>) {
    event.preventDefault();
    const text = String(new FormData(event.currentTarget).get('text')).trim();
    setIsMissing(!text);
    if (!text || isSaving) return;
    setIsSaving(true);
    const send = (): PromiseLike<{ data?: unknown; error?: unknown }> =>
      memory
        ? changeMemory({ id: memory.id, saveId, version: memory.version, text })
        : addMemory({ saveId, text });
    const result = await saveWithRetry(send);
    setIsSaving(false);
    if ('failure' in result) setFailure(result.failure);
    else onClose();
  }

  return (
    <Dialog title={memory ? 'Correct this memory' : 'Tell Lumi something'} onClose={onClose}>
      <form className={styles.form} noValidate onSubmit={(event) => void save(event)}>
        {failure && (
          <Notice tone="error" icon="circle-alert" title="Not saved.">
            {failure.title} {failure.message}
          </Notice>
        )}
        <FormField
          label="What should Lumi remember?"
          help="One fact in a short sentence. Every assistant can use it."
          error={isMissing ? 'Enter a fact.' : undefined}
        >
          {(control) => (
            <TextArea
              {...control}
              name="text"
              rows={3}
              maxLength={500}
              defaultValue={memory?.text}
              placeholder="Prefers meetings after 11:00"
              data-autofocus
            />
          )}
        </FormField>
        <div className={styles.actions}>
          <Button type="submit" loading={isSaving}>
            Save
          </Button>
          <Button variant="ghost" onClick={onClose}>
            Cancel
          </Button>
        </div>
      </form>
    </Dialog>
  );
}

function ForgetDialog({ memory, onClose }: { memory: Memory; onClose: () => void }) {
  const [forget, { isLoading }] = useForgetMemoryMutation();
  const toast = useToast();

  async function remove() {
    const result = await saveWithRetry(() => forget(memory.id));
    if ('failure' in result) toast({ tone: 'error', text: `Not deleted. ${result.failure.title}` });
    else {
      onClose();
      toast({ text: 'Forgotten' });
    }
  }

  return (
    <Dialog title="Forget this?" onClose={onClose}>
      <div className={styles.form}>
        <p>
          “{memory.text}” is deleted for good. It does not go to the trash, and Lumi does not learn
          it again from the same words.
        </p>
        <div className={styles.actions}>
          <Button variant="danger" icon="trash-2" loading={isLoading} onClick={() => void remove()}>
            Forget it
          </Button>
          <Button variant="ghost" onClick={onClose}>
            Cancel
          </Button>
        </div>
      </div>
    </Dialog>
  );
}
