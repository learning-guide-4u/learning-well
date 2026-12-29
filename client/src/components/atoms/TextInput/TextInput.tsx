import type { ComponentProps, ReactNode } from 'react';
import { classNames } from '@/utils/classNames';
import styles from './TextInput.module.scss';

interface TextInputProps extends ComponentProps<'input'> {
  /** Something at the end of the box, such as a show button. */
  trailing?: ReactNode;
  isPath?: boolean;
}

export function TextInput({ trailing, isPath = false, ...input }: TextInputProps) {
  return (
    <div className={styles.box}>
      <input type="text" {...input} className={classNames(styles.input, isPath && styles.path)} />
      {trailing}
    </div>
  );
}

/** A box for several lines. The user can make it taller. */
export function TextArea(props: ComponentProps<'textarea'>) {
  return <textarea rows={4} {...props} className={styles.area} />;
}
