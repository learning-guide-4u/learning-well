import { useState, type SyntheticEvent } from 'react';
import { Button } from '@/components/atoms/Button/Button';
import { TextInput } from '@/components/atoms/TextInput/TextInput';
import { Dialog } from '@/components/molecules/Dialog/Dialog';
import { Notice } from '@/components/molecules/Notice/Notice';
import type { Project } from '@/types/api';
import type { Failure } from '@/types/failure';
import styles from './ProjectsDialog.module.scss';

interface ProjectsDialogProps {
  projects: Project[];
  canSave: boolean;
  /** Without a project, a new one is created. Each returns what went wrong, or null. */
  onSave: (title: string, project?: Project) => Promise<Failure | null>;
  onDelete: (project: Project) => Promise<Failure | null>;
  countTasks: (project: Project) => Promise<number>;
  onClose: () => void;
}

/** A small window to add, rename and delete projects. */
export function ProjectsDialog(props: ProjectsDialogProps) {
  const { projects, canSave, onSave, onDelete, countTasks, onClose } = props;
  const [failure, setFailure] = useState<Failure | null>(null);
  const [toDelete, setToDelete] = useState<{ project: Project; tasks: number } | null>(null);

  async function save(event: SyntheticEvent<HTMLFormElement>, project?: Project) {
    event.preventDefault();
    const form = event.currentTarget;
    const title = String(new FormData(form).get('title')).trim();
    if (!title || title === project?.title) return;
    const problem = await onSave(title, project);
    setFailure(problem);
    if (!problem && !project) form.reset();
  }

  return (
    <Dialog title="Projects" onClose={onClose}>
      {failure && (
        <Notice tone="error" icon="circle-alert" title="Not saved.">
          {failure.title} {failure.message}
        </Notice>
      )}
      <ul className={styles.list}>
        {projects.map((project) => (
          <li key={project.id}>
            <form onSubmit={(event) => void save(event, project)}>
              <TextInput
                name="title"
                aria-label={`Name of ${project.title}`}
                defaultValue={project.title}
                maxLength={200}
                autoComplete="off"
              />
              <Button type="submit" variant="secondary" disabled={!canSave}>
                Rename
              </Button>
              <Button
                variant="ghost"
                icon="trash-2"
                aria-label={`Delete ${project.title}`}
                disabled={!canSave}
                onClick={() => {
                  void countTasks(project).then((tasks) => setToDelete({ project, tasks }));
                }}
              />
            </form>
          </li>
        ))}
        <li>
          <form onSubmit={(event) => void save(event)}>
            <TextInput
              name="title"
              aria-label="Name of the new project"
              placeholder="New project"
              maxLength={200}
              autoComplete="off"
              data-autofocus
            />
            <Button type="submit" icon="plus" disabled={!canSave}>
              Add
            </Button>
          </form>
        </li>
      </ul>
      {toDelete && (
        <DeleteDialog
          title={toDelete.project.title}
          onCancel={() => setToDelete(null)}
          onDelete={async () => {
            setFailure(await onDelete(toDelete.project));
            setToDelete(null);
          }}
        >
          {toDelete.tasks > 0 &&
            `Its tasks (${toDelete.tasks}) are not deleted. They stay, without a project.`}
        </DeleteDialog>
      )}
    </Dialog>
  );
}

interface DeleteDialogProps {
  title: string;
  children?: React.ReactNode;
  onCancel: () => void;
  onDelete: () => Promise<void>;
}

/** Asks before something moves to the trash. It opens on the safe choice. */
export function DeleteDialog({ title, children, onCancel, onDelete }: DeleteDialogProps) {
  const [isDeleting, setIsDeleting] = useState(false);
  return (
    <Dialog title={`Delete “${title}”?`} onClose={onCancel}>
      <p>It moves to the trash. You can restore it until it is removed for good. {children}</p>
      <div className={styles.actions}>
        <Button variant="secondary" data-autofocus onClick={onCancel}>
          Cancel
        </Button>
        <Button
          variant="danger"
          loading={isDeleting}
          onClick={() => {
            setIsDeleting(true);
            void onDelete().finally(() => setIsDeleting(false));
          }}
        >
          Move to trash
        </Button>
      </div>
    </Dialog>
  );
}
