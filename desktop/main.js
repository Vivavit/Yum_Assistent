const { app, BrowserWindow, ipcMain, screen, globalShortcut, Tray, Menu, nativeImage, shell } = require('electron');
const path = require('path');
const os = require('os');
const { spawn, execFile } = require('child_process');
const fs = require('fs');
const net = require('net');

let mainWindow = null;
let overlayWindow = null;
let areaWindow = null;
let wizardWindow = null;
let tray = null;
let pythonProcess = null;
let ttsDownloadProcess = null;
let engineRestarting = false;
let lastEngineError = null;
let ipcRegistered = false;

function cursorDisplay() {
  return screen.getDisplayNearestPoint(screen.getCursorScreenPoint());
}

// Block navigation / popups; open only https links in the system browser.
function lockDownWindow(win) {
  win.webContents.on('will-navigate', (e) => e.preventDefault());
  win.webContents.setWindowOpenHandler(({ url }) => {
    try {
      const parsed = new URL(url);
      if (parsed.protocol === 'https:') {
        shell.openExternal(url);
      }
    } catch (_) {}
    return { action: 'deny' };
  });
}

function getProjectRoot() {
  const exeDir = app ? path.dirname(app.getPath('exe')) : process.cwd();
  const candidates = [
    process.env.PORTABLE_EXECUTABLE_DIR,
    path.resolve(__dirname, '..'),
    exeDir,
    path.resolve(exeDir, '..'),
    path.resolve(exeDir, '..', '..'),
    path.resolve(exeDir, '..', '..', '..'),
    path.resolve(process.cwd()),
  ].filter(Boolean);
  for (const dir of candidates) {
    try {
      if (fs.existsSync(path.join(dir, 'yum_assistant.py'))) {
        return dir;
      }
    } catch (_) {}
  }
  return path.resolve(__dirname, '..');
}

function getOsName() {
  if (process.platform === 'win32') return 'Windows';
  if (process.platform === 'darwin') return 'macOS';
  return 'Linux';
}

function getWindowIconPath() {
  const icoPath = path.join(__dirname, 'assets', 'icon.ico');
  const pngPath = path.join(__dirname, 'assets', 'icon.png');
  if (process.platform === 'win32') {
    if (fs.existsSync(icoPath)) return icoPath;
    if (fs.existsSync(pngPath)) return pngPath;
    return undefined;
  }
  if (fs.existsSync(pngPath)) return pngPath;
  return undefined;
}

function getAutostartFilePath() {
  if (process.platform === 'win32') {
    return path.join(
      process.env.APPDATA || '',
      'Microsoft',
      'Windows',
      'Start Menu',
      'Programs',
      'Startup',
      'Yum Assistant.lnk'
    );
  }
  const configHome = process.env.XDG_CONFIG_HOME || path.join(os.homedir(), '.config');
  return path.join(configHome, 'autostart', 'yum-assistant.desktop');
}

function getAppVersion() {
  try {
    const versionFile = path.join(getProjectRoot(), 'VERSION');
    if (fs.existsSync(versionFile)) {
      const v = fs.readFileSync(versionFile, 'utf8').trim();
      if (v) return v;
    }
  } catch (_) {}
  try {
    return (app && app.getVersion()) || '1.0.0';
  } catch (_) {
    return '1.0.0';
  }
}

function parseEnvFile(filePath) {
  const map = {};
  try {
    if (!fs.existsSync(filePath)) return map;
    const raw = fs.readFileSync(filePath, 'utf8');
    for (const rawLine of raw.split(/\r?\n/)) {
      const line = rawLine.trim();
      if (!line || line.startsWith('#')) continue;
      const eq = line.indexOf('=');
      if (eq <= 0) continue;
      const key = line.slice(0, eq).trim();
      let val = line.slice(eq + 1).trim();
      if ((val.startsWith('"') && val.endsWith('"')) || (val.startsWith("'") && val.endsWith("'"))) {
        val = val.slice(1, -1);
      }
      map[key] = val;
    }
  } catch (_) {}
  return map;
}

function isTruthyEnv(val) {
  return ['1', 'true', 'yes', 'on'].includes(String(val || '').trim().toLowerCase());
}

function maskApiKey(rawKey) {
  const key = String(rawKey || '').trim();
  if (!key) return '';
  if (key.length <= 8) return '••••••';
  return `${key.slice(0, 4)}••••••${key.slice(-4)}`;
}

// Fast local startup check matching setup_manager.py::is_setup_needed()
function isSetupNeededLocal() {
  const envPath = path.join(getProjectRoot(), '.env');
  if (!fs.existsSync(envPath)) {
    return true;
  }
  const envMap = parseEnvFile(envPath);
  if (isTruthyEnv(envMap.SETUP_COMPLETED)) {
    return false;
  }
  const hasGeminiKey = Boolean((envMap.GEMINI_API_KEY || '').trim());
  const hasUserName = Boolean((envMap.USER_NAME || '').trim());
  return !(hasGeminiKey || hasUserName);
}

function checkBridgePort(port = 8765, host = '127.0.0.1') {
  return new Promise((resolve) => {
    const socket = new net.Socket();
    socket.setTimeout(500);
    socket.once('connect', () => {
      socket.destroy();
      resolve(true);
    });
    socket.once('timeout', () => {
      socket.destroy();
      resolve(false);
    });
    socket.once('error', () => {
      socket.destroy();
      resolve(false);
    });
    socket.connect(port, host);
  });
}

function findPythonCommand() {
  const projectRoot = getProjectRoot();
  if (process.platform !== 'win32') {
    const posixCandidates = [
      path.join(projectRoot, '.venv', 'bin', 'python'),
      path.join(projectRoot, 'venv', 'bin', 'python'),
      path.join(projectRoot, '.venv', 'bin', 'python3'),
      path.join(projectRoot, 'venv', 'bin', 'python3'),
      '/usr/bin/python3',
      '/usr/local/bin/python3',
    ];
    for (const p of posixCandidates) {
      try {
        if (fs.existsSync(p)) {
          return p;
        }
      } catch (_) {}
    }
    return 'python3';
  }

  const localAppData = process.env.LOCALAPPDATA || '';
  const possiblePaths = [
    path.join(projectRoot, '.venv', 'Scripts', 'python.exe'),
    path.join(projectRoot, 'venv', 'Scripts', 'python.exe'),
    path.join(localAppData, 'Programs', 'Python', 'Python313', 'python.exe'),
    path.join(localAppData, 'Programs', 'Python', 'Python312', 'python.exe'),
    path.join(localAppData, 'Programs', 'Python', 'Python311', 'python.exe'),
    path.join(localAppData, 'Programs', 'Python', 'Python310', 'python.exe'),
    'python.exe',
    'python',
    'py',
  ];
  for (const p of possiblePaths) {
    try {
      if (p.includes('\\') && fs.existsSync(p)) {
        return p;
      }
    } catch (_) {}
  }
  return 'python';
}

