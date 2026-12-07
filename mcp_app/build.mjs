import esbuild from 'esbuild';
import fs from 'node:fs';
import path from 'node:path';

const outJs = await esbuild.build({
  entryPoints: ['src/dashboard.ts'],
  bundle: true,
  write: false,
  format: 'esm',
  minify: true,
  target: ['es2022'],
});

const jsCode = outJs.outputFiles[0].text;
const html = `<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width,initial-scale=1" />
  <title>Silent Archive Studio</title>
  <style>
    :root { color-scheme: dark light; }
    * { box-sizing: border-box; }
    body {
      margin: 0;
      padding: 14px;
      background: var(--color-background-primary, #111318);
      color: var(--color-text-primary, #f4f1ea);
      font-family: var(--font-sans, -apple-system, BlinkMacSystemFont, sans-serif);
      font-size: 13px;
      line-height: 1.4;
    }
    .hdr { display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 10px; margin-bottom: 12px; }
    .title { font-size: 16px; font-weight: 700; letter-spacing: 0.02em; }
    .sub { color: var(--color-text-secondary, #a7adb8); font-size: 12px; }
    .kpis { display: grid; grid-template-columns: repeat(auto-fit, minmax(150px, 1fr)); gap: 8px; margin-bottom: 12px; }
    .kpi {
      background: var(--color-background-secondary, #1a1d24);
      border: 1px solid var(--color-border-primary, #2c313d);
      border-radius: 8px;
      padding: 8px 10px;
    }
    .kpi .k { font-size: 11px; color: var(--color-text-secondary, #a7adb8); text-transform: uppercase; letter-spacing: 0.04em; }
    .kpi .v { font-size: 14px; font-weight: 600; margin-top: 2px; }
    .ok { color: var(--color-text-success, #5ad08a); }
    .warn { color: var(--color-text-warning, #f0b44c); }
    .bad { color: var(--color-text-danger, #f26d6d); }
    .tabs { display: flex; flex-wrap: wrap; align-items: center; gap: 6px; margin-bottom: 12px; }
    button {
      background: var(--color-background-secondary, #1a1d24);
      color: var(--color-text-primary, #f4f1ea);
      border: 1px solid var(--color-border-primary, #2c313d);
      border-radius: 6px;
      padding: 6px 11px;
      font-size: 12px;
      font-weight: 600;
      cursor: pointer;
    }
    button:hover { border-color: var(--color-ring-primary, #5d8cff); }
    button.active {
      background: var(--color-background-info, #243656);
      border-color: var(--color-ring-info, #5d8cff);
    }
    .spacer { flex: 1; }
    .banner {
      background: var(--color-background-secondary, #1a1d24);
      border: 1px solid var(--color-border-primary, #2c313d);
      border-radius: 8px;
      padding: 8px 10px;
      margin-bottom: 12px;
      font-size: 12px;
      white-space: pre-wrap;
    }
    .grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(220px, 1fr)); gap: 10px; }
    .card {
      background: var(--color-background-secondary, #1a1d24);
      border: 1px solid var(--color-border-primary, #2c313d);
      border-radius: 8px;
      overflow: hidden;
      display: flex;
      flex-direction: column;
    }
    .thumb { width: 100%; aspect-ratio: 16 / 9; object-fit: cover; background: #0c0e12; display: block; }
    .card-body { padding: 8px 9px; display: flex; flex-direction: column; gap: 5px; flex: 1; }
    .card-title { font-size: 12px; font-weight: 600; display: -webkit-box; -webkit-line-clamp: 2; -webkit-box-orient: vertical; overflow: hidden; }
    .badges { display: flex; flex-wrap: wrap; gap: 4px; font-size: 10px; }
    .badge {
      padding: 2px 6px;
      border-radius: 4px;
      background: var(--color-background-tertiary, #252a34);
      color: var(--color-text-secondary, #c2c8d4);
    }
    .badge.warn { color: #f6c25b; }
    .card-actions { margin-top: auto; padding-top: 4px; display: flex; gap: 6px; }
    .card-actions button { padding: 4px 8px; font-size: 11px; flex: 1; }
  </style>
</head>
<body>
  <div id="root"><div class="sub">Connecting to Silent Archive Studio...</div></div>
  <script type="module">${jsCode}</script>
</body>
</html>
`;

fs.mkdirSync(path.resolve('dist'), { recursive: true });
fs.writeFileSync(path.resolve('dist/dashboard.html'), html, 'utf8');
console.log('Bundled dist/dashboard.html bytes:', Buffer.byteLength(html, 'utf8'));
