import { useId, type ComponentProps, type ReactNode } from 'react';
import { Icon } from '@/components/atoms/Icon/Icon';
import { TextInput } from '@/components/atoms/TextInput/TextInput';
import styles from './FormField.module.scss';

/** What connects a control with its label, help and error. */
interface FieldControl {
  id: string;
  'aria-invalid': boolean;
  'aria-describedby': string | undefined;
}

interface FormFieldProps extends Omit<ComponentProps<typeof TextInput>, 'children'> {
  label: string;
  help?: string;
  error?: string;
  /** Another control, such as a select, instead of the text box. */
  children?: (control: FieldControl) => ReactNode;
}

/** A labelled input. Screen readers hear the help and the error with the input. */
export function FormField({ label, help, error, children, ...input }: FormFieldProps) {
  const id = useId();
  const described = [error && `${id}-error`, help && `${id}-help`].filter(Boolean).join(' ');
  const control: FieldControl = {
    id,
    'aria-invalid': Boolean(error),
    'aria-describedby': described || undefined,
  };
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
      {children ? children(control) : <TextInput {...input} {...control} />}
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
