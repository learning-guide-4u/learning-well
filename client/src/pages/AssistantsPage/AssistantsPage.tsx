import { useState } from 'react';
import { Link, useSearchParams } from 'react-router';
import { useUpdateRecordMutation } from '@/api/lumiApi';
import {
  useChangeToolsMutation,
  useForgetCorrectionMutation,
  useGetExtensionsQuery,
  useLookAgainMutation,
  useRemoveToolsMutation,
} from '@/api/workflowsApi';
import { Button } from '@/components/atoms/Button/Button';
import { Icon } from '@/components/atoms/Icon/Icon';
import { Pill, type Tone } from '@/components/atoms/Pill/Pill';
import { Select } from '@/components/atoms/Select/Select';
import { Dialog } from '@/components/molecules/Dialog/Dialog';
import { ListNotice, ListSkeleton, NotLoaded } from '@/components/molecules/ListState/ListState';
import { useToast } from '@/components/organisms/Toaster/Toaster';
import { useTrash } from '@/hooks/useRecords';
import { useSkeleton } from '@/hooks/useSkeleton';
import { selectConnectionStatus } from '@/store/connectionSlice';
import { useAppSelector } from '@/store/store';
import type { Correction, OwnAssistant, ToolMode, ToolSet } from '@/types/workflows';
import { saveWithRetry, type SaveResult } from '@/utils/saveWithRetry';
import { AREAS } from '@/utils/workflows';
import { AssistantForm, PluginForm, ServerForm } from './ExtensionForms';
import styles from './AssistantsPage.module.scss';

const STANDING: Record<ToolSet['standing'], [Tone, string]> = {
  ask: ['warning', 'Asks first'],
  read: ['success', 'Read only'],
  free: ['success', 'Works without asking'],
  blocked: ['error', 'Blocked by a rule'],
  off: ['neutral', 'Off'],
};
const MODES: { value: ToolMode; label: string }[] = [
  { value: 'ask', label: 'Ask me each time' },
  { value: 'read', label: 'Only look things up' },
  { value: 'free', label: 'Work without asking' },
];
/** Own assistants, plug-ins and tool servers, each with what it may do. */
export default function AssistantsPage() {
  const [address, setAddress] = useSearchParams();
  const isOffline = useAppSelector(selectConnectionStatus) === 'unreachable';
  const { data, error, isLoading, refetch } = useGetExtensionsQuery(undefined, {
    refetchOnMountOrArgChange: true,
  });
  const showSkeleton = useSkeleton(isLoading);
  const toast = useToast();

  if (showSkeleton) return <ListSkeleton label="Loading your assistants and tools…" />;
  if (!data) {
    return error ? (
      <NotLoaded title="Could not load this list" error={error} onRetry={refetch} />
    ) : null;
  }

  const open = address.get('new');
  const edited = data.assistants.find(({ id }) => id === address.get('id'));
  const show = (values: Record<string, string>) => setAddress(values);
  const close = () => setAddress({});
  /** Says what went wrong. Returns whether it worked. */
  async function run(call: () => PromiseLike<{ data?: unknown; error?: unknown }>, text = '') {
    const result: SaveResult<unknown> = await saveWithRetry(call);
    if ('failure' in result) {
      const { title, message } = result.failure;
      toast({ tone: 'error', text: `Not saved. ${message || title}` });
    } else if (text) toast({ text });
  }

  const plugins = data.tools.filter(({ kind }) => kind === 'plugin');
  const servers = data.tools.filter(({ kind }) => kind === 'server');
  const canSave = !isOffline;
  return (
    <div className={styles.page}>
      <div className={styles.top}>
        <p>Make Lumi do more, within your rules.</p>
        <Button
          icon="plus"
          data-shortcut="n"
          disabled={!canSave}
          onClick={() => show({ new: 'assistant' })}
        >
          New assistant
        </Button>
      </div>
      {isOffline && (
        <ListNotice icon="wifi-off">This list may be out of date. Lumi tries again.</ListNotice>
      )}

      <section className={styles.card} aria-labelledby="own">
        <h2 id="own">Your assistants</h2>
        {data.assistants.length === 0 && (
          <p>
            None yet. An own assistant knows one job well, such as “Weekly planner” or “Travel
            helper”. You say what it should do and what it may see.
          </p>
        )}
        <ul>
          {data.assistants.map((assistant) => (
            <OwnRow
              key={assistant.id}
              assistant={assistant}
              tools={data.tools}
              canSave={canSave}
              onEdit={() => show({ id: assistant.id })}
              run={run}
            />
          ))}
        </ul>
      </section>

      <section className={styles.card} aria-labelledby="plugins">
        <header>
          <h2 id="plugins">Plug-ins</h2>
          <Button
            variant="secondary"
            icon="puzzle"
            disabled={!canSave}
            onClick={() => show({ new: 'plugin' })}
          >
            Add plug-in
          </Button>
        </header>
        {plugins.length === 0 && (
          <p>None yet. A plug-in is a small Python program in a folder on this computer.</p>
        )}
        <ul>
          {plugins.map((item) => (
            <ToolRow key={item.id} item={item} canSave={canSave} run={run} />
          ))}
        </ul>
        <p className={styles.note}>
          <Icon name="shield-check" /> Plug-ins run only inside their own folder and without the
          network. The <Link to="/rules">rules</Link> apply to them as well. Only add plug-ins from
          people you trust.
        </p>
      </section>

      <section className={styles.card} aria-labelledby="servers">
        <header>
          <h2 id="servers">Outside tools (MCP)</h2>
          <Button
            variant="secondary"
            icon="plug"
            disabled={!canSave}
            onClick={() => show({ new: 'server' })}
          >
            Connect
          </Button>
        </header>
        {servers.length === 0 && (
          <p>None yet. MCP is a common language for tools, so programs of others fit to Lumi.</p>
        )}
        <ul>
          {servers.map((item) => (
            <ToolRow key={item.id} item={item} canSave={canSave} run={run} />
          ))}
        </ul>
      </section>

      <Learned items={data.corrections} names={data.names} canSave={canSave} run={run} />

      {(open === 'assistant' || edited) && (
        <AssistantForm
          key={edited?.id ?? 'new'}
          assistant={edited ?? null}
          tools={data.tools}
          canSave={canSave}
          onClose={close}
        />
      )}
      {open === 'plugin' && <PluginForm canSave={canSave} onClose={close} />}
      {open === 'server' && <ServerForm canSave={canSave} onClose={close} />}
    </div>
  );
}

