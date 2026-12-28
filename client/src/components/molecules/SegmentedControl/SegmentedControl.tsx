import { useId } from 'react';
import styles from './SegmentedControl.module.scss';

interface SegmentedControlProps<T extends string> {
  label: string;
  options: readonly T[];
  /** What to show for an option, if not its own name. */
  describe?: (option: T) => string;
  value: T;
  onChange: (value: T) => void;
}

/** A choice between a few options. Built on radio buttons, so the arrow keys work. */
export function SegmentedControl<T extends string>({
  label,
  options,
  describe = (option) => option,
  value,
  onChange,
}: SegmentedControlProps<T>) {
  const name = useId();
  return (
    <fieldset className={styles.group}>
      <legend className="visually-hidden">{label}</legend>
      {options.map((option) => (
        <label key={option}>
          <input
            type="radio"
            name={name}
            checked={option === value}
            onChange={() => onChange(option)}
          />
          {describe(option)}
        </label>
      ))}
    </fieldset>
  );
}
