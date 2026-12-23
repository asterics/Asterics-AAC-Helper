import { defineConfig } from 'vite';

export default defineConfig({
  base: './', // works in any folder, e.g. on GitHub Pages
  assetsInclude: ['**/*.wasm.bin'],
  worker: { format: 'es' },
  build: { target: 'es2022' },
});
