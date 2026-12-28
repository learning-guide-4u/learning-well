import { useId, useState, type KeyboardEvent, type ReactNode } from 'react';
import { Icon } from '@/components/atoms/Icon/Icon';
import { Dialog } from '@/components/molecules/Dialog/Dialog';
import { classNames } from '@/utils/classNames';
import styles from './CommandPalette.module.scss';

export interface Command {
  id: string;
  /** Neighbours with the same group share one heading. */
  group: string;
  icon: string;
  label: ReactNode;
  run: () => void;
}

interface CommandPaletteProps {
  text: string;
  /** Replaces the hint below the list, for example while searching. */
  note?: string;
  commands: Command[];
  onText: (text: string) => void;
  onClose: () => void;
}

/**
 * One box to reach any screen, action or item. The focus stays in the text box, and the arrow keys
 * choose from the list below it.
 */
export function CommandPalette({ text, note, commands, onText, onClose }: CommandPaletteProps) {
  const listId = useId();
  const [chosenId, setChosenId] = useState<string | null>(null);
  // Results change while the user types. A choice that is gone falls back to the first.
  const found = commands.findIndex(({ id }) => id === chosenId);
  const chosen = Math.max(0, found);
  const optionId = (index: number) => `${listId}-${index}`;

  function choose(index: number) {
    const next = (index + commands.length) % commands.length;
    setChosenId(commands[next]?.id ?? null);
    document.getElementById(optionId(next))?.scrollIntoView?.({ block: 'nearest' });
  }

  function run(command: Command | undefined) {
    if (!command) return;
    onClose();
    command.run();
  }

  function onKeyDown(event: KeyboardEvent) {
    if (event.nativeEvent.isComposing) return; // Enter ends a word in some languages.
    if (event.key === 'ArrowDown') choose(chosen + 1);
    else if (event.key === 'ArrowUp') choose(chosen - 1);
    else if (event.key === 'Enter') run(commands[chosen]);
    else return;
    event.preventDefault();
  }

  return (
    <Dialog title="Go to or search" onClose={onClose}>
      <input
        type="text"
        role="combobox"
        className={styles.input}
        aria-label="Search screens, actions, tasks and notes"
        aria-expanded={commands.length > 0}
        aria-controls={listId}
        aria-activedescendant={commands.length > 0 ? optionId(chosen) : undefined}
        aria-autocomplete="list"
        autoComplete="off"
        placeholder="Type a screen, an action or some words…"
        maxLength={200}
        data-autofocus
        value={text}
        onKeyDown={onKeyDown}
        onChange={(event) => {
          setChosenId(null);
          onText(event.target.value);
        }}
      />
      <div role="listbox" id={listId} aria-label="Results" className={styles.list}>
        {commands.map((command, index) => (
          <div key={command.id} role="presentation">
            {command.group !== commands[index - 1]?.group && (
              <p aria-hidden="true">{command.group}</p>
            )}
            {/* The keyboard is handled by the text box, which keeps the focus. */}
            <div
              role="option"
              id={optionId(index)}
              aria-selected={index === chosen}
              className={classNames(styles.option, index === chosen && styles.chosen)}
              onMouseMove={() => setChosenId(command.id)}
              onMouseDown={(event) => event.preventDefault()}
              onClick={() => run(command)}
            >
              <Icon name={command.icon} />
              <span>{command.label}</span>
              <span className="visually-hidden">, {command.group}</span>
            </div>
          </div>
        ))}
      </div>
      <p role="status" className={styles.hint}>
        {note ?? '↑ ↓ to choose · Enter to open · Esc to close'}
      </p>
    </Dialog>
  );
}

const SHORTCUTS: [string[], string][] = [
  [['Ctrl', 'K'], 'Go to any screen, or search'],
  [['/'], 'Move to the search box'],
  [['N'], 'New task, note or event, on its screen'],
  [['?'], 'Show this list'],
  [['Esc'], 'Close the top window'],
  [['↑', '↓'], 'Move in a list. Home, End, Page Up and Page Down work too'],
  [['←', '→', '↑', '↓'], 'Move by day or week in the calendar. Enter opens the day'],
  [['Tab'], 'Next control. Shift+Tab goes back'],
];

interface ShortcutHelpProps {
  /** Whether "/", "N" and "?" work. */
  hasSingleKeys: boolean;
  onSingleKeys: (isOn: boolean) => void;
  onClose: () => void;
}

export function ShortcutHelp({ hasSingleKeys, onSingleKeys, onClose }: ShortcutHelpProps) {
  return (
    <Dialog title="Keyboard shortcuts" onClose={onClose}>
      <dl className={styles.keys}>
        {SHORTCUTS.map(([keys, meaning]) => (
          <div key={meaning}>
            <dt>
              {keys.map((key) => (
                <kbd key={key}>{key}</kbd>
              ))}
            </dt>
            <dd>{meaning}</dd>
          </div>
        ))}
      </dl>
      <label className={styles.single}>
        <input
          type="checkbox"
          checked={hasSingleKeys}
          onChange={(event) => onSingleKeys(event.target.checked)}
        />
        Use the single keys / N ?
      </label>
      <p className={styles.hint}>
        Turn them off if you control the computer with your voice. Ctrl+K always works.
      </p>
    </Dialog>
  );
}
