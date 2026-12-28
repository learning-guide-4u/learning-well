import { useEffect, useRef } from 'react';
import { Icon } from '@/components/atoms/Icon/Icon';
import styles from './SearchBox.module.scss';

interface SearchBoxProps {
  label: string;
  value: string;
  onChange: (value: string) => void;
}

/** The browser holds the text, so typing is never slowed down by the list. */
export function SearchBox({ label, value, onChange }: SearchBoxProps) {
  const input = useRef<HTMLInputElement>(null);
  /** Typed texts that have not come back as the value yet. The value is a little slower. */
  const typed = useRef<string[]>([]);
  useEffect(() => {
    const index = typed.current.indexOf(value);
    typed.current = index < 0 ? [] : typed.current.slice(index + 1);
    // Changed by something other than typing, such as "Clear" or the back button.
    if (input.current && index < 0) input.current.value = value;
  }, [value]);
  return (
    <span className={styles.search}>
      <Icon name="search" />
      <input
        ref={input}
        type="search"
        aria-label={label}
        placeholder={`${label}…`}
        maxLength={200}
        defaultValue={value}
        onChange={(event) => {
          typed.current.push(event.target.value);
          onChange(event.target.value);
        }}
      />
    </span>
  );
}