function buildFallbackDiagnostics(errorMessage) {
  const projectRoot = getProjectRoot();
  const envExists = fs.existsSync(path.join(projectRoot, '.env'));
  const modelExists = fs.existsSync(path.join(projectRoot, 'tts', 'kokoro-v1.0.onnx'));
  const voicesExists = fs.existsSync(path.join(projectRoot, 'tts', 'voices-v1.0.bin'));
  const setupHint = process.platform === 'win32'
    ? 'Install Python 3.11+ or run setup.bat.'
    : 'Install Python 3.10+ (python3) or run ./setup.sh.';
  const diag = {
    app: {
      name: 'Yum AI Companion',
      version: getAppVersion(),
      channel: 'stable',
    },
    platform: process.platform,
    os_name: getOsName(),
    setup_needed: isSetupNeededLocal(),
    env_exists: envExists,
    python: {
      ok: false,
      version: null,
      executable: findPythonCommand(),
      error: errorMessage || `Python runtime could not be executed. ${setupHint}`,
    },
    packages: {
      ok: false,
      missing: [],
      installed: [],
    },
    hardware: {
      cuda_available: false,
      whisper_recommended_device: 'cpu',
      whisper_recommended_model: 'small.en',
    },
    ollama: {
      reachable: false,
      url: 'http://127.0.0.1:11434',
      models: [],
    },
    tts_models: {
      kokoro_ready: modelExists && voicesExists,
      model_exists: modelExists,
      voices_exists: voicesExists,
      total_mb: 0,
    },
    audio: {
      ok: false,
      input_devices: [],
    },
    ocr: {
      tesseract_available: false,
    },
    wake_word: {
      custom_model_exists: false,
      path: '',
    },
    fallback: true,
  };
  if (process.platform === 'linux') {
    diag.linux_tools = {};
  }
  return diag;
}

function buildFallbackConfig() {
  const projectRoot = getProjectRoot();
  const envPath = path.join(projectRoot, '.env');
  const examplePath = path.join(projectRoot, '.env.example');
  const defaults = parseEnvFile(examplePath);
  const current = parseEnvFile(envPath);
  const merged = { ...defaults, ...current };
  const rawKey = (merged.GEMINI_API_KEY || '').trim();
  const envExists = fs.existsSync(envPath);
  const setupCompleted = isTruthyEnv(merged.SETUP_COMPLETED);
  return {
    env_exists: envExists,
    setup_completed: setupCompleted,
    setup_needed: isSetupNeededLocal(),
    fallback: true,
    config: {
      USER_NAME: merged.USER_NAME || '',
      LLM_PROVIDER: merged.LLM_PROVIDER || 'gemini_live',
      GEMINI_API_KEY_SET: Boolean(rawKey),
      GEMINI_API_KEY_MASKED: maskApiKey(rawKey),
      GEMINI_MODEL: merged.GEMINI_MODEL || 'gemini-3.5-flash-lite',
      GEMINI_LIVE_MODEL: merged.GEMINI_LIVE_MODEL || 'gemini-4-live',
      OLLAMA_URL: merged.OLLAMA_URL || 'http://127.0.0.1:11434/api/chat',
      OLLAMA_MODEL: merged.OLLAMA_MODEL || 'qwen3.5:9b',
      OLLAMA_VISION_MODEL: merged.OLLAMA_VISION_MODEL || 'qwen3-vl:8b',
      OLLAMA_EMBED_MODEL: merged.OLLAMA_EMBED_MODEL || 'nomic-embed-text:latest',
      TTS_PROVIDER: merged.TTS_PROVIDER || 'gemini',
      GEMINI_TTS_VOICE: merged.GEMINI_TTS_VOICE || 'Aoede',
      KOKORO_VOICE: merged.KOKORO_VOICE || 'bf_alice',
      EDGE_TTS_VOICE: merged.EDGE_TTS_VOICE || 'en-US-AriaNeural',
      WHISPER_MODEL_SIZE: merged.WHISPER_MODEL_SIZE || 'small.en',
      WHISPER_DEVICE: merged.WHISPER_DEVICE || '',
      MIC_ENABLED: merged.MIC_ENABLED === undefined ? true : isTruthyEnv(merged.MIC_ENABLED),
      INPUT_DEVICE_NAME_HINT: merged.INPUT_DEVICE_NAME_HINT || '',
      OWW_ENABLED: merged.OWW_ENABLED === undefined ? true : isTruthyEnv(merged.OWW_ENABLED),
      MEMORY_ENABLED: merged.MEMORY_ENABLED === undefined ? true : isTruthyEnv(merged.MEMORY_ENABLED),
      SETUP_COMPLETED: setupCompleted,
    },
  };
}

function parseJsonOutput(stdout) {
  const trimmed = String(stdout || '').trim();
  if (!trimmed) return null;
  try {
    return JSON.parse(trimmed);
  } catch (_) {
    // Attempt to recover if a library printed a non-JSON warning before the JSON object
    const firstBrace = trimmed.indexOf('{');
    const lastBrace = trimmed.lastIndexOf('}');
    if (firstBrace >= 0 && lastBrace > firstBrace) {
      try {
        return JSON.parse(trimmed.slice(firstBrace, lastBrace + 1));
      } catch (_) {}
    }
    return null;
  }
}

