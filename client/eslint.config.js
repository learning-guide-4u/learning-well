import js from '@eslint/js';
import reactHooks from 'eslint-plugin-react-hooks';
import globals from 'globals';
import tseslint from 'typescript-eslint';

export default tseslint.config(
  { ignores: ['dist', 'coverage'] },
  js.configs.recommended,
  tseslint.configs.strict,
  reactHooks.configs.flat.recommended,
  { languageOptions: { globals: globals.browser } },
  { files: ['scripts/*.mjs'], languageOptions: { globals: globals.node } },
  {
    // Redux Toolkit uses "void" for a query without input.
    files: ['src/api/*Api.ts'],
    rules: { '@typescript-eslint/no-invalid-void-type': 'off' },
  },
);
