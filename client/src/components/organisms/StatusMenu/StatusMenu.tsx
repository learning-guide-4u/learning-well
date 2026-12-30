import { useEffect, useId, useRef, useState } from 'react';
import { Button } from '@/components/atoms/Button/Button';
import { Icon } from '@/components/atoms/Icon/Icon';
import { Pill, type Tone } from '@/components/atoms/Pill/Pill';
import type { Problem } from '@/components/molecules/Banner/Banner';
import styles from './StatusMenu.module.scss';

interface StatusMenuProps {
  tone: Tone;
  label: string;
  /** Shown beside the label when all is well. */
  address?: string;
  details: string;
  problems: Problem[];
  isChecking: boolean;
  onCheck: () => void;
}

/** The status pill in the top bar. It opens the details and every current problem. */
export function StatusMenu(props: StatusMenuProps) {
  const { tone, label, address, details, problems, isChecking, onCheck } = props;
  const [isOpen, setIsOpen] = useState(false);
  const container = useRef<HTMLDivElement>(null);
  const toggle = useRef<HTMLButtonElement>(null);
  const menuId = useId();

  useEffect(() => {
    if (!isOpen) return;
    const closeOutside = (event: PointerEvent) => {
      if (!container.current?.contains(event.target as Node)) setIsOpen(false);
    };
    const closeOnEscape = (event: KeyboardEvent) => {
      if (event.key !== 'Escape') return;
      setIsOpen(false);
      toggle.current?.focus();
    };
    document.addEventListener('pointerdown', closeOutside);
    document.addEventListener('keydown', closeOnEscape);
    return () => {
      document.removeEventListener('pointerdown', closeOutside);
      document.removeEventListener('keydown', closeOnEscape);
    };
  }, [isOpen]);

  return (
    <div ref={container} className={styles.container}>
      <span role="status" className="visually-hidden">
        {label}
      </span>
      <button
        ref={toggle}
        type="button"
        className={styles.toggle}
        aria-expanded={isOpen}
        aria-controls={isOpen ? menuId : undefined}
        onClick={() => setIsOpen(!isOpen)}
      >
        <Pill tone={tone} dot>
          <span className={tone === 'success' ? styles.quiet : undefined}>{label}</span>
          {address && <span className={styles.address}> · {address}</span>}
        </Pill>
      </button>
      {isOpen && (
        <div id={menuId} className={styles.menu}>
          <p>{details}</p>
          {problems.length > 0 && (
            <ul>
              {problems.map(({ id, icon, title, message }) => (
                <li key={id}>
                  <Icon name={icon} />
                  <span>
                    <strong>{title}</strong> {message}
                  </span>
                </li>
              ))}
            </ul>
          )}
          <Button variant="secondary" icon="refresh-cw" loading={isChecking} onClick={onCheck}>
            Check now
          </Button>
        </div>
      )}
    </div>
  );
}