function runSetupManager(args, stdinObj = null, timeoutMs = 20000) {
  return new Promise((resolve) => {
    const projectRoot = getProjectRoot();
    const pythonCmd = findPythonCommand();
    const scriptPath = path.join(projectRoot, 'setup_manager.py');

    if (!fs.existsSync(scriptPath)) {
      resolve({
        ok: false,
        error: 'setup_manager.py was not found in the application directory.',
        pythonMissing: false,
      });
      return;
    }

    let settled = false;
    let stdout = '';
    let stderr = '';
    let child = null;

    const finish = (result) => {
      if (settled) return;
      settled = true;
      if (timer) clearTimeout(timer);
      resolve(result);
    };

    const timer = setTimeout(() => {
      if (child && !child.killed) {
        try { child.kill(); } catch (_) {}
      }
      finish({ ok: false, error: 'Setup manager timed out while checking your system.' });
    }, timeoutMs);

    try {
      child = spawn(pythonCmd, [scriptPath, ...args], {
        cwd: projectRoot,
        windowsHide: true,
        stdio: ['pipe', 'pipe', 'pipe'],
        env: { ...process.env, PYTHONUNBUFFERED: '1', PYTHONIOENCODING: 'utf-8' },
      });
    } catch (err) {
      finish({
        ok: false,
        pythonMissing: true,
        error: `Unable to launch Python (${pythonCmd}): ${err.message}`,
      });
      return;
    }

    child.stdout.on('data', (chunk) => {
      stdout += chunk.toString('utf8');
    });

    child.stderr.on('data', (chunk) => {
      stderr += chunk.toString('utf8');
    });

    child.on('error', (err) => {
      const missing = err && (err.code === 'ENOENT' || err.code === 'EACCES');
      const setupHint = process.platform === 'win32'
        ? 'Install Python 3.11+ or run setup.bat.'
        : 'Install Python 3.10+ (python3) or run ./setup.sh.';
      finish({
        ok: false,
        pythonMissing: Boolean(missing),
        error: missing
          ? `Python runtime not found (${pythonCmd}). ${setupHint}`
          : `Failed to start Python: ${err.message}`,
      });
    });

    child.on('close', (code) => {
      const parsed = parseJsonOutput(stdout);
      if (parsed && typeof parsed === 'object') {
        finish({ ok: code === 0, data: parsed, code, stderr: stderr.trim() });
      } else {
        const errText = stderr.trim() || stdout.trim() || `Python exited with code ${code}`;
        finish({
          ok: false,
          code,
          error: errText.slice(0, 400),
        });
      }
    });

    try {
      if (stdinObj !== null && stdinObj !== undefined) {
        child.stdin.write(JSON.stringify(stdinObj));
      }
      child.stdin.end();
    } catch (_) {}
  });
}

function notifyEngineStatus(extra = {}) {
  if (!mainWindow || mainWindow.isDestroyed()) return;
  mainWindow.webContents.send('engine-status-changed', {
    running: Boolean(pythonProcess && pythonProcess.pid),
    restarting: engineRestarting,
    error: lastEngineError,
    version: getAppVersion(),
    ...extra,
  });
}

async function spawnPythonEngine() {
  const isRunning = await checkBridgePort(8765);
  if (isRunning) {
    console.log('[Main] Python bridge already running on port 8765, skipping spawn.');
    lastEngineError = null;
    notifyEngineStatus({ bridgeReachable: true });
    return true;
  }

  const projectRoot = getProjectRoot();
  const pythonCmd = findPythonCommand();
  const scriptPath = path.join(projectRoot, 'yum_assistant.py');

  if (!fs.existsSync(scriptPath)) {
    lastEngineError = `yum_assistant.py not found at ${scriptPath}`;
    console.warn(`[Main] ${lastEngineError}`);
    notifyEngineStatus({ bridgeReachable: false });
    return false;
  }

  const logsDir = path.join(projectRoot, 'logs');
  const logPath = path.join(logsDir, 'yum_engine.log');
  let logFd = null;
  try {
    fs.mkdirSync(logsDir, { recursive: true });
    if (fs.existsSync(logPath) && fs.statSync(logPath).size > 1024 * 1024) {
      const oldLogPath = path.join(logsDir, 'yum_engine.old.log');
      try { if (fs.existsSync(oldLogPath)) fs.unlinkSync(oldLogPath); } catch (_) {}
      fs.renameSync(logPath, oldLogPath);
    }
    logFd = fs.openSync(logPath, 'a');
    fs.writeSync(logFd, `\n=== Yum Engine Session Started: ${new Date().toISOString()} ===\n`);
  } catch (e) {
    console.error('[Main] Could not open logs/yum_engine.log for writing:', e);
  }

  try {
    const sentinelPath = path.join(projectRoot, 'data', '.shutdown');
    try { if (fs.existsSync(sentinelPath)) fs.unlinkSync(sentinelPath); } catch (_) {}

    lastEngineError = null;
    pythonProcess = spawn(pythonCmd, ['yum_assistant.py'], {
      cwd: projectRoot,
      windowsHide: true,
      detached: process.platform !== 'win32',
      stdio: logFd !== null ? ['ignore', logFd, logFd] : ['ignore', 'ignore', 'ignore'],
      env: { ...process.env, PYTHONUNBUFFERED: '1', YUM_DESKTOP_MANAGED: '1' },
    });

    pythonProcess.on('error', (err) => {
      lastEngineError = `Python engine failed to start: ${err.message}`;
      console.error('[Main]', lastEngineError);
      notifyEngineStatus({ bridgeReachable: false });
    });

    pythonProcess.on('exit', (code, signal) => {
      console.log(`[Main] Python engine exited with code ${code}, signal ${signal}`);
      pythonProcess = null;
      if (logFd !== null) {
        try { fs.closeSync(logFd); } catch (_) {}
      }
      if (!isQuitting && !engineRestarting && code && code !== 0) {
        lastEngineError = `Engine exited with code ${code}`;
      }
      notifyEngineStatus({ bridgeReachable: false });
    });

    console.log(`[Main] Python engine spawned silently (PID: ${pythonProcess.pid}) using ${pythonCmd}`);
    notifyEngineStatus();
    return true;
  } catch (err) {
    lastEngineError = `Error spawning Python engine: ${err.message}`;
    console.error('[Main]', lastEngineError);
    if (logFd !== null) {
      try { fs.closeSync(logFd); } catch (_) {}
    }
    notifyEngineStatus({ bridgeReachable: false });
    return false;
  }
}

let isQuitting = false;

