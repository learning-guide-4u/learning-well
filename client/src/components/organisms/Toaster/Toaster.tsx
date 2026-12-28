import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useRef,
  useState,
  type ReactNode,
} from 'react';
import { Icon } from '@/components/atoms/Icon/Icon';
import { classNames } from '@/utils/classNames';
import styles from './Toaster.module.scss';

interface Toast {
  tone?: 'success' | 'error';
  text: string;
  action?: { label: string; onClick: () => void };
}

const STAYS_MS = 5_000;

const ToastContext = createContext<(toast: Toast) => void>(() => undefined);

/** Returns a function that shows a short message at the bottom right. */
export const useToast = () => useContext(ToastContext);

export function Toaster({ children }: { children: ReactNode }) {
  const [toasts, setToasts] = useState<(Toast & { id: number })[]>([]);
  const nextId = useRef(0);
  const show = useCallback((toast: Toast) => {
    nextId.current += 1;
    const id = nextId.current;
    setToasts((current) => [...current.slice(-2), { ...toast, id }]);
  }, []);
  return (
    <ToastContext value={show}>
      {children}
      {/* Always present, because screen readers announce only changes inside a known region. */}
      <div role="status" className={styles.toaster}>
        {toasts.map(({ id, ...toast }) => (
          <ToastItem
            key={id}
            toast={toast}
            onClose={() => setToasts((current) => current.filter((other) => other.id !== id))}
          />
        ))}
      </div>
    </ToastContext>
  );
}

function ToastItem({ toast, onClose }: { toast: Toast; onClose: () => void }) {
  const { tone = 'success', text, action } = toast;
  // The time stands still while the user points at the message or moves to its button.
  const [isPaused, setIsPaused] = useState(false);
  const close = useRef(onClose);

  useEffect(() => {
    if (isPaused) return;
    const timer = setTimeout(() => close.current(), STAYS_MS);
    return () => clearTimeout(timer);
  }, [isPaused]);

  return (
    <div
      className={classNames(styles.toast, tone === 'error' && styles.error)}
      onMouseEnter={() => setIsPaused(true)}
      onMouseLeave={() => setIsPaused(false)}
      onFocus={() => setIsPaused(true)}
      onBlur={() => setIsPaused(false)}
    >
      <Icon name={tone === 'error' ? 'circle-x' : 'circle-check'} />
      <span>{text}</span>
      {action && (
        <button
          type="button"
          onClick={() => {
            action.onClick();
            onClose();
          }}
        >
          {action.label}
        </button>
      )}
    </div>
  );
}
