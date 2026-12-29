import { useState } from 'react';
import { useGetSettingsQuery } from '@/api/lumiApi';
import {
  useChooseModelsMutation,
  useForgetModelMutation,
  useGetModelsQuery,
  useRefreshModelsMutation,
  useSaveModelMutation,
} from '@/api/modelsApi';
import errorImage from '@/assets/illustrations/ill-error.svg';
import { Button } from '@/components/atoms/Button/Button';
import { Card } from '@/components/atoms/Card/Card';
import { Icon } from '@/components/atoms/Icon/Icon';
import { Pill } from '@/components/atoms/Pill/Pill';
import { Select } from '@/components/atoms/Select/Select';
import { Dialog } from '@/components/molecules/Dialog/Dialog';
import { ListNotice, ListSkeleton, ListState } from '@/components/molecules/ListState/ListState';
import { Notice } from '@/components/molecules/Notice/Notice';
import { useToast } from '@/components/organisms/Toaster/Toaster';
import { useSkeleton } from '@/hooks/useSkeleton';
import { selectConnectionStatus } from '@/store/connectionSlice';
import { useAppSelector } from '@/store/store';
import type { Choice, ChoiceOutcome, Model, ModelList } from '@/types/models';
import { showDay } from '@/utils/dates';
import { modelName, showSize } from '@/utils/money';
import { saveWithRetry, toFailure } from '@/utils/saveWithRetry';
import { CompareDialog } from './CompareDialog';
import { ModelDialog } from './ModelDialog';
import styles from './ModelsPage.module.scss';

/** What the backend found when it checked a new choice. */
interface Checked {
  choice: Choice;
  outcome: ChoiceOutcome;
}

type OpenWindow = 'compare' | 'new' | Model | null;

