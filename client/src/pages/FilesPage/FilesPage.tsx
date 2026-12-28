import { startTransition, useState, type SyntheticEvent } from 'react';
import { useNavigate, useSearchParams } from 'react-router';
import {
  useAllowFolderMutation,
  useGetFilesQuery,
  useGetFoldersQuery,
  useGetTextQuery,
  useRemoveFolderMutation,
  useWriteTextMutation,
} from '@/api/lumiApi';
import errorImage from '@/assets/illustrations/ill-error.svg';
import noFolder from '@/assets/illustrations/ill-no-folder.svg';
import { Button } from '@/components/atoms/Button/Button';
import { FormField } from '@/components/molecules/FormField/FormField';
import { ListNotice, ListSkeleton, ListState } from '@/components/molecules/ListState/ListState';
import { Notice } from '@/components/molecules/Notice/Notice';
import { AllowedFolders, FolderDialog } from '@/components/organisms/AllowedFolders/AllowedFolders';
import { FileBrowser } from '@/components/organisms/FileBrowser/FileBrowser';
import { FileDialog } from '@/components/organisms/FileBrowser/FileDialog';
import { useToast } from '@/components/organisms/Toaster/Toaster';
import { useSkeleton } from '@/hooks/useSkeleton';
import { selectConnectionStatus } from '@/store/connectionSlice';
import { useAppSelector } from '@/store/store';
import type { AllowedFolder } from '@/types/api';
import { fileName } from '@/utils/files';
import { saveWithRetry, toFailure } from '@/utils/saveWithRetry';
import styles from './FilesPage.module.scss';

/** Other programs change files too, so the screen looks again whenever the user comes back. */
const FRESH = { refetchOnFocus: true, refetchOnMountOrArgChange: true };

const linkTo = (path: string, file?: string) =>
  `/files?${new URLSearchParams(file ? { path, file } : { path })}`;

/** The folders that the user allows, and what is in them. */
export default function FilesPage() {
  const isOffline = useAppSelector(selectConnectionStatus) === 'unreachable';
  const navigate = useNavigate();
  const toast = useToast();
  const [address] = useSearchParams();
  const asked = address.get('path');
  const file = address.get('file');
  const folders = useGetFoldersQuery(undefined, FRESH);
  const showSkeleton = useSkeleton(folders.isLoading);
  const [allowFolder] = useAllowFolderMutation();
  const [removeFolder] = useRemoveFolderMutation();
  const [form, setForm] = useState<{ path: string; folder: AllowedFolder | null } | null>(null);

  /** The open folder while an allowed one is removed. It is no surprise if it closes. */
  const [closing, setClosing] = useState<string | null>(null);

  if (showSkeleton) return <ListSkeleton label="Loading your folders…" />;
  if (!folders.data) {
    if (!folders.error) return null;
    return (
      <ListState
        isProblem
        image={errorImage}
        title="Could not load your folders"
        action={
          <Button variant="secondary" icon="refresh-cw" onClick={() => void folders.refetch()}>
            Try again
          </Button>
        }
      >
        {toFailure(folders.error).title} {toFailure(folders.error).message}
      </ListState>
    );
  }

  const path = asked || folders.data.find((folder) => folder.is_there)?.path;
  const add = (wanted = '') => setForm({ path: wanted, folder: null });

  async function allow(wanted: string, canWrite: boolean, isNew: boolean) {
    const result = await saveWithRetry(() => allowFolder({ path: wanted, can_write: canWrite }));
    if ('failure' in result) return result.failure;
    const right = canWrite ? 'read and write in' : 'read';
    toast({ text: `Lumi may ${right} “${fileName(result.data.path)}”` });
    if (isNew) void navigate(linkTo(result.data.path));
    return null;
  }

  async function remove(folder: AllowedFolder) {
    setClosing(asked);
    const result = await saveWithRetry(() => removeFolder(folder.id));
    if ('failure' in result) {
      setClosing(null);
      toast({ tone: 'error', text: `Not removed. ${result.failure.title}` });
      return false;
    }
    // The open folder may be out of reach now. The page changes in the background, and until then
    // there must be no warning about it.
    startTransition(() => {
      if (asked) void navigate('/files');
      setClosing(null);
    });
    toast({
      text: `Lumi can no longer use “${fileName(folder.path)}”`,
      action: folder.is_there
        ? {
            label: 'Undo',
            onClick: () => {
              void allow(folder.path, folder.can_write, false).then((failure) => {
                if (failure) toast({ tone: 'error', text: `Not added. ${failure.title}` });
              });
            },
          }
        : undefined,
    });
    return true;
  }

  return (
    <div className={styles.page}>
      <p>Browse only what you have allowed</p>
      {isOffline && (
        <ListNotice icon="wifi-off">
          The backend cannot be reached. This is what Lumi last saw.
        </ListNotice>
      )}
      <AllowedFolders
        folders={folders.data}
        openPath={path}
        canSave={!isOffline}
        linkTo={linkTo}
        onAdd={() => add()}
        onChange={(folder) => setForm({ path: folder.path, folder })}
        onRemove={remove}
      />
      {path ? (
        <Content
          path={path}
          isSettled={asked ? asked !== closing : !folders.isFetching}
          onAdd={isOffline ? undefined : add}
        />
      ) : (
        folders.data.length === 0 && (
          <ListState image={noFolder} title="No folder allowed yet">
            Lumi cannot see any file on this computer until you choose “Add folder”. You can take a
            folder off the list at any time.
          </ListState>
        )
      )}
      {form && (
        <FolderDialog
          {...form}
          canSave={!isOffline}
          onSave={async (wanted, canWrite) => {
            const failure = await allow(wanted, canWrite, !form.folder);
            if (!failure) setForm(null);
            return failure;
          }}
          onClose={() => setForm(null)}
        />
      )}
      {file && (
        <OpenFile
          key={file}
          path={file}
          canSave={!isOffline}
          onClose={() => void navigate(path ? linkTo(path) : '/files')}
        />
      )}
    </div>
  );
}

