import fs from 'node:fs';
import path from 'node:path';
import vm from 'node:vm';
import { fileURLToPath } from 'node:url';
import * as esbuild from 'esbuild';

const __dirname = path.dirname(fileURLToPath(import.meta.url));

const result = await esbuild.build({
  entryPoints: [path.join(__dirname, 'src/app.ts')],
  bundle: true,
  minify: true,
  format: 'iife',
  target: ['es2020'],
  write: false,
});

const jsCode = result.outputFiles[0].text.replace(/<\/script>/gi, '<\\/script>');
const template = fs.readFileSync(path.join(__dirname, 'src/template.html'), 'utf8');
// IMPORTANT: Use a function replacer so $&, $`, $' in minified JS are never interpreted.
const html = template.replace('/*__APP_BUNDLE__*/', () => jsCode);

// Verify the inlined script parses cleanly with zero syntax corruption.
const match = html.match(/<script>([\s\S]*)<\/script>/);
if (!match) {
  throw new Error('Failed to locate inlined <script> block in built HTML');
}
new vm.Script(match[1]);

fs.mkdirSync(path.join(__dirname, 'dist'), { recursive: true });
const outPath = path.join(__dirname, 'dist/app.html');
fs.writeFileSync(outPath, html, 'utf8');
console.log(`Built & verified ${outPath} (${(Buffer.byteLength(html, 'utf8') / 1024).toFixed(1)} KB)`);
