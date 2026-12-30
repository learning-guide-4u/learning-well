import { useState, type ReactNode, type SyntheticEvent } from 'react';
import { Link } from 'react-router';
import {
  useCreateRecordMutation,
  useGetFoldersQuery,
  useUpdateRecordMutation,
} from '@/api/lumiApi';
import { useAddPluginMutation, useAddToolServerMutation } from '@/api/workflowsApi';
import { Button } from '@/components/atoms/Button/Button';
import { Select } from '@/components/atoms/Select/Select';
import { TextArea } from '@/components/atoms/TextInput/TextInput';
import { Dialog } from '@/components/molecules/Dialog/Dialog';
import { FormField } from '@/components/molecules/FormField/FormField';
import { Notice } from '@/components/molecules/Notice/Notice';
import { useToast } from '@/components/organisms/Toaster/Toaster';
import type { Failure } from '@/types/failure';
import type { Area, OwnAssistant, ToolSet } from '@/types/workflows';
import { saveWithRetry, type SaveResult } from '@/utils/saveWithRetry';
import { AREAS } from '@/utils/workflows';
import styles from './AssistantsPage.module.scss';

const AREA_NAMES = Object.keys(AREAS) as Area[];

interface FormProps {
  canSave: boolean;
  onClose: () => void;
}

interface WindowProps extends FormProps {
  title: string;
  button: string;
  /** Returns the result of the save, or null if something is not filled in. */
  onSave: (data: FormData) => Promise<SaveResult<unknown>> | null;
  /** What to say after it. */
  done: string;
  isWide?: boolean;
  children: ReactNode;
}

/** A window with a form. It stays open, with the reason, if the save was refused. */
function FormWindow(props: WindowProps) {
  const { title, button, canSave, onSave, done, isWide, onClose, children } = props;
  const [failure, setFailure] = useState<Failure | null>(null);
  const [isSaving, setIsSaving] = useState(false);
  const toast = useToast();

  async function submit(event: SyntheticEvent<HTMLFormElement>) {
    event.preventDefault();
    if (isSaving || !canSave) return;
    const work = onSave(new FormData(event.currentTarget));
    if (!work) return;
    setIsSaving(true);
    const result = await work;
    setIsSaving(false);
    if ('failure' in result) {
      setFailure(result.failure);
      return;
    }
    toast({ text: done });
    onClose();
  }

  return (
    <Dialog title={title} size={isWide ? 'side' : 'normal'} onClose={onClose}>
      <form className={styles.form} onSubmit={(event) => void submit(event)}>
        {children}
        {failure && (
          <Notice tone="error" icon="circle-alert" title={failure.title}>
            {failure.message} {failure.fields.map(({ message }) => message).join(' ')}
          </Notice>
        )}
        <div className={styles.actions}>
          <Button type="submit" loading={isSaving} disabled={!canSave}>
            {button}
          </Button>
          <Button variant="ghost" onClick={onClose}>
            Cancel
          </Button>
        </div>
      </form>
    </Dialog>
  );
}

interface AssistantFormProps extends FormProps {
  /** Null for a new one. */
  assistant: OwnAssistant | null;
  tools: ToolSet[];
}

