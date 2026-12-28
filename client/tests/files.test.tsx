import { screen, waitFor, within } from '@testing-library/react';
import axe from 'axe-core';
import { http, HttpResponse } from 'msw';
import { beforeEach, describe, expect, test } from 'vitest';
import type { AllowedFolder, FileEntry } from '@/types/api';
import { fileName, plainLines, showSize, stepsOf } from '@/utils/files';
import { BACKEND, errorAnswer, HEALTH_URL, server } from './server';
import { renderSignedIn } from './signedIn';

const ALPHA = 'D:\\Work\\Alpha';
const PICTURES = 'C:\\Users\\Meera\\Pictures';
const FOLDERS = `${BACKEND}/api/v1/folders`;
const TEXT = `${BACKEND}/api/v1/files/text`;
const at = (path: string, file?: string) =>
  `/files?${new URLSearchParams(file ? { path, file } : { path })}`;

let folders: AllowedFolder[];
let files: Map<string, string>;
let sent: { path: string; base_version?: string | null; text?: string; can_write?: boolean }[];

const makeFolder = (path: string, can_write = true): AllowedFolder => {
  return {
    id: path.replace(/\W/g, '-'),
    path,
    can_write,
    added_at: '2026-01-12T09:00:00Z',
    is_there: true,
  };
};
const rootOf = (path: string) => folders.find((folder) => path.startsWith(folder.path));
const outside = () => errorAnswer(403, 'outside_folders', 'This is outside. Nothing was opened.');

function entry(path: string, kind: FileEntry['kind']): FileEntry {
  const size = kind === 'file' ? 6144 : null;
  const changed_at = kind === 'blocked' ? null : '2026-03-03T09:10:00Z';
  return { name: fileName(path), path, kind, size, changed_at, is_hidden: false };
}

/** A stand-in for the folders and files. The version of a file is its text. */
beforeEach(() => {
  folders = [makeFolder(ALPHA), makeFolder('D:\\Private', false)];
  files = new Map([[`${ALPHA}\\Risks.md`, 'One\r\nTwo']]);
  sent = [];
  server.use(
    http.get(FOLDERS, () => HttpResponse.json({ folders })),
    http.post(FOLDERS, async ({ request }) => {
      const body = (await request.json()) as { path: string; can_write: boolean };
      sent.push(body);
      const path = body.path.replaceAll('"', '');
      if (path === 'D:\\Nowhere') {
        const fields = [{ field: 'path', message: 'There is no such folder.' }];
        const error = {
          code: 'invalid_input',
          message: 'Nothing was saved.',
          fields,
          run_id: null,
        };
        return HttpResponse.json({ error }, { status: 422 });
      }
      folders = [
        ...folders.filter((folder) => folder.path !== path),
        makeFolder(path, body.can_write),
      ];
      return HttpResponse.json(folders.at(-1));
    }),
    http.delete(`${FOLDERS}/:id`, ({ params }) => {
      folders = folders.filter(({ id }) => id !== params.id);
      return new HttpResponse(null, { status: 204 });
    }),
    http.get(`${BACKEND}/api/v1/files`, ({ request }) => {
      const path = new URL(request.url).searchParams.get('path') ?? '';
      const root = rootOf(path);
      if (!root) return outside();
      const entries =
        path === ALPHA
          ? [
              entry(`${ALPHA}\\Reports`, 'folder'),
              ...[...files.keys()].map((file) => entry(file, 'file')),
              entry(`${ALPHA}\\way-out`, 'blocked'),
            ]
          : path.endsWith('Many')
            ? Array.from({ length: 45 }, (_, n) => entry(`${path}\\f${n + 1}.txt`, 'file'))
            : [];
      const { path: top, can_write } = root;
      return HttpResponse.json({ path, root: top, can_write, entries, is_cut: false });
    }),
    http.get(TEXT, ({ request }) => {
      const path = new URL(request.url).searchParams.get('path') ?? '';
      const root = rootOf(path);
      if (!root) return outside();
      const text = files.get(path);
      if (text === undefined) return errorAnswer(400, 'refused', 'Lumi can only show text files.');
      return HttpResponse.json({ path, text, version: text, can_write: root.can_write });
    }),
    http.put(TEXT, async ({ request }) => {
      const body = (await request.json()) as { path: string; text: string; base_version: string };
      sent.push(body);
      if (files.get(body.path) !== body.base_version) {
        return errorAnswer(409, 'changed_elsewhere', 'This file was changed by another program.');
      }
      files.set(body.path, body.text);
      return HttpResponse.json({ ...body, version: body.text, can_write: true });
    }),
  );
});

