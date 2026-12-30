import { useId, useState } from 'react';
import { Icon } from '@/components/atoms/Icon/Icon';
import { classNames } from '@/utils/classNames';
import styles from './Banner.module.scss';

export interface Problem {
  id: string;
  tone: 'warning' | 'error' | 'dry';
  icon: string;
  title: string;
  message: string;
  action?: { label: string; onClick: () => void };
  /** Opens below the message with "How to fix". */
  steps?: string[];
}

/** The strip under the top bar. It pushes the content down and never covers it. */
export function Banner({ problem }: { problem: Problem }) {
  const { tone, icon, title, message, action, steps } = problem;
  const [isOpen, setIsOpen] = useState(false);
  const stepsId = useId();
  return (
    <div role="alert" className={classNames(styles.banner, styles[tone])}>
      <Icon name={icon} />
      <div className={styles.text}>
        <p>
          <strong>{title}</strong> {message}
        </p>
        {isOpen && steps && (
          <ol id={stepsId}>
            {steps.map((step) => (
              <li key={step}>{step}</li>
            ))}
          </ol>
        )}
      </div>
      {action && (
        <button type="button" onClick={action.onClick}>
          {action.label}
        </button>
      )}
      {steps && (
        <button
          type="button"
          aria-expanded={isOpen}
          aria-controls={isOpen ? stepsId : undefined}
          onClick={() => setIsOpen(!isOpen)}
        >
          How to fix
        </button>
      )}
    </div>
  );
}