// Only ever terminates the child Electron spawned itself.
function killPythonEngine() {
  const pid = pythonProcess && pythonProcess.pid;
  if (!Number.isInteger(pid)) return;
  pythonProcess = null;
  if (process.platform === 'win32') {
    execFile('taskkill', ['/pid', String(pid), '/T', '/F'], { windowsHide: true }, () => {});
  } else {
    try {
      process.kill(-pid, 'SIGTERM');
    } catch (_) {
      try { process.kill(pid, 'SIGTERM'); } catch (_) {}
    }
    const forceTimer = setTimeout(() => {
      try {
        process.kill(-pid, 'SIGKILL');
      } catch (_) {
        try { process.kill(pid, 'SIGKILL'); } catch (_) {}
      }
    }, 1200);
    if (typeof forceTimer.unref === 'function') {
      forceTimer.unref();
    }
  }
}

async function shutdownPythonGracefully() {
  const sentinelPath = path.join(getProjectRoot(), 'data', '.shutdown');
  try {
    fs.mkdirSync(path.dirname(sentinelPath), { recursive: true });
    fs.writeFileSync(sentinelPath, String(Date.now()));
  } catch (err) {
    console.warn('[Main] Could not write shutdown sentinel:', err);
  }

  const deadline = Date.now() + 2500;
  while (Date.now() < deadline) {
    const alive = Boolean(pythonProcess && pythonProcess.pid) || await checkBridgePort(8765);
    if (!alive) {
      break;
    }
    await new Promise((resolve) => setTimeout(resolve, 120));
  }

  try { if (fs.existsSync(sentinelPath)) fs.unlinkSync(sentinelPath); } catch (_) {}

  const stillAlive = Boolean(pythonProcess && pythonProcess.pid) || await checkBridgePort(8765);
  if (stillAlive) {
    console.log('[Main] Python engine did not exit within grace window, forcing termination.');
    killPythonEngine();
    await new Promise((resolve) => setTimeout(resolve, 250));
  }
}

async function restartPythonEngine() {
  if (engineRestarting) {
    return { ok: false, restarting: true, message: 'Engine restart already in progress.' };
  }
  engineRestarting = true;
  lastEngineError = null;
  notifyEngineStatus({ restarting: true });
  try {
    const wasRunning = Boolean(pythonProcess && pythonProcess.pid) || await checkBridgePort(8765);
    if (wasRunning) {
      await shutdownPythonGracefully();
      await new Promise((resolve) => setTimeout(resolve, 250));
    }
    const spawned = await spawnPythonEngine();
    return {
      ok: Boolean(spawned),
      pid: pythonProcess ? pythonProcess.pid : null,
      error: lastEngineError,
    };
  } finally {
    engineRestarting = false;
    notifyEngineStatus({ restarting: false });
  }
}

function openLogsFolder() {
  const logsDir = path.join(getProjectRoot(), 'logs');
  try {
    fs.mkdirSync(logsDir, { recursive: true });
  } catch (_) {}
  return shell.openPath(logsDir);
}

// Compact default dimensions for Yum's cute draggable black & white circle face
// Height leaves room for the drop-shadow and listening glow.
const DEFAULT_BOUNDS = {
  width: 150,
  height: 108
};

let currentWinWidth = DEFAULT_BOUNDS.width;
let currentWinHeight = DEFAULT_BOUNDS.height;
let savedPos = null;

function getPosFilePath() {
  return path.join(getProjectRoot(), 'data', '.window_pos.json');
}

function loadSavedPosition() {
  try {
    const p = getPosFilePath();
    if (fs.existsSync(p)) {
      const data = JSON.parse(fs.readFileSync(p, 'utf8'));
      if (Number.isFinite(data.x) && Number.isFinite(data.y)) {
        return { x: Math.round(data.x), y: Math.round(data.y) };
      }
    }
  } catch (_) {}
  return null;
}

function savePosition(x, y) {
  try {
    const p = getPosFilePath();
    fs.mkdirSync(path.dirname(p), { recursive: true });
    fs.writeFileSync(p, JSON.stringify({ x: Math.round(x), y: Math.round(y) }), 'utf8');
  } catch (_) {}
}

function getDefaultCoords(winWidth = currentWinWidth, winHeight = currentWinHeight) {
  const { x: sx, y: sy, width: sw, height: sh } = (savedPos
    ? screen.getDisplayNearestPoint(savedPos)
    : cursorDisplay()).workArea;
  if (savedPos) {
    return {
      x: Math.max(sx, Math.min(sx + sw - winWidth, savedPos.x)),
      y: Math.max(sy, Math.min(sy + sh - winHeight, savedPos.y)),
    };
  }
  // Default to bottom-right corner so Yum never blocks browser tabs or top menus
  return {
    x: sx + sw - winWidth - 28,
    y: sy + sh - winHeight - 28,
  };
}

function applyWindowDimensions(targetW, targetH) {
  if (!mainWindow || mainWindow.isDestroyed()) return;
  const w = Math.max(88, Math.min(520, Math.round(Number(targetW) || DEFAULT_BOUNDS.width)));
  const h = Math.max(88, Math.min(600, Math.round(Number(targetH) || DEFAULT_BOUNDS.height)));
  const bounds = mainWindow.getBounds();
  const { x: sx, y: sy, width: sw, height: sh } = screen.getDisplayMatching(bounds).workArea;
  // Anchor center-right horizontally and clamp cleanly inside workArea so nothing clips off-screen
  const anchorX = bounds.x + Math.round((bounds.width - w) / 2);
  const anchorY = bounds.y;
  const x = Math.max(sx + 8, Math.min(sx + sw - w - 8, anchorX));
  const y = Math.max(sy + 8, Math.min(sy + sh - h - 8, anchorY));
  currentWinWidth = w;
  currentWinHeight = h;
  if (bounds.x !== x || bounds.y !== y || bounds.width !== w || bounds.height !== h) {
    mainWindow.setBounds({ x, y, width: w, height: h });
  }
}

function ensureOverlayWindow() {
  if (overlayWindow && !overlayWindow.isDestroyed()) {
    return overlayWindow;
  }

  const { x, y, width, height } = cursorDisplay().bounds;
  overlayWindow = new BrowserWindow({
    x,
    y,
    width,
    height: Math.max(200, height - 4),
    frame: false,
    transparent: true,
    backgroundColor: '#00000000',
    alwaysOnTop: true,
    show: false,
    skipTaskbar: true,
    focusable: false,
    resizable: false,
    movable: false,
    hasShadow: false,
    webPreferences: {
      preload: path.join(__dirname, 'overlay_preload.js'),
      contextIsolation: true,
      nodeIntegration: false,
      sandbox: true,
    }
  });
  lockDownWindow(overlayWindow);

  overlayWindow.setAlwaysOnTop(true, 'floating');
  overlayWindow.setIgnoreMouseEvents(true, { forward: true });
  overlayWindow.webContents.on('console-message', (_event, level, message, line, sourceId) => {
    console.log(`[Overlay Console][${level}] ${message} (${sourceId}:${line})`);
  });
  overlayWindow.loadFile(path.join(__dirname, 'src', 'overlay.html'));
  overlayWindow.on('closed', () => {
    overlayWindow = null;
  });

  return overlayWindow;
}