describe('paths and sizes', () => {
  test('the steps end at the allowed folder', () => {
    expect(stepsOf(ALPHA, `${ALPHA}\\Reports\\May`).map(({ name }) => name)).toEqual([
      ALPHA,
      'Reports',
      'May',
    ]);
    expect(stepsOf(ALPHA, `${ALPHA}\\Reports`).at(-1)?.path).toBe(`${ALPHA}\\Reports`);
    expect(stepsOf('/home/me', '/home/me/a').at(-1)).toEqual({ name: 'a', path: '/home/me/a' });
    expect(stepsOf(ALPHA, ALPHA)).toHaveLength(1);
  });

  test.each([
    [0, '0 bytes'],
    [1, '1 byte'],
    [1023, '1023 bytes'],
    [1024, '1 KB'],
    [86_016, '84 KB'],
    [1_048_575, '1 MB'],
    [1_572_864, '1.5 MB'],
  ])('%i bytes are shown as %s', (bytes, shown) => {
    expect(showSize(bytes)).toBe(shown);
  });

  test('all line ends become the same', () => {
    expect(plainLines('a\r\nb\rc\n')).toBe('a\nb\nc\n');
  });
});

describe('folders', () => {
  test('without a folder, the screen says what to do', async () => {
    folders = [];
    const { user, container } = renderSignedIn('/files');
    expect(await screen.findByText('No folder allowed yet')).toBeVisible();
    await user.click(screen.getByRole('button', { name: 'Add folder' }));
    const dialog = screen.getByRole('dialog', { name: 'Add a folder' });
    await user.click(within(dialog).getByRole('button', { name: 'Allow folder' }));
    expect(within(dialog).getByText('Enter the path of a folder.')).toBeVisible();
    const box = within(dialog).getByRole('textbox', { name: /Path of the folder/ });
    await user.type(box, 'D:\\Nowhere');
    await user.click(within(dialog).getByRole('button', { name: 'Allow folder' }));
    expect(await within(dialog).findByText('There is no such folder.')).toBeVisible();
    await user.clear(box);
    await user.type(box, `"${ALPHA}"`); // Windows adds the quotes.
    await user.click(within(dialog).getByRole('button', { name: 'Allow folder' }));

    // Reading only is the start, and the new folder opens at once.
    expect(await screen.findByRole('link', { name: 'Reports' })).toBeVisible();
    expect(sent.at(-1)).toMatchObject({ can_write: false });
    expect(screen.getByText('Allowed, read only')).toBeVisible();
    expect((await axe.run(container)).violations).toEqual([]);
  });

  test('what Lumi may do in a folder can change', async () => {
    const { user } = renderSignedIn('/files');
    await user.click(
      await screen.findByRole('button', { name: 'Change what Lumi may do in D:\\Private' }),
    );
    await user.click(screen.getByRole('radio', { name: 'Read and write' }));
    await user.click(screen.getByRole('button', { name: 'Save' }));
    expect(await screen.findByText('Lumi may read and write in “Private”')).toBeVisible();
    expect(sent).toEqual([{ path: 'D:\\Private', can_write: true }]);
  });

  test('a removed folder closes, and Undo allows it again', async () => {
    const { user } = renderSignedIn(at(`${ALPHA}\\Reports`));
    await user.click(await screen.findByRole('button', { name: `Remove ${ALPHA} from the list` }));
    expect(await screen.findByText('Lumi can no longer use “Alpha”')).toBeVisible();
    expect(screen.getByRole('heading', { name: 'Folders Lumi may use' })).toHaveFocus();
    await waitFor(() => expect(screen.queryByRole('link', { name: ALPHA })).toBeNull());
    expect(screen.queryByText(/outside the folders/)).toBeNull();
    await user.click(screen.getByRole('button', { name: 'Undo' }));
    expect(await screen.findByRole('link', { name: ALPHA })).toBeVisible();
    expect(sent).toEqual([{ path: ALPHA, can_write: true }]);
  });
});