/** The providers and models with their prices, the default model, and who stands in for it. */
export default function ModelsPage() {
  const isOffline = useAppSelector(selectConnectionStatus) === 'unreachable';
  const { data, error, isLoading, refetch } = useGetModelsQuery(undefined, {
    refetchOnMountOrArgChange: true,
  });
  const showSkeleton = useSkeleton(isLoading);
  const [refresh, { isLoading: isRefreshing }] = useRefreshModelsMutation();
  const [choose, { isLoading: isChecking, originalArgs }] = useChooseModelsMutation();
  const [saveModel] = useSaveModelMutation();
  const [forgetModel] = useForgetModelMutation();
  const [open, setOpen] = useState<OpenWindow>(null);
  const [checked, setChecked] = useState<Checked | null>(null);
  const toast = useToast();

  if (showSkeleton) return <ListSkeleton label="Loading the models…" />;
  if (!data) {
    if (!error) return null;
    return (
      <ListState
        isProblem
        image={errorImage}
        title="Could not load the models"
        action={
          <Button variant="secondary" icon="refresh-cw" onClick={() => void refetch()}>
            Try again
          </Button>
        }
      >
        {toFailure(error).title} {toFailure(error).message}
      </ListState>
    );
  }

  async function change(choice: Choice) {
    const result = await saveWithRetry(() => choose(choice));
    if ('failure' in result) {
      toast({ tone: 'error', text: `Not changed. ${result.failure.title}` });
    } else if (result.data.changed) {
      setChecked(null);
      toast({ text: 'Saved. The next question uses it.' });
    } else setChecked({ choice, outcome: result.data });
  }

  async function askProviders() {
    const result = await saveWithRetry(() => refresh());
    if ('failure' in result) {
      toast({ tone: 'error', text: `Not refreshed. ${result.failure.title}` });
      return;
    }
    const bad = result.data.providers.filter(({ problem }) => problem);
    if (bad.length) {
      const names = bad.map(({ name, problem }) => `${name}: ${problem}`);
      toast({ tone: 'error', text: names.join('. ') });
    } else toast({ text: 'The keys and lists are up to date.' });
  }

  const withKey = new Set(data.providers.flatMap(({ name, has_key: has }) => (has ? [name] : [])));
  const usable = data.models.filter(({ provider }) => withKey.has(provider));
  const others = data.models.filter(({ provider }) => !withKey.has(provider));
  const current = data.models.find(({ place }) => place === 0);
  const wanted = isChecking ? originalArgs?.default : undefined;
  const table = (models: Model[], label: string) => (
    <ModelTable
      models={models}
      label={label}
      checking={wanted}
      canChange={!isOffline && !isChecking}
      onDefault={(model) => void change({ default: model.id })}
      onEdit={setOpen}
    />
  );

  return (
    <div className={styles.page}>
      <div className={styles.top}>
        <p>Which language models Lumi may ask, what they cost, and in which order.</p>
        <Button
          variant="secondary"
          icon="git-branch"
          disabled={isOffline || usable.length < 2}
          onClick={() => setOpen('compare')}
        >
          Compare two
        </Button>
        <Button
          variant="secondary"
          icon="refresh-cw"
          loading={isRefreshing}
          disabled={isOffline}
          onClick={() => void askProviders()}
        >
          Refresh list
        </Button>
        <Button
          icon="plus"
          data-shortcut="n"
          disabled={isOffline || withKey.size === 0}
          onClick={() => setOpen('new')}
        >
          Add model
        </Button>
      </div>
      {isOffline && (
        <ListNotice icon="wifi-off">This list may be out of date. Lumi tries again.</ListNotice>
      )}
      {usable.length > 0 ? (
        table(usable, 'Models')
      ) : (
        <ListNotice icon="key-round">
          No provider has a key yet. Add one line to the <code>.env</code> file in Lumi’s folder,
          <code>LLM_API_KEY=your-key</code>, and choose “Refresh list”.
        </ListNotice>
      )}
      <div className={styles.cards}>
        <OrderCard
          list={data}
          usable={usable.filter(({ is_on: isOn }) => isOn)}
          canChange={!isOffline && !isChecking}
          onChange={(choice) => void change(choice)}
        />
        <Card title="Providers and keys">
          <p>
            Put a key of any provider behind <code>LLM_API_KEY=</code> in the <code>.env</code>{' '}
            file. Lumi sees whose it is, and sends it only there. The names below are for using
            several keys at the same time.
          </p>
          <ul className={styles.providers}>
            {data.providers.map((provider) => (
              <li key={provider.id}>
                <strong>{provider.name}</strong>
                <code>{provider.key_name}</code>
                <Pill tone={provider.has_key ? 'success' : 'neutral'} dot>
                  {provider.has_key ? 'Ready' : 'No key'}
                </Pill>
              </li>
            ))}
          </ul>
        </Card>
      </div>
      {others.length > 0 && (
        <details className={styles.more}>
          <summary>Models that need another key ({others.length})</summary>
          {table(others, 'Models without a key')}
        </details>
      )}
      <p className={styles.note}>
        Prices are in US dollars for a million tokens. A token is about three quarters of a word.
        The built-in prices were checked on{' '}
        {showDay(data.prices_checked, { day: 'numeric', month: 'long', year: 'numeric' })}. If a
        provider changes one, correct it with “Edit”.
      </p>

      {checked && (
        <CheckedDialog
          checked={checked}
          current={current}
          isBusy={isChecking}
          onRepeat={(isConfirmed) => void change({ ...checked.choice, confirmed: isConfirmed })}
          onClose={() => setChecked(null)}
        />
      )}
      {open === 'compare' && <CompareDialog models={usable} onClose={() => setOpen(null)} />}
      {open && open !== 'compare' && (
        <ModelDialog
          model={open === 'new' ? null : open}
          providers={data.providers.filter(({ has_key: has }) => has)}
          onSave={async (values) => {
            const result = await saveWithRetry(() => saveModel(values));
            if ('failure' in result) return result.failure;
            toast({ text: 'Saved' });
            setOpen(null);
            return null;
          }}
          onForget={async (id) => {
            const result = await saveWithRetry(() => forgetModel(id));
            if ('failure' in result) return result.failure;
            toast({ text: 'Your changes were removed' });
            setOpen(null);
            return null;
          }}
          onClose={() => setOpen(null)}
        />
      )}
    </div>
  );
}

