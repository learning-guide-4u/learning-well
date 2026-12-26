const time = new Intl.DateTimeFormat(undefined, { timeStyle: 'short' });

/** The time of day in the user's own style, such as 9:14 pm. */
export function formatTime(milliseconds: number): string {
  return time.format(milliseconds);
}
