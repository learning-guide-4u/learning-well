import { useState } from 'react';
import { useForm } from 'react-hook-form';
import { Button } from '@/components/atoms/Button/Button';
import { Icon } from '@/components/atoms/Icon/Icon';
import { Pill } from '@/components/atoms/Pill/Pill';
import { Select } from '@/components/atoms/Select/Select';
import { TextInput } from '@/components/atoms/TextInput/TextInput';
import { Notice } from '@/components/molecules/Notice/Notice';
import type { Setting, SettingsChanges } from '@/types/api';
import type { Failure } from '@/types/failure';
import { checkText, describeSetting, fromText, toText } from '@/utils/settings';
import styles from './SettingsTable.module.scss';

interface SettingsTableProps {
  settings: Setting[];
  /** False while the backend cannot be reached. */
  canSave: boolean;
  /** Returns what went wrong, or null after saving. */
  onSave: (changes: SettingsChanges) => Promise<Failure | null>;
}

/** Without this, a reset would follow resetOptions below and keep what the user typed. */
const FULL_RESET = { keepDirtyValues: false, keepErrors: false };

export function SettingsTable({ settings, canSave, onSave }: SettingsTableProps) {
  const [isSaved, setIsSaved] = useState(false);
  const form = useForm<Record<string, string>>({
    mode: 'onChange',
    // New values from the backend are shown, but never replace what the user is typing.
    values: Object.fromEntries(settings.map(({ name, value }) => [name, toText(value)])),
    resetOptions: { keepDirtyValues: true, keepErrors: true },
  });
  const { errors, dirtyFields, isDirty, isSubmitting } = form.formState;

  const save = form.handleSubmit(async (typed) => {
    setIsSaved(false);
    const changes: SettingsChanges = {};
    for (const setting of settings) {
      const text = typed[setting.name];
      if (dirtyFields[setting.name] && text !== undefined) {
        changes[setting.name] = fromText(text, setting);
      }
    }
    const failure = await onSave(changes);
    if (!failure) {
      form.reset(typed, FULL_RESET);
      setIsSaved(true);
      return;
    }
    let isShownBesideField = false;
    for (const { field, message } of failure.fields) {
      if (!settings.some(({ name }) => name === field)) continue;
      form.setError(field, { message }, { shouldFocus: !isShownBesideField });
      isShownBesideField = true;
    }
    if (!isShownBesideField) {
      const details = failure.fields.map(({ message }) => message).join(' ');
      form.setError('root', { message: details || `${failure.title} ${failure.message}` });
    }
  });

  return (
    <form
      noValidate
      onSubmit={(event) => {
        event.preventDefault();
        if (canSave && isDirty && !isSubmitting) void save(event);
      }}
    >
      <div className={styles.header}>
        <div>
          <h2>Settings</h2>
          <p>Change what is safe while Lumi is running. Settings that need a restart say so.</p>
        </div>
        <Button
          variant="secondary"
          disabled={!isDirty || isSubmitting}
          onClick={() => form.reset(undefined, FULL_RESET)}
        >
          Discard
        </Button>
        <Button type="submit" icon="check" disabled={!isDirty || !canSave} loading={isSubmitting}>
          {isSubmitting ? 'Saving…' : 'Save changes'}
        </Button>
      </div>
      <p role="status" className={styles.result}>
        {isSaved && !isDirty && 'Saved.'}
        {isDirty && !canSave && 'The backend cannot be reached. Your changes are kept here.'}
      </p>
      {errors.root?.message && (
        <Notice tone="error" icon="circle-alert" title="Not saved.">
          {errors.root.message}
        </Notice>
      )}
      <div className={styles.card}>
        <table>
          <thead>
            <tr>
              <th scope="col">Setting</th>
              <th scope="col">Value</th>
              <th scope="col">Comes from</th>
              <th scope="col">When it applies</th>
            </tr>
          </thead>
          <tbody>
            {settings.map((setting) => {
              const { name, source, locked } = setting;
              const { label, help, options, isPath } = describeSetting(name);
              const error = errors[name]?.message;
              const note = locked ? `Fixed by the ${source}. Change it there.` : help;
              const input = {
                id: name,
                disabled: locked,
                'aria-invalid': Boolean(error),
                'aria-describedby': error || note ? `${name}-note` : undefined,
                ...form.register(name, {
                  validate: (text) => locked || (checkText(text, setting) ?? true),
                }),
              };
              return (
                <tr key={name}>
                  <th scope="row">
                    <label htmlFor={name}>{label}</label>
                  </th>
                  <td>
                    {options ? (
                      <Select {...input} options={options} />
                    ) : (
                      <TextInput
                        {...input}
                        isPath={isPath}
                        autoComplete="off"
                        spellCheck={false}
                        trailing={
                          locked && (
                            <span className={styles.lock}>
                              <Icon name="lock" />
                            </span>
                          )
                        }
                      />
                    )}
                    {(error || note) && (
                      <p id={`${name}-note`} className={error ? styles.error : styles.note}>
                        {error ?? note}
                      </p>
                    )}
                  </td>
                  <td>
                    <Pill>{source}</Pill>
                  </td>
                  <td>
                    <WhenItApplies setting={setting} />
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </form>
  );
}

function WhenItApplies({ setting }: { setting: Setting }) {
  if (setting.applies === 'now') {
    return (
      <Pill tone="success" dot>
        Applies now
      </Pill>
    );
  }
  return (
    <Pill tone="warning" dot>
      {setting.waiting_for_restart ? 'Restart to apply' : 'Needs restart'}
    </Pill>
  );
}