function closeAreaSelectWindow() {
  if (areaWindow && !areaWindow.isDestroyed()) {
    areaWindow.close();
  }
  areaWindow = null;
}

function openAreaSelectWindow() {
  if (areaWindow && !areaWindow.isDestroyed()) {
    areaWindow.focus();
    return;
  }

  const { x, y, width, height } = cursorDisplay().bounds;
  areaWindow = new BrowserWindow({
    x,
    y,
    width,
    height,
    frame: false,
    transparent: true,
    backgroundColor: '#00000000',
    alwaysOnTop: true,
    show: false,
    skipTaskbar: true,
    resizable: false,
    movable: false,
    hasShadow: false,
    fullscreenable: false,
    webPreferences: {
      preload: path.join(__dirname, 'area_preload.js'),
      contextIsolation: true,
      nodeIntegration: false,
      sandbox: true,
    }
  });
  lockDownWindow(areaWindow);

  areaWindow.setAlwaysOnTop(true, process.platform === 'win32' ? 'screen-saver' : 'floating');
  areaWindow.loadFile(path.join(__dirname, 'src', 'area_select.html'));
  areaWindow.once('ready-to-show', () => {
    if (areaWindow && !areaWindow.isDestroyed()) {
      areaWindow.show();
      areaWindow.focus();
    }
  });
  areaWindow.on('closed', () => {
    areaWindow = null;
  });
}

function openSetupWizard(options = {}) {
  const mode = options.mode === 'reconfigure' ? 'reconfigure' : 'first-run';

  if (wizardWindow && !wizardWindow.isDestroyed()) {
    if (wizardWindow.isMinimized()) wizardWindow.restore();
    wizardWindow.show();
    wizardWindow.focus();
    return wizardWindow;
  }

  const workArea = cursorDisplay().workArea;
  const width = 860;
  const height = 640;
  const x = Math.round(workArea.x + (workArea.width - width) / 2);
  const y = Math.round(workArea.y + (workArea.height - height) / 2);

  wizardWindow = new BrowserWindow({
    width,
    height,
    minWidth: 760,
    minHeight: 580,
    x,
    y,
    frame: false,
    transparent: false,
    backgroundColor: '#070709',
    resizable: true,
    maximizable: false,
    fullscreenable: false,
    show: false,
    title: 'Yum AI Companion — Setup Wizard',
    icon: getWindowIconPath(),
    webPreferences: {
      preload: path.join(__dirname, 'wizard_preload.js'),
      contextIsolation: true,
      nodeIntegration: false,
      sandbox: true,
      devTools: !app.isPackaged,
    },
  });
  lockDownWindow(wizardWindow);

  wizardWindow.loadFile(path.join(__dirname, 'src', 'wizard.html'), {
    query: { mode },
  });

  wizardWindow.once('ready-to-show', () => {
    if (wizardWindow && !wizardWindow.isDestroyed()) {
      wizardWindow.show();
      wizardWindow.focus();
    }
  });

  wizardWindow.webContents.on('did-fail-load', (_event, errorCode, errorDescription, validatedURL) => {
    console.error(`[Wizard Load Fail] ${errorCode}: ${errorDescription} (${validatedURL})`);
  });

  wizardWindow.on('closed', () => {
    wizardWindow = null;
    if (ttsDownloadProcess && !ttsDownloadProcess.killed) {
      try { ttsDownloadProcess.kill(); } catch (_) {}
      ttsDownloadProcess = null;
    }
  });

  return wizardWindow;
}

function createMainWindow() {
  if (mainWindow && !mainWindow.isDestroyed()) {
    if (mainWindow.isMinimized()) mainWindow.restore();
    mainWindow.show();
    mainWindow.setAlwaysOnTop(true, 'floating');
    mainWindow.focus();
    return mainWindow;
  }

  savedPos = loadSavedPosition();
  const initialWidth = DEFAULT_BOUNDS.width;
  const initialHeight = DEFAULT_BOUNDS.height;
  const { x: initialX, y: initialY } = getDefaultCoords(initialWidth, initialHeight);

  mainWindow = new BrowserWindow({
    width: initialWidth,
    height: initialHeight,
    x: initialX,
    y: initialY,
    frame: false,
    transparent: true,
    backgroundColor: '#00000000',
    alwaysOnTop: true,
    show: false,
    skipTaskbar: false,
    resizable: false,
    movable: true,
    hasShadow: false,
    icon: getWindowIconPath(),
    webPreferences: {
      preload: path.join(__dirname, 'preload.js'),
      contextIsolation: true,
      nodeIntegration: false,
      sandbox: true,
      devTools: !app.isPackaged
    }
  });
  lockDownWindow(mainWindow);

  // Enable click-through on transparent areas around the black notch by default
  mainWindow.setIgnoreMouseEvents(true, { forward: true });

  mainWindow.loadFile(path.join(__dirname, 'src', 'index.html'));

  mainWindow.once('ready-to-show', () => {
    if (!mainWindow || mainWindow.isDestroyed()) return;
    mainWindow.show();
    mainWindow.setAlwaysOnTop(true, 'floating');
    console.log('[Main] MacBook Dynamic Notch window ready and docked.');
  });

  // Fallback in case ready-to-show is delayed
  setTimeout(() => {
    if (mainWindow && !mainWindow.isDestroyed() && !mainWindow.isVisible()) {
      mainWindow.show();
      mainWindow.setAlwaysOnTop(true, 'floating');
      console.log('[Main] MacBook Dynamic Notch window fallback shown.');
    }
  }, 1200);

  mainWindow.webContents.on('did-fail-load', (event, errorCode, errorDescription, validatedURL) => {
    console.error(`[Renderer Load Fail] ${errorCode}: ${errorDescription} (${validatedURL})`);
  });

  mainWindow.webContents.on('console-message', (event, level, message, line, sourceId) => {
    console.log(`[Renderer] ${message} (${sourceId}:${line})`);
  });

  mainWindow.on('closed', () => {
    mainWindow = null;
    if (overlayWindow && !overlayWindow.isDestroyed()) {
      overlayWindow.close();
    }
    closeAreaSelectWindow();
  });

  return mainWindow;
}

