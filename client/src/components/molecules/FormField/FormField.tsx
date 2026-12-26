import { useId, type ComponentProps } from 'react';
import { Icon } from '@/components/atoms/Icon/Icon';
import { TextInput } from '@/components/atoms/TextInput/TextInput';
import styles from './FormField.module.scss';

interface FormFieldProps extends ComponentProps<typeof TextInput> {
  label: string;
  help?: string;
  error?: string;
}

/** A labelled input. Screen readers hear the help and the error with the input. */
export function FormField({ label, help, error, ...input }: FormFieldProps) {
  const id = useId();
  const described = [error && `${id}-error`, help && `${id}-help`].filter(Boolean).join(' ');
  return (
    <div className={styles.field}>
      <label htmlFor={id} className={styles.label}>
        {label}
        {input.required && (
          <span aria-hidden="true" className={styles.required}>
            {' *'}
          </span>
        )}
      </label>
      <TextInput
        {...input}
        id={id}
        aria-invalid={Boolean(error)}
        aria-describedby={described || undefined}
      />
      {error && (
        <p id={`${id}-error`} className={styles.error}>
          <Icon name="circle-alert" size={14} />
          {error}
        </p>
      )}
      {help && (
        <p id={`${id}-help`} className={styles.help}>
          {help}
        </p>
      )}
    </div>
  );
}
