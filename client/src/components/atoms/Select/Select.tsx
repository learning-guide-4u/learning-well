import type { ComponentProps } from 'react';
import styles from './Select.module.scss';

interface SelectProps extends ComponentProps<'select'> {
  /** A plain text is both the value and the label. */
  options: (string | { value: string; label: string })[];
}

export function Select({ options, ...select }: SelectProps) {
  return (
    <select {...select} className={styles.select}>
      {options.map((option) => {
        const { value, label } =
          typeof option === 'string' ? { value: option, label: option } : option;
        return (
          <option key={value} value={value}>
            {label}
          </option>
        );
      })}
    </select>
  );
}