export function AssistantForm({ assistant, tools, canSave, onClose }: AssistantFormProps) {
  const [createRecord] = useCreateRecordMutation();
  const [updateRecord] = useUpdateRecordMutation();
  const { data: folders = [] } = useGetFoldersQuery();
  const [saveId] = useState(() => crypto.randomUUID());
  const [areas, setAreas] = useState<Area[]>(assistant?.areas ?? []);
  const readsFiles = areas.includes('documents') || areas.includes('tables');
  const places = [...new Set([...folders.map(({ path }) => path), assistant?.folder ?? ''])];

  function save(data: FormData) {
    const text = (name: string) => String(data.get(name) ?? '').trim();
    const changes = {
      title: text('title'),
      purpose: text('purpose'),
      instructions: text('instructions'),
      areas,
      can_write: data.has('can_write'),
      folder: readsFiles ? text('folder') : '',
      tools: data.getAll('tools').map(String),
    };
    return saveWithRetry(() =>
      assistant
        ? updateRecord({ id: assistant.id, saveId, baseVersion: assistant.version, changes })
        : createRecord({ saveId, record: { kind: 'assistant', ...changes } }),
    );
  }

  return (
    <FormWindow
      title={assistant ? `Edit ${assistant.title}` : 'New assistant'}
      button={assistant ? 'Save' : 'Create'}
      done={assistant ? 'Saved' : 'Your assistant is ready. Ask it in a chat, or let Lumi choose.'}
      isWide
      canSave={canSave}
      onSave={save}
      onClose={onClose}
    >
      <FormField
        label="Name"
        name="title"
        required
        data-autofocus
        maxLength={200}
        autoComplete="off"
        placeholder="Weekly planner"
        defaultValue={assistant?.title}
      />
      <FormField
        label="What is it for?"
        name="purpose"
        required
        maxLength={500}
        autoComplete="off"
        placeholder="Plans my week and finds free time"
        help="Lumi reads this when it chooses who should help."
        defaultValue={assistant?.purpose}
      />
      <FormField label="How should it work?" help="Write as you would tell a new colleague.">
        {(control) => (
          <TextArea
            {...control}
            name="instructions"
            rows={5}
            maxLength={8000}
            placeholder="Look at my events and tasks first. Never plan anything after 18:00."
            defaultValue={assistant?.instructions}
          />
        )}
      </FormField>
      <fieldset className={styles.checks}>
        <legend>What may it see?</legend>
        {AREA_NAMES.map((area) => (
          <label key={area}>
            <input
              type="checkbox"
              checked={areas.includes(area)}
              onChange={({ target }) =>
                setAreas(
                  AREA_NAMES.filter((one) => (one === area ? target.checked : areas.includes(one))),
                )
              }
            />
            {AREAS[area]}
          </label>
        ))}
        <p>Without any of these, it only knows what you write to it.</p>
      </fieldset>
      {readsFiles && (
        <FormField label="From which folder?">
          {(control) => (
            <Select
              {...control}
              name="folder"
              defaultValue={assistant?.folder ?? ''}
              options={[
                { value: '', label: 'All folders that Lumi may read' },
                ...places.filter(Boolean).map((path) => ({ value: path, label: path })),
              ]}
            />
          )}
        </FormField>
      )}
      <fieldset className={styles.checks}>
        <legend>May it change something?</legend>
        <label>
          <input type="checkbox" name="can_write" defaultChecked={assistant?.can_write} />
          It may add and change events, tasks and notes
        </label>
        <p>
          Your <Link to="/rules">rules</Link> still count. If they say “ask first”, it asks you.
        </p>
      </fieldset>
      {tools.length > 0 && (
        <fieldset className={styles.checks}>
          <legend>Which plug-ins and tools may it use?</legend>
          {tools.map(({ id, title }) => (
            <label key={id}>
              <input
                type="checkbox"
                name="tools"
                value={id}
                defaultChecked={assistant?.tools.includes(id)}
              />
              {title}
            </label>
          ))}
        </fieldset>
      )}
    </FormWindow>
  );
}

export function PluginForm({ canSave, onClose }: FormProps) {
  const [addPlugin] = useAddPluginMutation();
  const { data: folders = [] } = useGetFoldersQuery();
  return (
    <FormWindow
      title="Add a plug-in"
      button="Add plug-in"
      done="The plug-in is there. It asks you before each use."
      canSave={canSave}
      onSave={(data) => saveWithRetry(() => addPlugin(String(data.get('folder')).trim()))}
      onClose={onClose}
    >
      <FormField
        label="Folder of the plug-in"
        name="folder"
        required
        isPath
        data-autofocus
        autoComplete="off"
        list="plugin-folders"
        placeholder="D:\Work\Plugins\invoice"
        help="The folder that holds the file plugin.json."
      />
      <datalist id="plugin-folders">
        {folders.map(({ id, path }) => (
          <option key={id} value={path} />
        ))}
      </datalist>
      <p className={styles.small}>
        The folder must be inside one that Lumi may use. See <Link to="/files">Files</Link>. The
        plug-in is a program, so only add one from somebody you trust.
      </p>
    </FormWindow>
  );
}

export function ServerForm({ canSave, onClose }: FormProps) {
  const [addServer] = useAddToolServerMutation();
  return (
    <FormWindow
      title="Connect outside tools"
      button="Connect"
      done="Connected. It asks you before each use."
      canSave={canSave}
      onSave={(data) =>
        saveWithRetry(() =>
          addServer({
            title: String(data.get('title')).trim(),
            command: String(data.get('command')).trim(),
          }),
        )
      }
      onClose={onClose}
    >
      <FormField
        label="Name"
        name="title"
        required
        data-autofocus
        maxLength={60}
        autoComplete="off"
        placeholder="Weather"
      />
      <FormField
        label="Command that starts it"
        name="command"
        required
        isPath
        maxLength={1000}
        autoComplete="off"
        placeholder="python D:\Tools\weather_server.py"
        help="As its maker says. Lumi starts the program on this computer and talks to it with MCP."
      />
      <p className={styles.small}>
        This program is not kept inside a folder, and it may use the network. Only connect one from
        somebody you trust, and never write a password into the command.
      </p>
    </FormWindow>
  );
}