interface ModelTableProps {
  models: Model[];
  label: string;
  /** The model that is being tried now. */
  checking: string | undefined;
  canChange: boolean;
  onDefault: (model: Model) => void;
  onEdit: (model: Model) => void;
}

function ModelTable({ models, label, checking, canChange, onDefault, onEdit }: ModelTableProps) {
  return (
    <div className={styles.table} role="region" aria-label={label} tabIndex={0}>
      <table>
        <thead>
          <tr>
            <th scope="col">Model</th>
            <th scope="col">Provider</th>
            <th scope="col">Input / 1M</th>
            <th scope="col">Output / 1M</th>
            <th scope="col">Context</th>
            <th scope="col">Role</th>
            <th scope="col">Status</th>
            <th scope="col">
              <span className="visually-hidden">Actions</span>
            </th>
          </tr>
        </thead>
        <tbody>
          {models.map((model) => {
            const { id, name, place, problem, is_on: isOn, long_from: longFrom } = model;
            return (
              <tr key={id}>
                <th scope="row">
                  {name}
                  {longFrom && (
                    <small>
                      From {showSize(longFrom)} tokens: ${model.long_input_usd} and $
                      {model.long_output_usd}
                    </small>
                  )}
                </th>
                <td>{model.provider}</td>
                <td data-label="Input">${model.input_usd}</td>
                <td data-label="Output">${model.output_usd}</td>
                <td data-label="Context">{showSize(model.context)}</td>
                <td data-empty={place === null || undefined}>
                  {place !== null && (
                    <Pill tone={place === 0 ? 'success' : 'neutral'}>
                      {place === 0 ? 'Default' : `Fallback ${place}`}
                    </Pill>
                  )}
                </td>
                <td>
                  <Pill tone={problem ? (isOn ? 'warning' : 'neutral') : 'success'} dot>
                    {!isOn ? 'Switched off' : problem ? 'Not usable' : 'Available'}
                  </Pill>
                </td>
                <td>
                  {place !== 0 && (
                    <Button
                      variant="ghost"
                      aria-label={`Make default: ${name}`}
                      loading={checking === id}
                      disabled={!canChange && checking !== id}
                      onClick={() => onDefault(model)}
                    >
                      Make default
                    </Button>
                  )}
                  <Button
                    variant="ghost"
                    aria-label={`Edit ${name}`}
                    disabled={!canChange}
                    onClick={() => onEdit(model)}
                  >
                    Edit
                  </Button>
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}

interface OrderCardProps {
  list: ModelList;
  usable: Model[];
  canChange: boolean;
  onChange: (choice: Choice) => void;
}

/** Who answers if the default model cannot. */
function OrderCard({ list, usable, canChange, onChange }: OrderCardProps) {
  const { data: settings } = useGetSettingsQuery();
  const order = list.models
    .filter(({ place }) => place !== null)
    .sort((a, b) => (a.place ?? 0) - (b.place ?? 0));
  const [first, ...rest] = order;
  const names = rest.map(({ id }) => id);
  const left = usable.filter(({ place }) => place === null);
  const isAutomatic = list.default_is_automatic && list.fallbacks_are_automatic;
  const numberOf = (name: string) => settings?.find((item) => item.name === name)?.value;
  const tries = Number(numberOf('model_tries') ?? 2);
  const silence = numberOf('model_timeout_seconds') ?? 60;

  return (
    <Card title="Fallback order">
      <p>
        If a model fails, or says nothing for {String(silence)} seconds, Lumi asks{' '}
        {tries > 1 && `it up to ${tries} times, then `}the next one.
        {isAutomatic && ' Lumi has chosen this order. You can change it.'}
      </p>
      {first ? (
        <ol className={styles.order}>
          <li>
            <span>
              {first.name} <small>default</small>
            </span>
          </li>
          {rest.map((model, index) => (
            <li key={model.id}>
              <span>{model.name}</span>
              <button
                type="button"
                aria-label={`Ask ${model.name} earlier`}
                disabled={!canChange || index === 0}
                onClick={() => {
                  const next = names.filter((id) => id !== model.id);
                  next.splice(index - 1, 0, model.id);
                  onChange({ fallbacks: next });
                }}
              >
                <Icon name="chevron-down" />
              </button>
              <button
                type="button"
                aria-label={`Do not ask ${model.name}`}
                disabled={!canChange}
                onClick={() => onChange({ fallbacks: names.filter((id) => id !== model.id) })}
              >
                <Icon name="x" />
              </button>
            </li>
          ))}
        </ol>
      ) : (
        <p>No model can be used yet.</p>
      )}
      {first && rest.length === 0 && (
        <p>Nobody stands in. If this model fails, you are told why.</p>
      )}
      {left.length > 0 && (
        <Select
          aria-label="Add a fallback"
          value=""
          disabled={!canChange}
          options={[
            { value: '', label: 'Add a fallback…' },
            ...left.map(({ id, name }) => ({ value: id, label: name })),
          ]}
          onChange={({ target }) => onChange({ fallbacks: [...names, target.value] })}
        />
      )}
      {!isAutomatic && (
        <Button
          variant="ghost"
          disabled={!canChange}
          onClick={() => onChange({ default: 'auto', fallbacks: ['auto'] })}
        >
          Let Lumi choose
        </Button>
      )}
    </Card>
  );
}

interface CheckedDialogProps {
  checked: Checked;
  current: Model | undefined;
  isBusy: boolean;
  /** Tries it again, or takes it although there are warnings. */
  onRepeat: (isConfirmed: boolean) => void;
  onClose: () => void;
}

/** Nothing was changed yet: a check failed, or there is something to think about first. */
function CheckedDialog({ checked, current, isBusy, onRepeat, onClose }: CheckedDialogProps) {
  const { model, checks, warnings } = checked.outcome;
  const name = modelName(model);
  const isWarning = warnings.length > 0;
  const role = checked.choice.default ? 'the default' : 'a fallback';
  return (
    <Dialog
      title={isWarning ? `Make ${name} the default?` : `Cannot make ${name} ${role}`}
      onClose={onClose}
    >
      <div className={styles.checked}>
        {isWarning ? (
          <Notice tone="warning" icon="triangle-alert" title="It works, but:">
            {warnings.join(' ')}
          </Notice>
        ) : (
          <Notice tone="error" icon="circle-x" title="Nothing was changed.">
            {current && `The default stays ${current.name}.`}
          </Notice>
        )}
        <h3>What was checked</h3>
        <ul>
          {checks.map((check) => (
            <li key={check.name}>
              <Icon name={check.is_ok ? 'circle-check' : 'circle-x'} />
              <span>
                <span className="visually-hidden">{check.is_ok ? 'Yes: ' : 'No: '}</span>
                {check.name}
                {check.detail && <small>{check.detail}</small>}
              </span>
            </li>
          ))}
        </ul>
        <div className={styles.actions}>
          <Button variant="secondary" data-autofocus onClick={onClose}>
            {isWarning && current ? `Keep ${current.name}` : 'Close'}
          </Button>
          <Button
            icon={isWarning ? 'check' : 'refresh-cw'}
            loading={isBusy}
            onClick={() => onRepeat(isWarning)}
          >
            {isWarning ? 'Use it anyway' : 'Try again'}
          </Button>
        </div>
      </div>
    </Dialog>
  );
}
