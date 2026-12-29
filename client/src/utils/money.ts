/** An amount in short, such as "$0.42" or "$0.004". Small amounts get a third place. */
export function showUsd(usd: string): string {
  const amount = Number(usd);
  if (amount > 0 && amount < 0.001) return '<$0.001';
  return `$${amount.toFixed(amount > 0 && amount < 0.1 ? 3 : 2)}`;
}

/** Every digit, for places where the parts must add up to the sum. */
export const exactUsd = (usd: string): string => `$${usd}`;

const count = new Intl.NumberFormat();
export const showCount = (number: number): string => count.format(number);

const short = new Intl.NumberFormat('en', { notation: 'compact', maximumFractionDigits: 2 });
/** A size such as 200K or 1M. */
export const showSize = (tokens: number): string => short.format(tokens);

/** The name without its provider. */
export const modelName = (id: string): string => id.slice(id.indexOf('/') + 1);

export const showSeconds = (ms: number): string => `${(ms / 1000).toFixed(1)} s`;