let overlayClearTimer = null;

function registerIpcHandlers() {
  if (ipcRegistered) return;
  ipcRegistered = true;

  // Toggle mouse click-through so transparent areas outside the black notch don't block clicks
  ipcMain.on('set-ignore-mouse-events', (_event, ignore) => {
    if (!mainWindow || mainWindow.isDestroyed()) return;
    if (ignore) {
      mainWindow.setIgnoreMouseEvents(true, { forward: true });
    } else {
      mainWindow.setIgnoreMouseEvents(false);
    }
  });

  ipcMain.on('reset-notch-position', () => {
    savedPos = null;
    const { x, y } = getDefaultCoords(DEFAULT_BOUNDS.width, DEFAULT_BOUNDS.height);
    if (mainWindow && !mainWindow.isDestroyed()) {
      mainWindow.setBounds({ x, y, width: DEFAULT_BOUNDS.width, height: DEFAULT_BOUNDS.height });
    }
  });

  ipcMain.on('move-window-by', (_event, delta) => {
    if (!mainWindow || mainWindow.isDestroyed() || !delta) return;
    const bounds = mainWindow.getBounds();
    const { x: sx, y: sy, width: sw, height: sh } = cursorDisplay().workArea;
    const nx = Math.max(sx, Math.min(sx + sw - bounds.width, bounds.x + Math.round(Number(delta.dx) || 0)));
    const ny = Math.max(sy, Math.min(sy + sh - bounds.height, bounds.y + Math.round(Number(delta.dy) || 0)));
    mainWindow.setPosition(nx, ny);
    savedPos = { x: nx, y: ny };
  });

  ipcMain.on('save-window-pos', () => {
    if (!mainWindow || mainWindow.isDestroyed()) return;
    const [x, y] = mainWindow.getPosition();
    savedPos = { x, y };
    savePosition(x, y);
  });

  // Dynamically resize window to tightly wrap Yum's box or expanded panel so nothing underneath is blocked
  ipcMain.on('resize-window', (_event, dimensions) => {
    if (dimensions && typeof dimensions === 'object') {
      applyWindowDimensions(dimensions.width, dimensions.height);
    } else {
      applyWindowDimensions(currentWinWidth, currentWinHeight);
    }
  });

  ipcMain.on('minimize-window', () => {
    if (mainWindow && !mainWindow.isDestroyed()) {
      mainWindow.minimize();
    }
  });

  ipcMain.on('hide-window', () => {
    if (mainWindow && !mainWindow.isDestroyed()) {
      mainWindow.hide();
    }
  });

  ipcMain.on('close-app', () => {
    app.quit();
  });

  ipcMain.handle('get-bridge-token', () => {
    try {
      const tokenPath = path.join(getProjectRoot(), 'data', '.bridge_token');
      if (fs.existsSync(tokenPath)) {
        return fs.readFileSync(tokenPath, 'utf8').trim();
      }
    } catch (err) {
      console.warn('[Main] Error reading bridge token:', err);
    }
    return null;
  });

  ipcMain.handle('get-autostart-status', () => {
    try {
      return fs.existsSync(getAutostartFilePath());
    } catch (_) {
      return false;
    }
  });

  ipcMain.handle('toggle-autostart', async () => {
    const root = getProjectRoot();
    const script = path.join(root, 'setup_autostart.py');
    const pythonCmd = findPythonCommand();
    return new Promise((resolve) => {
      execFile(pythonCmd, [script, 'toggle'], { cwd: root, windowsHide: true }, () => {
        try {
          resolve(fs.existsSync(getAutostartFilePath()));
        } catch (_) {
          resolve(false);
        }
      });
    });
  });

  // Main HUD Product & Recovery IPCs
  ipcMain.handle('get-app-version', () => ({
    name: 'Yum AI Companion',
    version: getAppVersion(),
    channel: 'stable',
    platform: process.platform,
    os_name: getOsName(),
  }));

  ipcMain.handle('open-setup-wizard', () => {
    openSetupWizard({ mode: 'reconfigure' });
    return { ok: true };
  });

  ipcMain.handle('restart-engine', async () => {
    return restartPythonEngine();
  });

  ipcMain.handle('open-logs-folder', async () => {
    const err = await openLogsFolder();
    return { ok: !err, error: err || null };
  });

  ipcMain.handle('get-engine-status', async () => {
    const bridgeReachable = await checkBridgePort(8765);
    return {
      running: Boolean(pythonProcess && pythonProcess.pid),
      bridgeReachable,
      pid: pythonProcess ? pythonProcess.pid : null,
      restarting: engineRestarting,
      error: lastEngineError,
      version: getAppVersion(),
    };
  });

  // Setup Wizard IPCs
  ipcMain.handle('wizard:get-diagnostics', async () => {
    const res = await runSetupManager(['--check', '--json'], null, 25000);
    if (res.ok && res.data && typeof res.data === 'object') {
      if (!res.data.app) {
        res.data.app = { name: 'Yum AI Companion', version: getAppVersion(), channel: 'stable' };
      } else if (!res.data.app.version) {
        res.data.app.version = getAppVersion();
      }
      if (!res.data.platform) res.data.platform = process.platform;
      if (!res.data.os_name) res.data.os_name = getOsName();
      return res.data;
    }
    return buildFallbackDiagnostics(res.error);
  });

  ipcMain.handle('wizard:get-config', async () => {
    const res = await runSetupManager(['--get-config', '--json'], null, 12000);
    if (res.ok && res.data && typeof res.data === 'object') {
      return res.data;
    }
    return buildFallbackConfig();
  });

  ipcMain.handle('wizard:save-config', async (_event, payload) => {
    if (!payload || typeof payload !== 'object' || Array.isArray(payload)) {
      return { ok: false, error: 'Invalid configuration payload.' };
    }
    const res = await runSetupManager(['--save-config'], payload, 15000);
    if (res.ok && res.data) {
      return res.data;
    }
    return {
      ok: false,
      error: (res.data && (res.data.error || res.data.message)) || res.error || 'Failed to save configuration.',
    };
  });

  ipcMain.handle('wizard:test-provider', async (_event, payload) => {
    if (!payload || typeof payload !== 'object') {
      return { ok: false, provider: '', message: 'Invalid test payload.', models: [] };
    }
    const safePayload = {
      provider: String(payload.provider || ''),
      gemini_api_key: typeof payload.gemini_api_key === 'string' ? payload.gemini_api_key : '',
      ollama_url: typeof payload.ollama_url === 'string' ? payload.ollama_url : '',
    };
    const res = await runSetupManager(['--test-provider'], safePayload, 15000);
    if (res.data && typeof res.data === 'object') {
      return res.data;
    }
    return {
      ok: false,
      provider: safePayload.provider,
      message: res.error || 'Unable to run provider test.',
      models: [],
    };
  });

  ipcMain.handle('wizard:download-tts', async () => {
    if (ttsDownloadProcess && !ttsDownloadProcess.killed) {
      return { ok: false, message: 'A Kokoro model download is already in progress.' };
    }
    const projectRoot = getProjectRoot();
    const pythonCmd = findPythonCommand();
    const scriptPath = path.join(projectRoot, 'setup_manager.py');
    if (!fs.existsSync(scriptPath)) {
      return { ok: false, message: 'setup_manager.py not found.' };
    }

    return new Promise((resolve) => {
      let buffer = '';
      let lastError = '';
      let sawDone = false;

      const emitProgress = (evt) => {
        if (wizardWindow && !wizardWindow.isDestroyed()) {
          wizardWindow.webContents.send('wizard:tts-progress', evt);
        }
      };

      try {
        ttsDownloadProcess = spawn(pythonCmd, [scriptPath, '--download-tts'], {
          cwd: projectRoot,
          windowsHide: true,
          stdio: ['ignore', 'pipe', 'pipe'],
          env: { ...process.env, PYTHONUNBUFFERED: '1', PYTHONIOENCODING: 'utf-8' },
        });
      } catch (err) {
        resolve({ ok: false, message: `Unable to start Python: ${err.message}` });
        return;
      }

      const handleLine = (line) => {
        const trimmed = line.trim();
        if (!trimmed) return;
        try {
          const evt = JSON.parse(trimmed);
          if (evt.event === 'done') sawDone = true;
          if (evt.event === 'error') lastError = evt.message || 'Download error';
          emitProgress(evt);
        } catch (_) {}
      };

      ttsDownloadProcess.stdout.on('data', (chunk) => {
        buffer += chunk.toString('utf8');
        const lines = buffer.split(/\r?\n/);
        buffer = lines.pop() || '';
        for (const line of lines) handleLine(line);
      });

      ttsDownloadProcess.stderr.on('data', (chunk) => {
        const text = chunk.toString('utf8').trim();
        if (text) lastError = text.slice(0, 300);
      });

      ttsDownloadProcess.on('error', (err) => {
        ttsDownloadProcess = null;
        const msg = err.code === 'ENOENT'
          ? 'Python runtime not found. Install Python 3.11+ first.'
          : err.message;
        emitProgress({ event: 'error', message: msg });
        resolve({ ok: false, message: msg });
      });

      ttsDownloadProcess.on('close', (code) => {
        if (buffer.trim()) handleLine(buffer);
        ttsDownloadProcess = null;
        if (code === 0 && !lastError) {
          if (!sawDone) {
            emitProgress({ event: 'done', percent: 100, message: 'Kokoro models ready.' });
          }
          resolve({ ok: true });
        } else {
          const msg = lastError || `Model download failed (exit code ${code}).`;
          emitProgress({ event: 'error', message: msg });
          resolve({ ok: false, message: msg });
        }
      });
    });
  });

  ipcMain.handle('wizard:complete-and-launch', async (_event, options = {}) => {
    const shouldRestart = options.restartEngine !== false;
    if (shouldRestart) {
      await restartPythonEngine();
    } else if (!pythonProcess) {
      await spawnPythonEngine();
    }
    createMainWindow();
    if (wizardWindow && !wizardWindow.isDestroyed()) {
      wizardWindow.close();
    }
    return { ok: true };
  });

  ipcMain.on('wizard:close', () => {
    if (wizardWindow && !wizardWindow.isDestroyed()) {
      wizardWindow.close();
    }
  });

  ipcMain.on('wizard:minimize', () => {
    if (wizardWindow && !wizardWindow.isDestroyed()) {
      wizardWindow.minimize();
    }
  });

  ipcMain.handle('wizard:open-external', async (_event, url) => {
    if (typeof url !== 'string' || !url.trim()) {
      return { ok: false, error: 'Invalid URL.' };
    }
    try {
      const parsed = new URL(url.trim());
      if (parsed.protocol !== 'https:') {
        return { ok: false, error: 'Only https:// URLs are permitted.' };
      }
      await shell.openExternal(parsed.toString());
      return { ok: true };
    } catch (err) {
      return { ok: false, error: err.message || 'Invalid URL.' };
    }
  });

  // Overlay & Area Select IPCs
  ipcMain.on('overlay-empty', () => {
    if (overlayWindow && !overlayWindow.isDestroyed() && overlayWindow.isVisible()) {
      overlayWindow.hide();
    }
  });

  ipcMain.on('overlay-command', (_event, cmd) => {
    if (!cmd || typeof cmd !== 'object') return;
    console.log(`[Overlay] ${cmd.action}`);
    if (cmd.action === 'clear') {
      if (overlayWindow && !overlayWindow.isDestroyed()) {
        overlayWindow.webContents.send('overlay-command', cmd);
      }
      if (overlayClearTimer) clearTimeout(overlayClearTimer);
      overlayClearTimer = setTimeout(() => {
        overlayClearTimer = null;
        if (overlayWindow && !overlayWindow.isDestroyed()) overlayWindow.hide();
      }, 350);
      return;
    }

    if (overlayClearTimer) {
      clearTimeout(overlayClearTimer);
      overlayClearTimer = null;
    }
    const win = ensureOverlayWindow();
    const deliver = () => {
      if (win.isDestroyed()) return;
      const wasHidden = !win.isVisible();
      win.showInactive();
      win.setAlwaysOnTop(true, 'floating');
      win.setIgnoreMouseEvents(true, { forward: true });
      if (wasHidden) {
        setTimeout(() => {
          if (!win.isDestroyed()) {
            win.webContents.send('overlay-command', cmd);
          }
        }, 80);
      } else {
        win.webContents.send('overlay-command', cmd);
      }
    };
    if (win.webContents.isLoading()) {
      win.webContents.once('did-finish-load', deliver);
    } else {
      deliver();
    }
  });

  ipcMain.on('area-selected', (_event, rect) => {
    closeAreaSelectWindow();
    if (mainWindow && !mainWindow.isDestroyed() && rect && typeof rect === 'object') {
      mainWindow.webContents.send('area-ask', rect);
    }
  });

  ipcMain.on('area-cancel', () => {
    closeAreaSelectWindow();
  });

  screen.on('display-metrics-changed', () => {
    applyWindowDimensions(currentWinWidth, currentWinHeight);
  });
}

