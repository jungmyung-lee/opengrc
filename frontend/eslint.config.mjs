import nextVitals from 'eslint-config-next/core-web-vitals';
import nextTypescript from 'eslint-config-next/typescript';

const config = [
  { ignores: ['.next/**', '.next-dev/**', 'node_modules/**', 'next-env.d.ts', 'coverage/**'] },
  ...nextVitals,
  ...nextTypescript,
];
export default config;
