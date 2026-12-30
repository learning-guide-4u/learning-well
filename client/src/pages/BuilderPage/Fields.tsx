import { useRef, useState } from 'react';
import { Select } from '@/components/atoms/Select/Select';
import { TextArea } from '@/components/atoms/TextInput/TextInput';
import { FormField } from '@/components/molecules/FormField/FormField';
import styles from './BuilderPage.module.scss';

interface ValueFieldProps {
  label: string;
  /** The name that a problem uses for this field. */
  name: string;
  value: string;
  onChange: (value: string) => void;
  /** The variables that can be used here. */
  names: string[];
  rows?: number;
  placeholder?: string;
  help?: string;
  error?: string;
}

/** A text that can contain variables. They can be chosen, so nobody has to remember their names. */
export function ValueField(props: ValueFieldProps) {
  const { label, name, value, onChange, names, rows = 1, placeholder, help, error } = props;
  const box = useRef<HTMLTextAreaElement>(null);
  return (
    <div className={styles.value}>
      <FormField label={label} help={help} error={error}>
        {(control) => (
          <TextArea
            {...control}
            ref={box}
            name={name}
            rows={rows}
            maxLength={8000}
            placeholder={placeholder}
            value={value}
            onChange={({ target }) => onChange(target.value)}
          />
        )}
      </FormField>
      <Select
        aria-label={`Put a variable into “${label}”`}
        value=""
        options={[
          { value: '', label: 'Insert a variable…' },
          ...names.map((one) => ({ value: one, label: one })),
        ]}
        onChange={({ target }) => {
          const at = box.current?.selectionStart ?? value.length;
          const end = box.current?.selectionEnd ?? at;
          onChange(`${value.slice(0, at)}{{${target.value}}}${value.slice(end)}`);
          box.current?.focus();
        }}
      />
    </div>
  );
}

interface NumberFieldProps {
  label: string;
  name: string;
  value: number;
  min: number;
  max: number;
  onChange: (value: number) => void;
  help?: string;
  error?: string;
}

/** A whole number. While it is being typed it may be empty or wrong, and then it does not count. */
export function NumberField({ value, min, max, onChange, ...field }: NumberFieldProps) {
  const [typed, setTyped] = useState<string | null>(null);
  return (
    <FormField
      {...field}
      type="number"
      min={min}
      max={max}
      step={1}
      value={typed ?? value}
      onBlur={() => setTyped(null)}
      onChange={({ target }) => {
        setTyped(target.value);
        const number = Number(target.value);
        if (target.value && Number.isInteger(number) && number >= min && number <= max) {
          onChange(number);
        }
      }}
    />
  );
}

interface NameFieldProps {
  label: string;
  name: string;
  value: string;
  onChange: (value: string) => void;
  help?: string;
  error?: string;
}

/** The name of a variable. What cannot be in a name becomes a line. */
export function NameField({ value, onChange, ...field }: NameFieldProps) {
  return (
    <FormField
      {...field}
      maxLength={40}
      autoComplete="off"
      spellCheck={false}
      value={value}
      onChange={({ target }) =>
        onChange(target.value.replace(/[^A-Za-z0-9_]/g, '_').replace(/^\d/, '_$&'))
      }
    />
  );
}
