import { useEffect, useRef, useState } from 'react';
import { Link } from 'react-router';
import { Icon } from '@/components/atoms/Icon/Icon';
import { Pill } from '@/components/atoms/Pill/Pill';
import { PAGE_SIZES, Pagination } from '@/components/molecules/Pagination/Pagination';
import type { FileEntry, Listing } from '@/types/api';
import { formatDue } from '@/utils/dates';
import { showSize, stepsOf } from '@/utils/files';
import styles from './FileBrowser.module.scss';

interface FileBrowserProps {
  listing: Listing;
  linkTo: (path: string, file?: string) => string;
}

const ICONS = { folder: 'folder', file: 'file-text', blocked: 'folder-lock' };
const [SMALLEST = 20] = PAGE_SIZES;

/** What is in one folder. The steps above it end at the folder that the user allowed. */
export function FileBrowser({ listing, linkTo }: FileBrowserProps) {
  const { path, root, can_write: canWrite, entries, is_cut: isCut } = listing;
  const steps = stepsOf(root, path);
  const [size, setSize] = useState(SMALLEST);
  const [turned, setTurned] = useState({ path, page: 1 });
  const wanted = turned.path === path ? turned.page : 1; // Another folder starts on its first page.
  const page = Math.min(wanted, Math.max(1, Math.ceil(entries.length / size)));
  const box = useRef<HTMLElement>(null);

  const shown = useRef(path);

  useEffect(() => {
    if (shown.current === path) return;
    shown.current = path;
    // The link that opened this folder is gone, and the focus must not get lost with it.
    if (document.activeElement === document.body) box.current?.focus({ preventScroll: true });
  }, [path]);

  return (
    <section
      ref={box}
      tabIndex={-1}
      className={styles.browser}
      aria-label={`Content of ${steps.at(-1)?.name}`}
    >
      <div className={styles.bar}>
        <nav aria-label="Folder path">
          <ol>
            {steps.map((step, index) => (
              <li key={step.path}>
                {index === steps.length - 1 ? (
                  <span aria-current="page">{step.name}</span>
                ) : (
                  <Link to={linkTo(step.path)}>{step.name}</Link>
                )}
              </li>
            ))}
          </ol>
        </nav>
        <Pill tone="success" dot>
          {canWrite ? 'Allowed' : 'Allowed, read only'}
        </Pill>
      </div>
      {entries.length === 0 ? (
        <p>This folder is empty.</p>
      ) : (
        <div className={styles.table}>
          <table>
            <thead>
              <tr>
                <th scope="col">Name</th>
                <th scope="col">Size</th>
                <th scope="col">Modified</th>
              </tr>
            </thead>
            <tbody>
              {entries.slice((page - 1) * size, page * size).map((entry) => (
                <tr key={entry.path}>
                  <th scope="row">
                    <Name entry={entry} folder={path} linkTo={linkTo} />
                  </th>
                  <td>{entry.size === null ? '—' : showSize(entry.size)}</td>
                  <td>{entry.changed_at ? formatDue({ at: entry.changed_at, zone: '' }) : '—'}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {entries.length > SMALLEST && (
        <div className={styles.pages}>
          <Pagination
            total={entries.length}
            page={page}
            size={size}
            onPage={(next) => setTurned({ path, page: next })}
            onSize={(next) => {
              setSize(next);
              setTurned({ path, page: 1 });
            }}
          />
        </div>
      )}
      {isCut && (
        <p>This folder holds more than Lumi can show. These are {entries.length} of its entries.</p>
      )}
    </section>
  );
}

interface NameProps extends Pick<FileBrowserProps, 'linkTo'> {
  entry: FileEntry;
  folder: string;
}

function Name({ entry, folder, linkTo }: NameProps) {
  const { name, path, kind, is_hidden: isHidden } = entry;
  const content = (
    <>
      <Icon name={ICONS[kind]} />
      {kind === 'folder' ? <strong>{name}</strong> : <span>{name}</span>}
      {isHidden && <small>Hidden</small>}
    </>
  );
  if (kind === 'blocked') {
    return (
      <span className={styles.name}>
        {content}
        <Pill tone="warning">Blocked link</Pill>
      </span>
    );
  }
  return (
    <Link className={styles.name} to={kind === 'folder' ? linkTo(path) : linkTo(folder, path)}>
      {content}
    </Link>
  );
}
