import type { CostReport, Range, Verdict } from '@/types/monitoring';

/** An amount for reading, such as "$61", "$19.60" or "$0.004". */
export function usd(amount: number): string {
  if (amount >= 100 || Number.isInteger(amount))
    return `$${Math.round(amount).toLocaleString('en')}`;
  if (amount > 0 && amount < 0.001) return '<$0.001';
  return `$${amount.toFixed(amount > 0 && amount < 0.1 ? 3 : 2)}`;
}

export const showRange = ({ low, high }: Range): string => `${usd(low)} to ${usd(high)}`;

/** In how many of ten futures the budget is enough. Only a certain result is called certain. */
export function inTen(totals: number[], budget: number): string {
  const share = totals.filter((total) => total <= budget).length / totals.length;
  if (share === 1) return 'all';
  if (share === 0) return 'none of the';
  if (share < 0.05) return 'fewer than 1 of 10';
  if (share > 0.95) return 'more than 9 of 10';
  return `${Math.round(10 * share)} of 10`;
}

/** How much more than the budget the month will probably cost, and how early it is reached. */
export function overspend({
  end,
  budget,
  course,
}: CostReport): { usd: number; early: number } | null {
  if (!budget || !end || end.middle <= budget) return null;
  const day = course.findIndex(({ sum }) => sum.middle > budget);
  return { usd: end.middle - budget, early: day < 0 ? 0 : course.length - 1 - day };
}

/** Whole dollars, as in the settings, up to twice the likely amount. */
export const sliderTop = ({ budget, end, so_far: soFar }: CostReport): number =>
  Math.ceil(Math.max(2 * budget, 2 * (end?.high ?? soFar), 10));

/** What a comparison proves, in words. */
export const VERDICTS: Record<Verdict, ['success' | 'error' | 'neutral' | 'warning', string]> = {
  better: ['success', 'Better'],
  worse: ['error', 'Worse'],
  same: ['neutral', 'No worse'],
  unsure: ['warning', 'Not proven'],
};
