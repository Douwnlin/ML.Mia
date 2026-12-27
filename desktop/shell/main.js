// MIA's window. It starts the trading engine (Python), shows its pages and keeps it running.
// The engine ends when its input pipe closes, so it can never stay behind without a window.
const {app, BrowserWindow, Menu, Tray, screen, shell, nativeTheme} = require('electron');
const path = require('path'), fs = require('fs'), http = require('http'), {spawn} = require('child_process');

const APP_ID = 'app.mia.desktop';
const RESTART = 8;  // the engine's exit code after it unpacked an update

module.exports = ({home, base}) => {
  const windows = process.platform === 'win32', exe = process.execPath, icon = path.join(home, 'mia.ico');
  let win = null, tray = null, engine = null, origin = '', closing = false, reopen = false, failures = 0;

  fs.mkdirSync(base, {recursive: true});
  app.setName('MIA');
  app.setPath('userData', path.join(base, 'shell'));
  if (windows) app.setAppUserModelId(APP_ID);
  if (!app.requestSingleInstanceLock()) return app.quit();
  app.on('second-instance', (_, args) => {
    if (args.includes('--hidden')) return;
    if (closing) {
      reopen = true;
      if (win.isDestroyed()) return open();
      splash('MIA is starting');
      return win.show();
    }
    showWindow();
  });

  // ---- taskbar: the window and every shortcut carry MIA's own identity, name and icon, so a pin stays MIA
  function markShortcuts() {
    const roaming = app.getPath('appData');
    for (const f of [
      path.join(app.getPath('desktop'), 'MIA.lnk'),
      path.join(roaming, 'Microsoft', 'Windows', 'Start Menu', 'Programs', 'MIA.lnk'),
      path.join(roaming, 'Microsoft', 'Internet Explorer', 'Quick Launch', 'User Pinned', 'TaskBar', 'MIA.lnk'),
    ]) try {
      const now = shell.readShortcutLink(f);
      if (now.target.toLowerCase() !== exe.toLowerCase()) continue;
      if (now.appUserModelId !== APP_ID || now.icon.toLowerCase() !== icon.toLowerCase())
        shell.writeShortcutLink(f, 'update', {target: exe, icon, iconIndex: 0, appUserModelId: APP_ID});
    } catch { /* no such shortcut */ }
  }

  // ---- background: closing the window hides it, MIA goes on trading and stays reachable beside the clock
  const settings = () => { try { return JSON.parse(fs.readFileSync(path.join(base, 'app.json'), 'utf8')); } catch { return {}; } };
  const background = () => !!tray && settings().background !== false;
  function showWindow() {
    if (!win || win.isDestroyed()) return;
    if (win.isMinimized()) win.restore();
    win.show(); win.focus();
  }
  const quit = () => { if (engine) { if (!win.isDestroyed()) win.hide(); stopEngine(); } else app.exit(0); };
  function makeTray() {
    try {
      tray = new Tray(icon);
      tray.setToolTip('MIA is running');
      tray.setContextMenu(Menu.buildFromTemplate([{label: 'Open MIA', click: showWindow}, {type: 'separator'}, {label: 'Quit MIA', click: quit}]));
      tray.on('click', showWindow);
    } catch (e) { tray = null; console.error(e); }  // without the icon, closing the window ends MIA as before
  }
  function tellOnce() {
    const told = path.join(base, 'background-told');
    if (fs.existsSync(told)) return;
    try { fs.writeFileSync(told, '1'); } catch {}
    if (!windows) return;
    try { tray.displayBalloon({title: 'MIA keeps running', content: 'Open or quit it with the icon beside the clock.', iconType: 'custom', icon, respectQuietTime: true}); } catch {}
  }

  // ---- window
  const placeFile = path.join(base, 'window.json');
  function place() {
    try {
      const p = JSON.parse(fs.readFileSync(placeFile, 'utf8')), a = screen.getDisplayMatching(p).workArea;
      if (p.x < a.x + a.width - 100 && p.x + p.width > a.x + 100 && p.y >= a.y - 10 && p.y < a.y + a.height - 100) return p;
    } catch {}
    const a = screen.getPrimaryDisplay().workArea;
    return {width: Math.min(1220, a.width), height: Math.min(860, a.height)};
  }
  function splash(text, detail = '') {
    origin = '';
    return win.loadFile(path.join(__dirname, 'splash.html'), {query: {text, detail}}).catch(() => {});
  }
  function open() {
    const p = place();
    win = new BrowserWindow({
      ...p, minWidth: 420, minHeight: 500, title: 'MIA', show: false,
      ...(fs.existsSync(icon) ? {icon} : {}),
      backgroundColor: nativeTheme.shouldUseDarkColors ? '#161719' : '#F6F5F2',
      webPreferences: {contextIsolation: true, nodeIntegration: false, sandbox: true},
    });
    if (windows) win.setAppDetails({appId: APP_ID, appIconPath: icon, appIconIndex: 0, relaunchCommand: `"${exe}"`, relaunchDisplayName: 'MIA'});
    if (p.max) win.maximize();
    win.once('ready-to-show', () => { if (!(process.argv.includes('--hidden') && background())) win.show(); });
    const page = win.webContents;
    page.setWindowOpenHandler(() => ({action: 'deny'}));
    page.on('will-navigate', (e, to) => { if (!/^http:\/\/127\.0\.0\.1:\d+\//.test(to)) e.preventDefault(); });
    page.session.setPermissionRequestHandler((_, __, answer) => answer(false));
    page.on('context-menu', (_, c) => {
      const items = c.isEditable ? ['cut', 'copy', 'paste', 'selectAll'] : c.selectionText ? ['copy'] : [];
      if (items.length) Menu.buildFromTemplate(items.map(role => ({role}))).popup({window: win});
    });
    page.on('render-process-gone', () => { if (!closing) setTimeout(() => win && !win.isDestroyed() && win.reload(), 500); });
    win.on('close', e => {
      try { fs.writeFileSync(placeFile, JSON.stringify({...win.getNormalBounds(), max: win.isMaximized()})); } catch {}
      if (!engine) return;
      e.preventDefault();
      win.hide();
      if (background()) tellOnce(); else stopEngine();
    });
    win.on('session-end', () => { if (engine) stopEngine(); });  // Windows is shutting down
    splash('MIA is starting');
  }

  // ---- engine
  const running = () => { try { return JSON.parse(fs.readFileSync(path.join(base, 'running.json'), 'utf8')); } catch { return {}; } };
  const answers = port => new Promise(done => {
    http.get({host: '127.0.0.1', port, path: '/ping', timeout: 2000}, r => { r.resume(); done(r.statusCode === 200); })
      .on('error', () => done(false)).on('timeout', function () { this.destroy(); });
  });
  const pause = ms => new Promise(r => setTimeout(r, ms));

  // Does the update that was just unpacked also bring a different window? Then the whole program restarts.
  function newWindowCode() {
    const number = v => /^\d+\.\d+\.\d+$/.test(v) ? v.split('.').reduce((n, x) => n * 1e4 + +x, 0) : 0;
    try {
      const top = fs.readdirSync(path.join(base, 'updates')).filter(number).sort((a, b) => number(b) - number(a))[0];
      const dir = path.join(base, 'updates', top, 'desktop', 'shell');
      return fs.readdirSync(dir).some(f => { try { return !fs.readFileSync(path.join(dir, f)).equals(fs.readFileSync(path.join(__dirname, f))); } catch { return true; } });
    } catch { return false; }
  }

  function startEngine() {
    const log = path.join(base, 'mia.log');
    try { if (fs.statSync(log).size > 5e6) fs.renameSync(log, path.join(base, 'mia.old.log')); } catch {}
    const out = fs.openSync(log, 'a');
    const python = process.env.MIA_PYTHON || path.join(home, 'python', 'pythonw.exe');
    const env = {...process.env, MIA_HOSTED: '1', MIA_TRAY: tray ? '1' : '', MIA_EXE: exe, MIA_DATA: base};
    const me = engine = spawn(python, ['-u', '-s', '-E', path.join(home, 'app', 'mia_start.py')], {cwd: base, env, stdio: ['pipe', out, out], windowsHide: true});
    fs.closeSync(out);
    me.stdin.on('error', () => {});
    let over = false;
    const ended = code => { if (!over) { over = true; if (engine === me) engine = null; afterEngine(code); } };
    me.on('error', e => { fs.appendFileSync(log, `The engine could not be started: ${e.message}\n`); ended(1); });
    me.on('exit', code => ended(code));
    whenReady(me);
  }
  async function whenReady(me) {
    while (engine === me && !closing) {
      const r = running();
      if (r.pid === me.pid && await answers(r.port)) {
        failures = 0;
        const now = `http://127.0.0.1:${r.port}/`;
        // After an update the engine comes back at the same address and the open page carries on by itself.
        if (now !== origin && !closing) { origin = now; win.isDestroyed() || win.loadURL(now).catch(() => {}); }
        return;
      }
      await pause(150);
    }
  }
  async function afterEngine(code) {
    if (closing) {
      if (!reopen) return app.exit(0);
      closing = reopen = false;
      return startEngine();
    }
    if (code === 0) return app.exit(0);  // Quit MIA, or the installer asked it to close
    if (code !== RESTART && ++failures > 4) {
      failures = 0;
      win.show();
      return splash('MIA could not start', `The reason is at the end of ${path.join(base, 'mia.log')}. Close this window and open MIA again to retry.`);
    }
    if (code === RESTART && newWindowCode()) {
      app.relaunch({args: [...process.argv.slice(1).filter(a => a !== '--hidden'), ...(win.isVisible() || win.isMinimized() ? [] : ['--hidden'])]});
      return app.exit(0);
    }
    if (code !== RESTART) await pause(2000);
    if (!closing) startEngine(); else app.exit(0);
  }
  function stopEngine() {
    if (closing) return;
    closing = true;
    const me = engine;
    me.stdin.end();
    setTimeout(() => { if (engine === me) me.kill(); }, 40000);
  }

  Menu.setApplicationMenu(null);
  app.on('window-all-closed', () => { if (engine) stopEngine(); else app.exit(0); });
  app.on('before-quit', e => { if (engine) { e.preventDefault(); if (win && !win.isDestroyed()) win.hide(); stopEngine(); } });
  app.whenReady().then(() => {
    if (windows) markShortcuts();
    makeTray();
    open();
    startEngine();
    fs.rm(path.join(base, 'window'), {recursive: true, force: true}, () => {});  // the Edge profile of versions before 1.4
  });
};
