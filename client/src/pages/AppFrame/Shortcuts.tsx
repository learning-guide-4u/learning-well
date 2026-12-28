import { useEffect, useState } from 'react';
import { useNavigate } from 'react-router';
import { useGetNotesQuery, useGetTasksQuery } from '@/api/lumiApi';
import { Marked } from '@/components/atoms/Marked';
import {
  CommandPalette,
  ShortcutHelp,
  type Command,
} from '@/components/organisms/CommandPalette/CommandPalette';
import type { NavItem } from '@/components/organisms/NavRail/NavRail';
import { useSettled } from '@/hooks/useBrowser';
import { useNewNote } from '@/hooks/useRecords';

export type OpenWindow = 'palette' | 'help' | null;

const SINGLE_KEYS = 'lumi.single-keys';
const FOUND = { limit: 5, sort: 'best' } as const;

interface ShortcutsProps {
  screens: NavItem[];
  open: OpenWindow;
  onOpen: (open: OpenWindow) => void;
}

/** Listens for the shortcuts, and shows the quick menu or the list of shortcuts. */
export function Shortcuts({ screens, open, onOpen }: ShortcutsProps) {
  const [hasSingleKeys, setHasSingleKeys] = useState(
    () => localStorage.getItem(SINGLE_KEYS) !== 'off',
  );

  useEffect(() => {
    function onKeyDown(event: KeyboardEvent) {
      const key = event.key.toLowerCase();
      const isPalette = (event.ctrlKey || event.metaKey) && !event.altKey && key === 'k';
      if (isPalette) event.preventDefault(); // Otherwise the browser opens its own search.
      // An open window waits for an answer, so nothing may cover it.
      if (event.repeat || document.querySelector('dialog[data-modal]')) return;
      if (isPalette) {
        onOpen('palette');
        return;
      }
      if (!hasSingleKeys || event.defaultPrevented || event.ctrlKey || event.metaKey) return;
      if (event.altKey || isTyping(event.target)) return;
      if (key === '?') onOpen('help');
      else if (key === '/') {
        const search = document.querySelector<HTMLInputElement>('#content input[type="search"]');
        // On a narrow screen, an open note hides the search box.
        if (search && (search.checkVisibility?.() ?? true)) {
          search.focus();
          search.select();
        } else onOpen('palette');
      } else if (key === 'n') {
        document.querySelector<HTMLButtonElement>('#content [data-shortcut="n"]')?.click();
      } else return;
      event.preventDefault(); // The key must not appear in the box that now has the focus.
    }
    addEventListener('keydown', onKeyDown);
    return () => removeEventListener('keydown', onKeyDown);
  }, [hasSingleKeys, onOpen]);

  if (open === 'help') {
    return (
      <ShortcutHelp
        hasSingleKeys={hasSingleKeys}
        onSingleKeys={(isOn) => {
          setHasSingleKeys(isOn);
          localStorage.setItem(SINGLE_KEYS, isOn ? 'on' : 'off');
        }}
        onClose={() => onOpen(null)}
      />
    );
  }
  return open && <QuickMenu screens={screens} onOpen={onOpen} />;
}

function isTyping(target: EventTarget | null) {
  if (!(target instanceof HTMLElement)) return false;
  return target.matches('input:not([type="checkbox"], [type="radio"]), textarea, select');
}

function QuickMenu({ screens, onOpen }: Omit<ShortcutsProps, 'open'>) {
  const navigate = useNavigate();
  const { create } = useNewNote();
  const [text, setText] = useState('');
  const words = text.trim();
  const settled = useSettled(words);
  const skip = settled === '';
  const tasks = useGetTasksQuery({ q: settled, ...FOUND }, { skip });
  const notes = useGetNotesQuery({ q: settled, ...FOUND }, { skip });
  const isCurrent = words !== '' && words === settled;

  const go = (path: string) => () => void navigate(path);
  const fixed = [
    ...screens.map(({ path, label, icon }) => ({ group: 'Screens', icon, label, run: go(path) })),
    { group: 'Actions', icon: 'plus', label: 'New task', run: go('/tasks?task=new') },
    { group: 'Actions', icon: 'plus', label: 'New event', run: go('/calendar?event=new') },
    {
      group: 'Actions',
      icon: 'plus',
      label: 'New note',
      run: () => void create().then((id) => id && navigate(`/notes?note=${id}`)),
    },
    {
      group: 'Actions',
      icon: 'keyboard',
      label: 'Keyboard shortcuts',
      run: () => onOpen('help'),
    },
  ].filter(({ label }) => label.toLowerCase().includes(words.toLowerCase()));

  const commands: Command[] = fixed.map((command) => ({ ...command, id: command.label }));
  if (isCurrent) {
    for (const { record, title } of tasks.currentData?.items ?? []) {
      const run = go(`/tasks?task=${record.id}`);
      const label = <Marked parts={title} />;
      commands.push({ id: record.id, group: 'Tasks', icon: 'list-checks', label, run });
    }
    for (const { record, title } of notes.currentData?.items ?? []) {
      const run = go(`/notes?note=${record.id}`);
      const label = record.title ? <Marked parts={title} /> : 'Untitled note';
      commands.push({ id: record.id, group: 'Notes', icon: 'sticky-note', label, run });
    }
  }

  let note: string | undefined;
  if (tasks.isError || notes.isError) note = 'Tasks and notes could not be searched.';
  else if (words && (!isCurrent || tasks.isFetching || notes.isFetching)) note = 'Searching…';
  else if (commands.length === 0) note = `No matches for “${words}”`;

  return (
    <CommandPalette
      text={text}
      note={note}
      commands={commands}
      onText={setText}
      onClose={() => onOpen(null)}
    />
  );
}