interface ContentProps {
  path: string;
  /** False while another folder may be shown instead, for example after one was removed. */
  isSettled: boolean;
  onAdd: ((path: string) => void) | undefined;
}

/** The content of one folder, or why it cannot be opened. */
function Content({ path, isSettled, onAdd }: ContentProps) {
  const navigate = useNavigate();
  const { data, currentData, error, refetch } = useGetFilesQuery(path, FRESH);
  const failure = error && isSettled ? toFailure(error) : null;
  // Until the next folder is there, the last one stays, so that nothing flickers.
  const listing = currentData ?? (error ? undefined : data);

  function open(event: SyntheticEvent<HTMLFormElement>) {
    event.preventDefault();
    const wanted = String(new FormData(event.currentTarget).get('path')).trim();
    if (wanted) void navigate(linkTo(wanted));
  }

  return (
    <div className={styles.content}>
      <form className={styles.open} onSubmit={open}>
        <FormField
          key={path}
          label="Go to a folder"
          name="path"
          isPath
          autoComplete="off"
          spellCheck={false}
          maxLength={4000}
          defaultValue={path}
        />
        <Button type="submit" variant="secondary">
          Open
        </Button>
      </form>
      {failure?.kind === 'outside' ? (
        <>
          <Notice
            tone="warning"
            icon="shield-alert"
            title="That folder is outside the folders you allowed."
          >
            Opening <span className={styles.path}>{path}</span> was blocked. Add it if you want Lumi
            to use it.
          </Notice>
          <Button variant="secondary" icon="plus" disabled={!onAdd} onClick={() => onAdd?.(path)}>
            Add this folder
          </Button>
        </>
      ) : (
        <>
          {failure && (
            <Notice tone="error" icon="circle-alert" title="This folder could not be opened.">
              {failure.message}
            </Notice>
          )}
          {failure && (
            <Button variant="secondary" icon="refresh-cw" onClick={() => void refetch()}>
              Try again
            </Button>
          )}
          {listing && failure?.kind !== 'refused' && (
            <FileBrowser listing={listing} linkTo={linkTo} />
          )}
        </>
      )}
    </div>
  );
}

interface OpenFileProps {
  path: string;
  canSave: boolean;
  onClose: () => void;
}

function OpenFile({ path, canSave, onClose }: OpenFileProps) {
  const toast = useToast();
  const { currentData, error, refetch } = useGetTextQuery(path);
  const [writeText] = useWriteTextMutation();
  return (
    <FileDialog
      path={path}
      file={currentData}
      failure={error ? toFailure(error) : null}
      canSave={canSave}
      onSave={async (text, version) => {
        const body = { path, text, base_version: version };
        const result = await saveWithRetry(() => writeText(body));
        if ('failure' in result) return result.failure;
        toast({ text: `“${fileName(path)}” is saved` });
        return null;
      }}
      onRead={() => saveWithRetry(refetch)}
      onClose={onClose}
    />
  );
}
