/** The last part of a path, such as "Reports" of "D:\Work\Reports". */
export const fileName = (path: string): string =>
  path.split(/[\\/]/).filter(Boolean).at(-1) ?? path;

/** The steps from the allowed folder to the open one. There is no step above the allowed folder. */
export function stepsOf(root: string, path: string): { name: string; path: string }[] {
  const steps = [{ name: root, path: root }];
  const separator = root.includes('\\') ? '\\' : '/';
  let current = root;
  for (const name of path.slice(root.length).split(separator).filter(Boolean)) {
    current += separator + name;
    steps.push({ name, path: current });
  }
  return steps;
}

const number = new Intl.NumberFormat(undefined, { maximumSignificantDigits: 3 });

/** A size as Windows shows it, where 1 KB is 1,024 bytes. */
export function showSize(bytes: number): string {
  const units = ['bytes', 'KB', 'MB', 'GB', 'TB'];
  let size = bytes;
  let unit = 0;
  // From 999.5 on, three digits would round up to 1,000 of the smaller unit.
  while (size >= (unit === 0 ? 1024 : 999.5) && unit < units.length - 1) {
    size /= 1024;
    unit += 1;
  }
  return `${unit === 0 ? size : number.format(size)} ${bytes === 1 ? 'byte' : units[unit]}`;
}

/** A text box writes every line end as \n. The backend keeps the kind that the file has. */
export const plainLines = (text: string): string => text.replace(/\r\n?/g, '\n');

/** The folder that a file is in. */
export const folderOf = (path: string): string => path.replace(/[\\/][^\\/]*$/, '');

const CAN_BE_SHOWN = /\.(txt|md|csv)$/i;

/** Leads to the file itself. A file that Lumi cannot show, such as a PDF, leads to its folder. */
export function linkToFile(path: string): string {
  const place = { path: folderOf(path) };
  return `/files?${new URLSearchParams(CAN_BE_SHOWN.test(path) ? { ...place, file: path } : place)}`;
}
