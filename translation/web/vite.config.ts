import { createHash } from 'node:crypto';
import { readdirSync, readFileSync, writeFileSync } from 'node:fs';
import { join } from 'node:path';
import { defineConfig, type Plugin } from 'vite';

/** Writes dist/sw.js with the list of all files of the app. A changed file gives a new version. */
function serviceWorker(): Plugin {
  let folder = '';
  return {
    name: 'service-worker',
    apply: 'build',
    configResolved: (config) => {
      folder = join(config.root, config.build.outDir);
    },
    closeBundle: () => {
      const files = readdirSync(folder, { recursive: true, withFileTypes: true }).filter((f) => f.isFile())
        .map((f) => join(f.parentPath, f.name).slice(folder.length + 1).replaceAll('\\', '/'))
        .filter((f) => !f.startsWith('models/') && f !== 'sw.js').sort();
      const template = readFileSync(join(import.meta.dirname, 'src/pwa/sw.js'), 'utf-8');
      const hash = createHash('sha256').update(template);
      for (const file of files) hash.update(file).update(readFileSync(join(folder, file)));
      const list = files.map((f) => (f === 'index.html' ? './' : f)); // the address without a file name
      writeFileSync(join(folder, 'sw.js'), template.replace('__VERSION__', hash.digest('hex').slice(0, 12))
        .replace("['__FILES__']", JSON.stringify(list)));
    },
  };
}

export default defineConfig({
  base: './', // works in any folder, e.g. on GitHub Pages
  assetsInclude: ['**/*.wasm.bin'],
  worker: { format: 'es' },
  build: { target: 'es2022' },
  plugins: [serviceWorker()],
});