function createTray() {
  try {
    const icoPath = path.join(__dirname, 'assets', 'icon.ico');
    const tray16Path = path.join(__dirname, 'assets', 'tray-16.png');
    const trayPngPath = path.join(__dirname, 'assets', 'tray.png');
    const iconPngPath = path.join(__dirname, 'assets', 'icon.png');

    let trayIconPath = null;
    if (process.platform === 'win32') {
      trayIconPath = [icoPath, tray16Path, trayPngPath, iconPngPath].find((p) => fs.existsSync(p));
    } else {
      // On Linux/POSIX, never rely on .ico; prefer crisp PNG tray icons
      trayIconPath = [tray16Path, trayPngPath, iconPngPath].find((p) => fs.existsSync(p));
    }

    const trayImage = trayIconPath
      ? nativeImage.createFromPath(trayIconPath)
      : nativeImage.createEmpty();

    const version = getAppVersion();
    const wakeShortcutLabel = process.platform === 'win32'
      ? 'Wake Yum & Listen (Alt+Y / Win+Alt+Space)'
      : 'Wake Yum & Listen (Alt+Y / Super+Alt+Space)';
    tray = new Tray(trayImage);
    const contextMenu = Menu.buildFromTemplate([
      { label: `Yum AI Companion v${version}`, enabled: false },
      { type: 'separator' },
      {
        label: 'Summon / Toggle Chat (Ctrl+Shift+Space)',
        click: () => {
          const win = createMainWindow();
          if (win && !win.isDestroyed()) {
            win.webContents.send('toggle-quick-chat');
            win.focus();
          }
        }
      },
      {
        label: wakeShortcutLabel,
        click: () => {
          const win = createMainWindow();
          if (win && !win.isDestroyed()) {
            win.webContents.send('trigger-wake');
          }
        }
      },
      { label: 'Ask About Screen Area (Ctrl+Shift+A)', click: () => openAreaSelectWindow() },
      { type: 'separator' },
      {
        label: 'Setup Wizard...',
        click: () => openSetupWizard({ mode: 'reconfigure' })
      },
      {
        label: 'Restart AI Engine',
        click: () => {
          restartPythonEngine().catch((err) => console.error('[Main] Restart error:', err));
        }
      },
      {
        label: 'Open Logs Folder',
        click: () => {
          openLogsFolder();
        }
      },
      { type: 'separator' },
      ...(app.isPackaged ? [] : [{
        label: 'Toggle DevTools',
        click: () => {
          if (wizardWindow && !wizardWindow.isDestroyed() && wizardWindow.isFocused()) {
            wizardWindow.webContents.toggleDevTools();
          } else if (mainWindow && !mainWindow.isDestroyed()) {
            mainWindow.webContents.toggleDevTools();
          }
        }
      }]),
      {
        label: 'Quit Yum',
        click: () => {
          app.quit();
        }
      }
    ]);

    tray.setToolTip(`Yum AI Companion v${version}`);
    tray.setContextMenu(contextMenu);
  } catch (err) {
    console.warn('[Main] System tray initialization warning:', err);
  }
}

