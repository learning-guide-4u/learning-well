import type { TextPart } from '@/types/api';

/** Text with the matches of a search marked. The parts are plain text, never HTML. */
export function Marked({ parts }: { parts: TextPart[] }) {
  return parts.map(({ text, is_match: isMatch }, index) =>
    isMatch ? <mark key={index}>{text}</mark> : text,
  );
}
