import { classNames } from '@/utils/classNames';
import styles from './Icon.module.scss';

/** Every file in the icons folder, by file name. Included at build time, never downloaded. */
const files = import.meta.glob<string>('/src/assets/icons/*.svg', {
  query: '?raw',
  import: 'default',
  eager: true,
});

interface IconProps {
  /** The file name without .svg */
  name: string;
  size?: number;
  spin?: boolean;
}

/** A decorative icon in the colour of the text around it. Always put words beside it. */
export function Icon({ name, size = 16, spin = false }: IconProps) {
  const svg = files[`/src/assets/icons/${name}.svg`];
  if (!svg) throw new Error(`There is no icon named ${name}`);
  return (
    <span
      className={classNames(styles.icon, spin && styles.spin)}
      style={{ width: size, height: size }}
      aria-hidden="true"
      // Safe because the content is one of our own files, never user or model text.
      dangerouslySetInnerHTML={{ __html: svg }}
    />
  );
}