app.whenReady().then(async () => {
  registerIpcHandlers();
  createTray();

  const forceWizard = process.argv.includes('--setup') || process.argv.includes('--wizard');
  const needsSetup = forceWizard || isSetupNeededLocal();

  if (needsSetup) {
    console.log('[Main] Launching First-Run Setup Wizard.');
    openSetupWizard({ mode: forceWizard && !isSetupNeededLocal() ? 'reconfigure' : 'first-run' });
  } else {
    await spawnPythonEngine();
    createMainWindow();
  }

  // Register Global Hotkey: Ctrl+Shift+Space to toggle or summon Yum
  try {
    globalShortcut.register('CommandOrControl+Shift+Space', () => {
      if (mainWindow && !mainWindow.isDestroyed()) {
        mainWindow.webContents.send('toggle-quick-chat');
        mainWindow.focus();
      }
    });
  } catch (e) {
    console.warn('[Main] Shortcut register warning:', e);
  }

  // Wake Hotkeys: Alt+Y and Super+Alt+Space
  const wakeShortcuts = ['Alt+Y', 'Super+Alt+Space'];
  for (const sc of wakeShortcuts) {
    try {
      globalShortcut.register(sc, () => {
        if (mainWindow && !mainWindow.isDestroyed()) {
          mainWindow.webContents.send('trigger-wake');
        }
      });
    } catch (e) {
      console.warn(`[Main] ${sc} register warning:`, e);
    }
  }

  // Drag-a-Box to Ask Hotkey: Ctrl+Shift+A
  try {
    globalShortcut.register('CommandOrControl+Shift+A', () => {
      openAreaSelectWindow();
    });
  } catch (e) {
    console.warn('[Main] CommandOrControl+Shift+A register warning:', e);
  }

  app.on('activate', () => {
    if (BrowserWindow.getAllWindows().length === 0) {
      createMainWindow();
    }
  });
});

app.on('before-quit', (event) => {
  if (isQuitting) return;
  isQuitting = true;
  event.preventDefault();
  if (ttsDownloadProcess && !ttsDownloadProcess.killed) {
    try { ttsDownloadProcess.kill(); } catch (_) {}
    ttsDownloadProcess = null;
  }
  shutdownPythonGracefully().finally(() => {
    app.quit();
  });
});

app.on('will-quit', () => {
  globalShortcut.unregisterAll();
  if (pythonProcess && pythonProcess.pid) {
    killPythonEngine();
  }
});

app.on('window-all-closed', () => {
  if (process.platform !== 'darwin') {
    app.quit();
  }
});
