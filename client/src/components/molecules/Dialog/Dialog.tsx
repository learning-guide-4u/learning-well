import { useId, useLayoutEffect, useRef, type ReactNode } from 'react';
import { Icon } from '@/components/atoms/Icon/Icon';
import { classNames } from '@/utils/classNames';
import styles from './Dialog.module.scss';

interface DialogProps {
  title: string;
  /** A modal dialog covers the page. Without it, the panel stands beside the content. */
  isModal?: boolean;
  /** At the right edge, wide enough to compare two texts, or a menu at the left edge. */
  size?: 'normal' | 'wide' | 'side' | 'menu';
  onClose: () => void;
  children: ReactNode;
}

/**
 * A window on top of the page. The browser's own dialog keeps the focus inside and gives it back
 * at the end. The element with data-autofocus gets the focus first.
 */
export function Dialog({ title, isModal = true, size = 'normal', onClose, children }: DialogProps) {
  const dialog = useRef<HTMLDialogElement>(null);
  const titleId = useId();

  useLayoutEffect(() => {
    const element = dialog.current;
    if (!element) return;
    const opener = document.activeElement;
    if (isModal) element.showModal();
    else element.show();
    element.querySelector<HTMLElement>('[data-autofocus]')?.focus();
    return () => {
      element.close();
      if (opener instanceof HTMLElement) opener.focus();
    };
  }, [isModal]);

  return (
    <dialog
      ref={dialog}
      data-modal={isModal || undefined}
      className={classNames(styles.dialog, styles[size], !isModal && styles.beside)}
      aria-labelledby={titleId}
      onCancel={(event) => {
        event.preventDefault(); // React removes the dialog, not the browser.
        onClose();
      }}
      onClick={({ target, clientX }) => {
        // Beside a menu, a click on the page closes it.
        const element = dialog.current;
        const isBeside = element && clientX > element.getBoundingClientRect().right;
        if (size === 'menu' && target === element && isBeside) onClose();
      }}
      onKeyDown={(event) => {
        if (event.key !== 'Escape') return;
        event.preventDefault();
        event.stopPropagation(); // Closes only the top dialog.
        onClose();
      }}
    >
      <div className={styles.header}>
        <h2 id={titleId}>{title}</h2>
        <button type="button" className={styles.close} aria-label="Close" onClick={onClose}>
          <Icon name="x" />
        </button>
      </div>
      {children}
    </dialog>
  );
}
