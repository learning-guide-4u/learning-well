import { Icon } from '@/components/atoms/Icon/Icon';
import { Select } from '@/components/atoms/Select/Select';
import styles from './Pagination.module.scss';

export const PAGE_SIZES = [20, 50, 100];

interface PaginationProps {
  total: number;
  /** Counted from 1. */
  page: number;
  size: number;
  onPage: (page: number) => void;
  onSize: (size: number) => void;
}

export function Pagination({ total, page, size, onPage, onSize }: PaginationProps) {
  const last = Math.max(1, Math.ceil(total / size));
  const pages = [1, page - 1, page, page + 1, last].filter(
    (number, index, all) => number >= 1 && number <= last && all.indexOf(number) === index,
  );
  return (
    <div className={styles.bar}>
      <p role="status">
        {(page - 1) * size + 1}–{Math.min(page * size, total)} of {total}
      </p>
      <Select
        aria-label="Rows per page"
        value={size}
        options={PAGE_SIZES.map((value) => ({ value: String(value), label: `${value} per page` }))}
        onChange={(event) => onSize(Number(event.target.value))}
      />
      <nav aria-label="Pages">
        <button
          type="button"
          aria-label="Previous page"
          disabled={page <= 1}
          onClick={() => onPage(page - 1)}
        >
          <Icon name="chevron-left" />
        </button>
        {pages.map((number, index) => (
          <span key={number}>
            {number - (pages[index - 1] ?? number) > 1 && '… '}
            <button
              type="button"
              aria-label={`Page ${number}`}
              aria-current={number === page ? 'page' : undefined}
              onClick={() => onPage(number)}
            >
              {number}
            </button>
          </span>
        ))}
        <button
          type="button"
          aria-label="Next page"
          disabled={page >= last}
          onClick={() => onPage(page + 1)}
        >
          <Icon name="chevron-right" />
        </button>
      </nav>
    </div>
  );
}
