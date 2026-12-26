import type { ComponentProps } from 'react';
import styles from './Select.module.scss';

interface SelectProps extends ComponentProps<'select'> {
  options: string[];
}

export function Select({ options, ...select }: SelectProps) {
  return (
    <select {...select} className={styles.select}>
      {options.map((option) => (
        <option key={option}>{option}</option>
      ))}
    </select>
  );
}
