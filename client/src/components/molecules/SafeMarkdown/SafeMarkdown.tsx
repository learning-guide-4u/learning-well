import { createContext, Fragment, memo, useContext, useMemo, type ReactNode } from 'react';
import { classNames } from '@/utils/classNames';
import { readBlocks, readInline, type Block, type Inline } from '@/utils/markdown';
import styles from './SafeMarkdown.module.scss';

const DEEPEST = 6;
const HEADINGS = ['h2', 'h3', 'h4', 'h5', 'h6'] as const;

/** Shows the number of a source, such as [1]. Null if there is no such source. */
type ShowSource = (number: number) => ReactNode;

const Sources = createContext<ShowSource | null>(null);

interface SafeMarkdownProps {
  text: string;
  /** Shows a cursor at the end. */
  isWriting?: boolean;
  /** How many lists and quotes it is inside of. */
  depth?: number;
  /** Without it, numbers in brackets stay ordinary text. */
  showSource?: ShowSource;
}

/**
 * Shows text from a language model with its headings, lists, tables and code. React writes every word
 * as text, so HTML and scripts are only shown and never run.
 */
export function SafeMarkdown(props: SafeMarkdownProps) {
  const { text, isWriting = false, depth = 0, showSource } = props;
  const outer = useContext(Sources);
  const blocks = useMemo(() => readBlocks(text), [text]);
  // The largest heading of the text comes right below the title of the page.
  const levels = [
    ...new Set(blocks.flatMap((block) => (block.type === 'heading' ? [block.level] : []))),
  ].sort();
  return (
    <Sources value={showSource ?? outer}>
      <div className={classNames(styles.text, isWriting && styles.writing)}>
        {blocks.map((block, index) => (
          <OneBlock
            key={index}
            source={JSON.stringify(block)}
            rank={block.type === 'heading' ? levels.indexOf(block.level) : 0}
            depth={depth}
          />
        ))}
      </div>
    </Sources>
  );
}

/** While a reply grows, only its last block changes. The others are not drawn again. */
const OneBlock = memo(function OneBlock(props: { source: string; rank: number; depth: number }) {
  const { source, rank, depth } = props;
  const block = JSON.parse(source) as Block;
  // Text that a model has nested without end is shown as it is.
  const inside = (text: string): ReactNode =>
    depth < DEEPEST ? <SafeMarkdown text={text} depth={depth + 1} /> : <p>{text}</p>;

  if (block.type === 'heading') {
    const Heading = HEADINGS[Math.min(rank, HEADINGS.length - 1)] ?? 'h6';
    return <Heading>{show(readInline(block.text))}</Heading>;
  }
  if (block.type === 'paragraph') return <p>{show(readInline(block.text))}</p>;
  if (block.type === 'rule') return <hr />;
  if (block.type === 'quote') return <blockquote>{inside(block.text)}</blockquote>;
  if (block.type === 'code') {
    return (
      <pre tabIndex={0} role="group" aria-label="Code">
        <code>{block.text}</code>
      </pre>
    );
  }
  if (block.type === 'list') {
    const items = block.items.map((item, index) => {
      const [, box, rest] = /^\[([ xX])\] ([\s\S]*)$/.exec(item) ?? [];
      const text = rest === undefined ? item : `${box === ' ' ? '☐' : '☑'} ${rest}`;
      // An item of one line needs no paragraph of its own.
      const isShort = !text.includes('\n');
      return <li key={index}>{isShort ? show(readInline(text)) : inside(text)}</li>;
    });
    return block.start === null ? <ul>{items}</ul> : <ol start={block.start}>{items}</ol>;
  }
  const side = (column: number) => (block.right[column] ? styles.right : undefined);
  return (
    <div className={styles.table} tabIndex={0} role="group" aria-label="Table">
      <table>
        <thead>
          <tr>
            {block.head.map((cell, column) => (
              <th key={column} scope="col" className={side(column)}>
                {show(readInline(cell))}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {block.rows.map((row, index) => (
            <tr key={index}>
              {row.map((cell, column) => (
                <td key={column} className={side(column)}>
                  {show(readInline(cell))}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
});

function show(items: Inline[]): ReactNode {
  return items.map((item, index) => {
    if (item.type === 'text') return <PlainText key={index} text={item.text} />;
    if (item.type === 'code') return <code key={index}>{item.text}</code>;
    if (item.type !== 'link') {
      const Mark = item.type;
      return <Mark key={index}>{show(item.children)}</Mark>;
    }
    const words = show(item.children);
    if (item.href === null) {
      return (
        <span key={index}>
          {words}{' '}
          <span className={styles.blocked}>
            <span aria-hidden="true">⊘ </span>link blocked
          </span>
        </span>
      );
    }
    const isHostShown = plain(item.children).includes(item.host);
    return (
      <span key={index}>
        <a href={item.href} target="_blank" rel="noopener noreferrer nofollow">
          {words}
          <span className="visually-hidden"> (opens in a new tab)</span>
        </a>
        {!isHostShown && <small> ({item.host})</small>}
      </span>
    );
  });
}

/** Text in which the number of each source can be opened. */
function PlainText({ text }: { text: string }) {
  const showSource = useContext(Sources);
  if (!showSource) return text;
  return text.split(/(\[\d{1,4}\])/).map((part, index) => {
    const shown = index % 2 === 1 ? showSource(Number(part.slice(1, -1))) : null;
    return <Fragment key={index}>{shown ?? part}</Fragment>;
  });
}

const plain = (items: Inline[]): string =>
  items.map((item) => ('text' in item ? item.text : plain(item.children))).join('');
