import type { ComponentProps } from 'react';
import { Icon } from '@/components/atoms/Icon/Icon';
import { classNames } from '@/utils/classNames';
import styles from './Button.module.scss';

interface ButtonProps extends ComponentProps<'button'> {
  variant?: 'primary' | 'secondary' | 'ghost' | 'danger';
  icon?: string;
  /** Shows a spinner and ignores clicks. The button keeps the keyboard focus. */
  loading?: boolean;
}

export function Button({
  variant = 'primary',
  icon,
  loading = false,
  type = 'button',
  className,
  onClick,
  children,
  ...rest
}: ButtonProps) {
  return (
    <button
      {...rest}
      type={type}
      className={classNames(styles.button, styles[variant], className)}
      aria-disabled={loading || undefined}
      onClick={loading ? (event) => event.preventDefault() : onClick}
    >
      {loading ? <Icon name="loader" spin /> : icon && <Icon name={icon} />}
      {children}
    </button>
  );
}
