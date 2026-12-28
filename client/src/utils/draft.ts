/**
 * Unsaved text, kept in this browser tab until it is saved or discarded. It survives closing the
 * form, a reload and a session that ends.
 */
const key = (name: string) => `lumi.draft.${name}`;

export function loadDraft<T>(name: string): T | null {
  try {
    return JSON.parse(sessionStorage.getItem(key(name)) ?? 'null') as T | null;
  } catch {
    return null;
  }
}

export function saveDraft(name: string, draft: unknown): void {
  try {
    sessionStorage.setItem(key(name), JSON.stringify(draft));
  } catch {
    // The storage is full. The text is still in the form.
  }
}

export function clearDraft(name: string): void {
  sessionStorage.removeItem(key(name));
}
