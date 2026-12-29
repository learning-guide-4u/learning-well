import { useId, useState } from 'react';
import { Button } from '@/components/atoms/Button/Button';
import { Select } from '@/components/atoms/Select/Select';
import { Dialog } from '@/components/molecules/Dialog/Dialog';
import { FormField } from '@/components/molecules/FormField/FormField';
import { Notice } from '@/components/molecules/Notice/Notice';
import type { Failure } from '@/types/failure';
import type { Model, ModelProvider, ModelValues } from '@/types/models';
import { modelName } from '@/utils/money';
import styles from './ModelsPage.module.scss';

const PRICE = /^\d{1,5}(\.\d{1,6})?$/;
const PRICE_ERROR = 'Enter an amount such as 2.50, or 0';
const USUAL_CONTEXT = 128_000;

interface ModelDialogProps {
  /** Null to add a new one. */
  model: Model | null;
  /** Those that have a key. */
  providers: ModelProvider[];
  /** Each returns what went wrong, or null. */
  onSave: (values: ModelValues) => Promise<Failure | null>;
  onForget: (id: string) => Promise<Failure | null>;
  onClose: () => void;
}

/** Adds any model of a provider, or corrects the price of one. A new one is tried first. */
export function ModelDialog({ model, providers, onSave, onForget, onClose }: ModelDialogProps) {
  const [providerId, setProviderId] = useState(providers[0]?.id ?? '');
  const [name, setName] = useState('');
  const [input, setInput] = useState(model?.input_usd ?? '');
  const [output, setOutput] = useState(model?.output_usd ?? '');
  const [cached, setCached] = useState(model?.cached_usd ?? '');
  const [context, setContext] = useState(String(model?.context ?? USUAL_CONTEXT));
  const [isOn, setIsOn] = useState(model?.is_on ?? true);
  const [isTouched, setIsTouched] = useState(false);
  const [busy, setBusy] = useState<'save' | 'forget' | null>(null);
  const [failure, setFailure] = useState<Failure | null>(null);
  const listId = useId();
  const offers = providers.find(({ id }) => id === providerId)?.offers ?? [];

  function chooseName(typed: string) {
    setName(typed);
    const offer = offers.find(({ id }) => modelName(id) === typed.trim());
    // Some providers tell the price together with the name.
    if (offer?.input_usd) setInput(offer.input_usd);
    if (offer?.output_usd) setOutput(offer.output_usd);
    if (offer?.context) setContext(String(offer.context));
  }

  const errors = {
    name: model || /^\S+$/.test(name.trim()) ? undefined : 'Enter the name, without spaces',
    input: PRICE.test(input.trim()) ? undefined : PRICE_ERROR,
    output: PRICE.test(output.trim()) ? undefined : PRICE_ERROR,
    cached: !cached.trim() || PRICE.test(cached.trim()) ? undefined : PRICE_ERROR,
    context: /^\d{4,9}$/.test(context.trim()) ? undefined : 'Enter a whole number from 1000',
  };
  const shown = isTouched
    ? errors
    : { ...errors, name: undefined, input: undefined, output: undefined };

  async function run(what: 'save' | 'forget', work: () => Promise<Failure | null>) {
    setBusy(what);
    setFailure(null);
    const problem = await work();
    setFailure(problem);
    if (problem) setBusy(null);
  }

  function save() {
    setIsTouched(true);
    if (busy || Object.values(errors).some(Boolean)) return;
    const values: ModelValues = {
      id: model?.id ?? `${providerId}/${name.trim()}`,
      input_usd: input.trim(),
      output_usd: output.trim(),
      cached_usd: cached.trim() || null,
      context: Number(context),
      is_on: isOn,
    };
    void run('save', () => onSave(values));
  }

  return (
    <Dialog title={model ? `Edit ${model.name}` : 'Add a model'} onClose={onClose}>
      <form
        noValidate
        className={styles.form}
        onSubmit={(event) => {
          event.preventDefault();
          save();
        }}
      >
        {failure && (
          <Notice tone="error" icon="circle-alert" title="Not saved.">
            {failure.message || failure.title}
          </Notice>
        )}
        {!model && (
          <>
            <FormField label="Provider" help="Those with a key in your .env file.">
              {(control) => (
                <Select
                  {...control}
                  data-autofocus
                  value={providerId}
                  options={providers.map(({ id, name: label }) => ({ value: id, label }))}
                  onChange={({ target }) => setProviderId(target.value)}
                />
              )}
            </FormField>
            <FormField
              label="Name of the model"
              required
              isPath
              autoComplete="off"
              spellCheck={false}
              list={listId}
              value={name}
              error={shown.name}
              help={
                offers.length > 0
                  ? `The provider offers ${offers.length}. Type to choose one.`
                  : 'As the provider writes it. After “Refresh list”, you can choose from a list.'
              }
              onChange={({ target }) => chooseName(target.value)}
            />
            <datalist id={listId}>
              {offers.map(({ id }) => (
                <option key={id} value={modelName(id)} />
              ))}
            </datalist>
          </>
        )}
        <div className={styles.pair}>
          <FormField
            label="Input, for 1M tokens ($)"
            required
            inputMode="decimal"
            value={input}
            error={shown.input}
            onChange={({ target }) => setInput(target.value)}
          />
          <FormField
            label="Output, for 1M tokens ($)"
            required
            inputMode="decimal"
            value={output}
            error={shown.output}
            onChange={({ target }) => setOutput(target.value)}
          />
          <FormField
            label="Repeated input ($)"
            inputMode="decimal"
            value={cached}
            error={shown.cached}
            help="Some providers charge less for it. May stay empty."
            onChange={({ target }) => setCached(target.value)}
          />
          <FormField
            label="Context (tokens)"
            inputMode="numeric"
            value={context}
            error={shown.context}
            help="How much the model can read at once."
            onChange={({ target }) => setContext(target.value)}
          />
        </div>
        <label className={styles.check}>
          <input
            type="checkbox"
            checked={isOn}
            onChange={({ target }) => setIsOn(target.checked)}
          />
          Lumi may use this model
        </label>
        <p>
          {model
            ? 'The price counts from now on. What was spent before stays as it was.'
            : 'Lumi asks the model a tiny question first. It is saved only if it answers.'}
        </p>
        <div className={styles.actions}>
          {model?.is_own && (
            <Button
              variant="ghost"
              icon="undo-2"
              title="A model you added disappears. One that came with Lumi gets its first values back."
              loading={busy === 'forget'}
              onClick={() => void run('forget', () => onForget(model.id))}
            >
              Remove my changes
            </Button>
          )}
          <span />
          <Button variant="secondary" onClick={onClose}>
            Cancel
          </Button>
          <Button type="submit" loading={busy === 'save'}>
            {model ? 'Save' : busy === 'save' ? 'Trying it…' : 'Try and add'}
          </Button>
        </div>
      </form>
    </Dialog>
  );
}
