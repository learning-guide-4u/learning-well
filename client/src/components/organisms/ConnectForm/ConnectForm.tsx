import { useState } from 'react';
import { useForm, type FieldPath } from 'react-hook-form';
import { Button } from '@/components/atoms/Button/Button';
import { Icon } from '@/components/atoms/Icon/Icon';
import { FormField } from '@/components/molecules/FormField/FormField';
import { Notice } from '@/components/molecules/Notice/Notice';
import type { Failure } from '@/types/failure';
import { connectionSchema, type Connection } from '@/utils/connection';
import styles from './ConnectForm.module.scss';

interface ConnectFormProps {
  defaultAddress: string;
  /** Why signing in with a link did not work. */
  linkFailure?: Failure | null;
  /** Returns what went wrong, or null after connecting. */
  onConnect: (connection: Connection) => Promise<Failure | null>;
}

const { address: addressSchema, token: tokenSchema } = connectionSchema.shape;

const STEPS = [
  'Start the backend from its folder.',
  'Check the port in its settings.',
  'If the backend is running, add this page’s address to its allowed_origins setting.',
];

export function ConnectForm({ defaultAddress, linkFailure = null, onConnect }: ConnectFormProps) {
  const [failure, setFailure] = useState(linkFailure);
  const [isTokenShown, setIsTokenShown] = useState(false);
  const { register, handleSubmit, setError, formState } = useForm<Connection>({
    mode: 'onTouched',
    defaultValues: { address: defaultAddress, token: '' },
  });
  const { errors, isSubmitting } = formState;

  const submit = handleSubmit(
    async (typed) => {
      setFailure(null);
      const result = await onConnect(connectionSchema.parse(typed));
      if (!result || result.kind === 'cancelled') return;
      setFailure(result);
      const [field, message] = explainField(result);
      setError(field, { message }, { shouldFocus: true });
    },
    () => setFailure(null),
  );

  return (
    <form
      className={styles.form}
      noValidate
      onSubmit={(event) => {
        event.preventDefault();
        if (!isSubmitting) void submit(event);
      }}
    >
      <p className={styles.intro}>
        Lumi runs on this computer. Enter where your backend is running and your local access token.
      </p>
      {failure && (
        <Notice
          tone={failure.kind === 'unreachable' ? 'error' : 'warning'}
          icon={ICONS[failure.kind] ?? 'triangle-alert'}
          title={failure.title}
        >
          {failure.message}
        </Notice>
      )}
      <FormField
        label="Backend address"
        required
        readOnly={isSubmitting}
        autoComplete="off"
        spellCheck={false}
        error={errors.address?.message}
        {...register('address', {
          validate: (value) => addressSchema.safeParse(value).error?.issues[0]?.message ?? true,
        })}
      />
      <FormField
        label="Access token"
        required
        readOnly={isSubmitting}
        type={isTokenShown ? 'text' : 'password'}
        autoComplete="off"
        spellCheck={false}
        help="Used only to sign in, and not kept. It is never put in the address bar or in logs."
        error={errors.token?.message}
        trailing={
          <button
            type="button"
            className={styles.reveal}
            aria-label="Show token"
            aria-pressed={isTokenShown}
            onClick={() => setIsTokenShown((shown) => !shown)}
          >
            <Icon name="eye" />
          </button>
        }
        {...register('token', {
          validate: (value) => tokenSchema.safeParse(value).error?.issues[0]?.message ?? true,
        })}
      />
      <Button type="submit" icon="plug" loading={isSubmitting}>
        {isSubmitting ? 'Connecting…' : 'Connect'}
      </Button>
      {failure?.kind === 'unreachable' && (
        <div className={styles.steps}>
          <h2>Try this:</h2>
          <ol>
            {STEPS.map((step) => (
              <li key={step}>{step}</li>
            ))}
          </ol>
        </div>
      )}
    </form>
  );
}

const ICONS: Partial<Record<Failure['kind'], string>> = {
  unreachable: 'wifi-off',
  timed_out: 'clock',
  token_rejected: 'key-round',
  link_rejected: 'key-round',
};

function explainField(failure: Failure): [FieldPath<Connection>, string] {
  switch (failure.kind) {
    case 'token_rejected':
      return ['token', 'Token rejected by the backend'];
    case 'unreachable':
      return ['address', 'Nothing answered here'];
    case 'timed_out':
      return ['address', 'No reply in time'];
    case 'not_lumi':
      return ['address', 'This is not Lumi'];
    default:
      return ['address', 'Could not connect'];
  }
}