type Run = (
  call: () => PromiseLike<{ data?: unknown; error?: unknown }>,
  text?: string,
) => Promise<void>;

interface OwnRowProps {
  assistant: OwnAssistant;
  tools: ToolSet[];
  canSave: boolean;
  onEdit: () => void;
  run: Run;
}

function OwnRow({ assistant, tools, canSave, onEdit, run }: OwnRowProps) {
  const {
    id,
    version,
    title,
    purpose,
    areas,
    can_write: canWrite,
    folder,
    is_on: isOn,
  } = assistant;
  const [updateRecord, { isLoading }] = useUpdateRecordMutation();
  const { remove } = useTrash();
  const names = assistant.tools.map(
    (name) => tools.find((item) => item.id === name)?.title ?? name,
  );
  const sees = [...areas.map((area) => AREAS[area]), ...names];
  return (
    <li>
      <span className={styles.tile}>
        <Icon name="bot" />
      </span>
      <div>
        <strong>{title}</strong>
        {purpose && <p>{purpose}</p>}
        <p>
          {sees.length ? `Yours · ${sees.join(', ')}` : 'Yours · sees none of your data'}
          {folder && ` · only in ${folder}`}
        </p>
      </div>
      <Pill tone={canWrite ? 'warning' : 'success'}>
        {canWrite ? 'Read and write' : 'Read only'}
      </Pill>
      <label className={styles.switch}>
        <input
          type="checkbox"
          role="switch"
          aria-label={`${title} is on`}
          checked={isOn}
          disabled={!canSave || isLoading}
          onChange={({ target }) => {
            const change = {
              id,
              saveId: crypto.randomUUID(),
              baseVersion: version,
              changes: { is_on: target.checked },
            };
            void run(() => updateRecord(change));
          }}
        />
        {isOn ? 'On' : 'Off'}
      </label>
      <Button
        variant="ghost"
        icon="pencil"
        aria-label={`Edit ${title}`}
        disabled={!canSave}
        onClick={onEdit}
      />
      <Button
        variant="ghost"
        icon="trash-2"
        aria-label={`Delete ${title}`}
        disabled={!canSave}
        onClick={() => void remove({ id, kind: 'assistant', title })}
      />
    </li>
  );
}