describe('browsing', () => {
  test('the user goes into a folder and back, but never above it', async () => {
    const { user } = renderSignedIn('/files');
    const table = await screen.findByRole('table');
    expect(within(table).getByRole('row', { name: /Risks\.md.*6 KB/ })).toBeVisible();
    expect(within(table).getByText('Blocked link')).toBeVisible();
    expect(within(table).queryByRole('link', { name: /way-out/ })).toBeNull();

    await user.click(within(table).getByRole('link', { name: 'Reports' }));
    expect(await screen.findByText('This folder is empty.')).toBeVisible();
    expect(screen.getByRole('region', { name: 'Content of Reports' })).toHaveFocus();
    const steps = screen.getByRole('navigation', { name: 'Folder path' });
    expect(within(steps).getAllByRole('link')).toHaveLength(1);
    await user.click(within(steps).getByRole('link', { name: ALPHA }));
    expect(await screen.findByRole('link', { name: 'Risks.md' })).toBeVisible();
  });

  test('a folder outside is blocked, and can be added', async () => {
    const { user, container } = renderSignedIn('/files');
    const box = await screen.findByRole('textbox', { name: 'Go to a folder' });
    await screen.findByRole('table');
    await user.clear(box);
    await user.type(box, `${PICTURES}{Enter}`);
    const notice = await screen.findByRole('alert');
    expect(notice).toHaveTextContent('That folder is outside the folders you allowed.');
    expect(notice).toHaveTextContent(`Opening ${PICTURES} was blocked.`);
    expect(screen.queryByRole('table')).toBeNull(); // Nothing of the last folder stays.
    expect((await axe.run(container)).violations).toEqual([]);

    await user.click(screen.getByRole('button', { name: 'Add this folder' }));
    expect(screen.getByRole('textbox', { name: /Path of the folder/ })).toHaveValue(PICTURES);
    await user.click(screen.getByRole('button', { name: 'Allow folder' }));
    expect(await screen.findByText('This folder is empty.')).toBeVisible();
    expect(screen.queryByRole('alert')).toBeNull();
  });

  test('a long folder has pages', async () => {
    const { user } = renderSignedIn(at(`${ALPHA}\\Many`));
    expect(await screen.findByRole('link', { name: 'f20.txt' })).toBeVisible();
    expect(screen.queryByRole('link', { name: 'f21.txt' })).toBeNull();
    await user.click(screen.getByRole('button', { name: 'Page 3' }));
    expect(screen.getAllByRole('row')).toHaveLength(6);
  });

  test('without the backend, nothing can be changed', async () => {
    server.use(http.get(HEALTH_URL, () => HttpResponse.error()));
    renderSignedIn('/files');
    expect(await screen.findByText(/This is what Lumi last saw/)).toBeVisible();
    expect(screen.getByRole('button', { name: 'Add folder' })).toBeDisabled();
  });
});

describe('a text file', () => {
  const RISKS = `${ALPHA}\\Risks.md`;

  test('is opened, changed and saved', async () => {
    const { user, container } = renderSignedIn('/files');
    await user.click(await screen.findByRole('link', { name: 'Risks.md' }));
    const box = await screen.findByRole('textbox', { name: 'Text of Risks.md' });
    expect(box).toHaveValue('One\nTwo');
    expect(screen.getByRole('button', { name: 'Save' })).toBeDisabled();
    expect((await axe.run(container)).violations).toEqual([]);
    await user.type(box, '\nThree');
    await user.click(screen.getByRole('button', { name: 'Save' }));
    expect(await screen.findByText('“Risks.md” is saved')).toBeVisible();
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull());
    expect(files.get(RISKS)).toBe('One\nTwo\nThree');
  });

  test('that another program changed is not overwritten', async () => {
    const { user } = renderSignedIn(at(ALPHA, RISKS));
    const box = await screen.findByRole('textbox', { name: 'Text of Risks.md' });
    await user.type(box, '!');
    files.set(RISKS, 'Theirs');
    await user.click(screen.getByRole('button', { name: 'Save' }));
    expect(await screen.findByText(/changed by another program/)).toBeVisible();
    expect(files.get(RISKS)).toBe('Theirs');
    await user.click(screen.getByRole('button', { name: 'Take the other version' }));
    await waitFor(() => expect(box).toHaveValue('Theirs'));
    expect(box).toHaveFocus();

    await user.type(box, '?');
    files.set(RISKS, 'Theirs again');
    await user.click(screen.getByRole('button', { name: 'Save' }));
    await user.click(await screen.findByRole('button', { name: 'Save mine instead' }));
    await waitFor(() => expect(files.get(RISKS)).toBe('Theirs?'));
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull());
  });

  test('keeps unsaved text until the user cancels', async () => {
    const { user } = renderSignedIn(at(ALPHA, RISKS));
    await user.type(await screen.findByRole('textbox', { name: 'Text of Risks.md' }), '!');
    await user.click(screen.getByRole('button', { name: 'Close' }));
    await user.click(await screen.findByRole('link', { name: 'Risks.md' }));
    expect(await screen.findByText(/Your unsaved changes are back/)).toBeVisible();
    await user.click(screen.getByRole('button', { name: 'Cancel' }));
    await user.click(screen.getByRole('link', { name: 'Risks.md' }));
    expect(await screen.findByDisplayValue(/Two$/)).toBeVisible();
  });

  test('in a read-only folder cannot be changed, and other files say why not', async () => {
    files.set('D:\\Private\\a.txt', 'Hello');
    const first = renderSignedIn(at('D:\\Private', 'D:\\Private\\a.txt'));
    expect(await screen.findByRole('textbox', { name: 'Text of a.txt' })).toHaveAttribute(
      'readonly',
    );
    expect(screen.queryByRole('button', { name: 'Save' })).toBeNull();
    first.unmount();
    renderSignedIn(at(ALPHA, `${ALPHA}\\plan.docx`));
    expect(await screen.findByText('Lumi can only show text files.')).toBeVisible();
  });
});
