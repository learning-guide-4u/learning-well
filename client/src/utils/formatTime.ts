const time = new Intl.DateTimeFormat(undefined, { timeStyle: 'short' });

/** The time of day in the user's own style, such as 9:14 pm. In another zone if one is given. */
export function formatTime(milliseconds: number, zone?: string): string {
  if (!zone) return time.format(milliseconds);
  return new Intl.DateTimeFormat(undefined, { timeStyle: 'short', timeZone: zone }).format(
    milliseconds,
  );
}