function ToolRow({ item, canSave, run }: { item: ToolSet; canSave: boolean; run: Run }) {
  const { id, kind, title, about, where, mode, is_on: isOn, standing, why, tools } = item;
  const [change, { isLoading }] = useChangeToolsMutation();
  const [lookAgain, { isLoading: isLooking }] = useLookAgainMutation();
  const [removeTools] = useRemoveToolsMutation();
  const [mustConfirm, setMustConfirm] = useState(false);
  const [tone, label] = STANDING[standing];
  return (
    <li>
      <span className={styles.tile}>
        <Icon name={kind === 'plugin' ? 'puzzle' : 'server'} />
      </span>
      <div>
        <strong>{title}</strong>
        {about && <p>{about}</p>}
        <p>
          {kind === 'plugin' ? 'Plug-in · runs in ' : 'MCP server · started with '}
          <code>{where}</code>
        </p>
        {why && <p className={styles.why}>{why}</p>}
        {item.had_orders && (
          <p className={styles.why}>
            Its description tried to give orders to your assistants. Lumi has cut that out.
          </p>
        )}
        <details>
          <summary>
            {tools.length} {tools.length === 1 ? 'tool' : 'tools'}
          </summary>
          <ul>
            {tools.map((tool) => (
              <li key={tool.name}>
                <strong>{tool.name}</strong>{' '}
                {tool.is_reading ? '(only looks up)' : '(may change something)'}
                <p>{tool.about}</p>
              </li>
            ))}
          </ul>
        </details>
      </div>
      <Pill tone={tone} dot>
        {label}
      </Pill>
      {item.needs_look ? (
        <Button
          variant="secondary"
          icon="eye"
          loading={isLooking}
          disabled={!canSave}
          onClick={() => void run(() => lookAgain(id), `${title} is on again`)}
        >
          Take over the change
        </Button>
      ) : (
        <>
          <Select
            aria-label={`What ${title} may do`}
            value={mode}
            options={MODES}
            disabled={!canSave || isLoading}
            onChange={({ target }) =>
              void run(() => change({ id, mode: target.value as ToolMode }), 'Saved')
            }
          />
          <label className={styles.switch}>
            <input
              type="checkbox"
              role="switch"
              aria-label={`${title} is on`}
              checked={isOn}
              disabled={!canSave || isLoading}
              onChange={({ target }) => void run(() => change({ id, is_on: target.checked }))}
            />
            {isOn ? 'On' : 'Off'}
          </label>
        </>
      )}
      <Button
        variant="ghost"
        icon="trash-2"
        aria-label={`Remove ${title}`}
        disabled={!canSave}
        onClick={() => setMustConfirm(true)}
      />
      {mustConfirm && (
        <Dialog title={`Remove ${title}?`} onClose={() => setMustConfirm(false)}>
          <p>
            Assistants and workflows can no longer use it. Its files stay where they are, so you can
            add it again.
          </p>
          <div className={styles.actions}>
            <Button
              variant="danger"
              data-autofocus
              onClick={() => void run(() => removeTools(id), `${title} is removed`)}
            >
              Remove
            </Button>
            <Button variant="ghost" onClick={() => setMustConfirm(false)}>
              Keep it
            </Button>
          </div>
        </Dialog>
      )}
    </li>
  );
}

interface LearnedProps {
  items: Correction[];
  names: Record<string, string>;
  canSave: boolean;
  run: Run;
}

/** Which messages the user has sent to another assistant. Each can be forgotten. */
function Learned({ items, names, canSave, run }: LearnedProps) {
  const [forget] = useForgetCorrectionMutation();
  if (!items.length) return null;
  return (
    <section className={styles.card} aria-labelledby="learned">
      <h2 id="learned">What Lumi learned from your corrections</h2>
      <ul>
        {items.map(({ id, words, assistant }) => (
          <li key={id}>
            <div>
              <p>
                “{words}” goes to <strong>{names[assistant] ?? 'an assistant that is gone'}</strong>
              </p>
            </div>
            <Button
              variant="ghost"
              icon="trash-2"
              aria-label={`Forget “${words.slice(0, 60)}”`}
              disabled={!canSave}
              onClick={() => void run(() => forget(id), 'Forgotten')}
            />
          </li>
        ))}
      </ul>
    </section>
  );
}
