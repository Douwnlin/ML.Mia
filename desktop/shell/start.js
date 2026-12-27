// Installed as resources/app/start.js. Runs the newest copy of the window code: the installed one, or the one
// from an update. If the updated copy cannot even load, the installed one runs.
const path = require('path'), fs = require('fs');
const home = process.env.MIA_HOME || path.dirname(process.execPath);
const base = process.env.MIA_DATA || path.join(process.env.LOCALAPPDATA || path.join(require('os').homedir(), '.local', 'share'), 'MIA');
const read = f => { try { return JSON.parse(fs.readFileSync(f, 'utf8')); } catch { return null; } };
const number = v => /^\d+\.\d+\.\d+$/.test(v || '') ? v.split('.').reduce((n, x) => n * 1e4 + +x, 0) : 0;
const installed = path.join(home, 'app'), own = read(path.join(installed, 'version.json')) || {version: '0.0.0', native: 1};
const tries = read(path.join(base, 'updates', 'tries.json')) || {};
let best = installed, top = number(own.version), names = [];
try { names = fs.readdirSync(path.join(base, 'updates')); } catch {}
for (const n of names) {
  const dir = path.join(base, 'updates', n), v = read(path.join(dir, 'version.json'));
  if (v && v.version === n && number(n) > top && (v.native || 1) <= own.native && (tries[n] || 0) < 3) { best = dir; top = number(n); }
}
const load = dir => require(path.join(dir, 'desktop', 'shell', 'main.js'))({home, base});
try { load(best); } catch (e) { if (best === installed) throw e; console.error(e); load(installed); }
