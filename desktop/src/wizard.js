/**
 * Yum AI Companion — First-Run Setup Wizard Controller
 * Communicates strictly through window.wizardAPI (sandboxed preload).
 */

const VOICE_PRESETS = {
  gemini: [
    { id: 'Aoede', label: 'Aoede (Warm, Clear)' },
    { id: 'Puck', label: 'Puck (Upbeat, Natural)' },
    { id: 'Charon', label: 'Charon (Deep, Calm)' },
    { id: 'Kore', label: 'Kore (Crisp, Neutral)' },
    { id: 'Fenrir', label: 'Fenrir (Bold, Expressive)' },
    { id: 'Leda', label: 'Leda (Soft, Friendly)' },
    { id: 'Orus', label: 'Orus (Steady, Direct)' },
    { id: 'Zephyr', label: 'Zephyr (Bright, Light)' },
  ],
  kokoro: [
    { id: 'bf_alice', label: 'bf_alice (British Female — Default)' },
    { id: 'af_heart', label: 'af_heart (American Female)' },
    { id: 'af_bella', label: 'af_bella (American Female)' },
    { id: 'af_sarah', label: 'af_sarah (American Female)' },
    { id: 'af_nicole', label: 'af_nicole (American Female)' },
    { id: 'am_adam', label: 'am_adam (American Male)' },
    { id: 'am_michael', label: 'am_michael (American Male)' },
    { id: 'bf_emma', label: 'bf_emma (British Female)' },
    { id: 'bm_george', label: 'bm_george (British Male)' },
  ],
  edge: [
    { id: 'en-US-AriaNeural', label: 'en-US-AriaNeural (US Female)' },
    { id: 'en-US-GuyNeural', label: 'en-US-GuyNeural (US Male)' },
    { id: 'en-US-JennyNeural', label: 'en-US-JennyNeural (US Female)' },
    { id: 'en-GB-SoniaNeural', label: 'en-GB-SoniaNeural (UK Female)' },
    { id: 'en-GB-RyanNeural', label: 'en-GB-RyanNeural (UK Male)' },
  ],
};

class YumSetupWizard {
  constructor() {
    this.api = window.wizardAPI;
    this.currentStep = 1;
    this.totalSteps = 5;
    this.mode = new URLSearchParams(window.location.search).get('mode') || 'first-run';

    this.diagnostics = null;
    this.platform = 'win32';
    this.osName = 'Windows';
    this.initialAutostart = false;
    this.geminiKeySet = false;
    this.geminiKeyMasked = '';
    this.isDownloadingTts = false;
    this.isSaving = false;

    this.state = {
      USER_NAME: '',
      LLM_PROVIDER: 'gemini_live',
      GEMINI_MODEL: 'gemini-3.5-flash-lite',
      GEMINI_LIVE_MODEL: 'gemini-4-live',
      OLLAMA_URL: 'http://127.0.0.1:11434/api/chat',
      OLLAMA_MODEL: 'qwen3.5:9b',
      OLLAMA_VISION_MODEL: 'qwen3-vl:8b',
      OLLAMA_EMBED_MODEL: 'nomic-embed-text:latest',
      TTS_PROVIDER: 'gemini',
      GEMINI_TTS_VOICE: 'Aoede',
      KOKORO_VOICE: 'bf_alice',
      EDGE_TTS_VOICE: 'en-US-AriaNeural',
      WHISPER_MODEL_SIZE: 'small.en',
      WHISPER_DEVICE: '',
      MIC_ENABLED: true,
      INPUT_DEVICE_NAME_HINT: '',
      OWW_ENABLED: true,
      MEMORY_ENABLED: true,
    };

    this.cacheDom();
    this.bindEvents();
    this.init();
  }

  cacheDom() {
    this.el = {
      titlebarVersion: document.getElementById('titlebar-version'),
      welcomeVersion: document.getElementById('welcome-version-badge'),
      modeLabel: document.getElementById('wizard-mode-label'),
      btnMinimize: document.getElementById('btn-minimize'),
      btnClose: document.getElementById('btn-close'),
      btnOpenLogs: document.getElementById('btn-open-logs'),
      stageScroll: document.getElementById('stage-scroll'),

      stepNavItems: Array.from(document.querySelectorAll('.step-nav-item')),
      stepPanels: Array.from(document.querySelectorAll('.step-panel')),

      btnBack: document.getElementById('btn-back'),
      btnSkip: document.getElementById('btn-skip'),
      btnNext: document.getElementById('btn-next'),
      btnLaunch: document.getElementById('btn-launch'),
      launchSpinner: document.getElementById('launch-spinner'),
      launchLabel: document.getElementById('launch-label'),
      footerStepCount: document.getElementById('footer-step-count'),

      // Step 1
      inputUserName: document.getElementById('input-user-name'),
      toggleAutostart: document.getElementById('toggle-autostart'),
      autostartToggleTitle: document.getElementById('autostart-toggle-title'),
      autostartToggleDesc: document.getElementById('autostart-toggle-desc'),

      // Step 2
      btnRescan: document.getElementById('btn-rescan'),
      rescanSpinner: document.getElementById('rescan-spinner'),
      rescanLabel: document.getElementById('rescan-label'),
      diagPython: document.getElementById('diag-python'),
      diagPackages: document.getElementById('diag-packages'),
      diagGpu: document.getElementById('diag-gpu'),
      diagOllama: document.getElementById('diag-ollama'),
      diagKokoro: document.getElementById('diag-kokoro'),
      diagAudio: document.getElementById('diag-audio'),
      diagLinuxToolsBox: document.getElementById('diag-linux-tools-box'),
      diagLinuxToolsBadge: document.getElementById('diag-linux-tools-badge'),
      diagLinuxToolsPills: document.getElementById('diag-linux-tools-pills'),
      diagLinuxToolsHint: document.getElementById('diag-linux-tools-hint'),
      diagRecoveryBox: document.getElementById('diag-recovery-box'),
      diagRecoveryTitle: document.getElementById('diag-recovery-title'),
      diagRecoveryBody: document.getElementById('diag-recovery-body'),
      diagRecoveryActions: document.getElementById('diag-recovery-actions'),

      // Step 3
      cardGemini: document.getElementById('card-provider-gemini'),
      cardOllama: document.getElementById('card-provider-ollama'),
      panelGemini: document.getElementById('panel-gemini'),
      panelOllama: document.getElementById('panel-ollama'),
      geminiModeBtns: Array.from(document.querySelectorAll('[data-gemini-mode]')),
      inputGeminiKey: document.getElementById('input-gemini-key'),
      geminiKeySavedBadge: document.getElementById('gemini-key-saved-badge'),
      btnToggleKey: document.getElementById('btn-toggle-key'),
      btnOpenAiStudio: document.getElementById('btn-open-aistudio'),
      inputGeminiLiveModel: document.getElementById('input-gemini-live-model'),
      inputGeminiModel: document.getElementById('input-gemini-model'),
      btnTestGemini: document.getElementById('btn-test-gemini'),
      geminiTestResult: document.getElementById('gemini-test-result'),

      inputOllamaUrl: document.getElementById('input-ollama-url'),
      btnTestOllama: document.getElementById('btn-test-ollama'),
      ollamaTestResult: document.getElementById('ollama-test-result'),
      ollamaModelsWrap: document.getElementById('ollama-models-wrap'),
      ollamaModelsList: document.getElementById('ollama-models-list'),
      ollamaModelOptions: document.getElementById('ollama-model-options'),
      inputOllamaModel: document.getElementById('input-ollama-model'),
      inputOllamaVision: document.getElementById('input-ollama-vision'),
      inputOllamaEmbed: document.getElementById('input-ollama-embed'),
      selectWhisperSize: document.getElementById('select-whisper-size'),
      whisperRecHint: document.getElementById('whisper-rec-hint'),
      ollamaPullCmd: document.getElementById('ollama-pull-cmd'),
      btnCopyPull: document.getElementById('btn-copy-pull'),

      // Step 4
      toggleMic: document.getElementById('toggle-mic-enabled'),
      micDeviceGroup: document.getElementById('mic-device-group'),
      selectMicDevice: document.getElementById('select-mic-device'),
      ttsProviderBtns: Array.from(document.querySelectorAll('[data-tts-provider]')),
      selectTtsVoice: document.getElementById('select-tts-voice'),
      kokoroBox: document.getElementById('kokoro-download-card'),
      kokoroTitle: document.getElementById('kokoro-status-title'),
      kokoroDesc: document.getElementById('kokoro-status-desc'),
      btnDownloadKokoro: document.getElementById('btn-download-kokoro'),
      kokoroProgressWrap: document.getElementById('kokoro-progress-wrap'),
      kokoroProgressBar: document.getElementById('kokoro-progress-bar'),
      kokoroProgressFile: document.getElementById('kokoro-progress-file'),
      kokoroProgressPct: document.getElementById('kokoro-progress-pct'),
      toggleOww: document.getElementById('toggle-oww-enabled'),
      owwDesc: document.getElementById('oww-desc'),
      toggleMemory: document.getElementById('toggle-memory-enabled'),

      // Step 5
      shortcutWakeMod: document.getElementById('shortcut-wake-mod'),
      revProfile: document.getElementById('rev-profile'),
      revBrain: document.getElementById('rev-brain'),
      revVoice: document.getElementById('rev-voice'),
      revMic: document.getElementById('rev-mic'),
      revFeatures: document.getElementById('rev-features'),
      revAutostartLabel: document.getElementById('rev-autostart-label'),
      revAutostart: document.getElementById('rev-autostart'),
      saveErrorBanner: document.getElementById('save-error-banner'),
    };
  }

  bindEvents() {
    this.el.btnMinimize.addEventListener('click', () => this.api && this.api.minimizeWindow());
    this.el.btnClose.addEventListener('click', () => this.api && this.api.closeWindow());
    this.el.btnOpenLogs.addEventListener('click', () => this.api && this.api.openLogsFolder());

    // Stepper clicks
    this.el.stepNavItems.forEach((btn) => {
      btn.addEventListener('click', () => {
        const target = Number(btn.getAttribute('data-step'));
        if (target >= 1 && target <= this.totalSteps) {
          this.goToStep(target);
        }
      });
    });

    // Footer buttons
    this.el.btnBack.addEventListener('click', () => this.goToStep(this.currentStep - 1));
    this.el.btnNext.addEventListener('click', () => this.goToStep(this.currentStep + 1));
    this.el.btnSkip.addEventListener('click', () => this.handleSkip());
    this.el.btnLaunch.addEventListener('click', () => this.handleSaveAndLaunch());

    // Keyboard shortcuts (Alt+ArrowLeft / Alt+ArrowRight)
    window.addEventListener('keydown', (e) => {
      if (e.altKey && e.key === 'ArrowRight' && this.currentStep < this.totalSteps) {
        e.preventDefault();
        this.goToStep(this.currentStep + 1);
      } else if (e.altKey && e.key === 'ArrowLeft' && this.currentStep > 1) {
        e.preventDefault();
        this.goToStep(this.currentStep - 1);
      }
    });

    // Step 2: Rescan
    this.el.btnRescan.addEventListener('click', () => this.runDiagnostics());

    // Step 3: Provider cards
    this.el.cardGemini.addEventListener('click', () => {
      if (this.state.LLM_PROVIDER === 'ollama') {
        this.state.LLM_PROVIDER = 'gemini_live';
      }
      this.syncProviderUI();
    });

    this.el.cardOllama.addEventListener('click', () => {
      this.state.LLM_PROVIDER = 'ollama';
      this.syncProviderUI();
    });

    this.el.geminiModeBtns.forEach((btn) => {
      btn.addEventListener('click', () => {
        this.state.LLM_PROVIDER = btn.getAttribute('data-gemini-mode') || 'gemini_live';
        this.syncProviderUI();
      });
    });

    this.el.btnToggleKey.addEventListener('click', () => {
      const isPass = this.el.inputGeminiKey.type === 'password';
      this.el.inputGeminiKey.type = isPass ? 'text' : 'password';
      this.el.btnToggleKey.textContent = isPass ? 'Hide' : 'Show';
    });

    this.el.btnOpenAiStudio.addEventListener('click', () => {
      if (this.api) this.api.openExternal('https://aistudio.google.com/apikey');
    });

    this.el.btnTestGemini.addEventListener('click', () => this.testGemini());
    this.el.btnTestOllama.addEventListener('click', () => this.testOllama());

    this.el.inputOllamaModel.addEventListener('input', () => this.updateOllamaPullCmd());
    this.el.btnCopyPull.addEventListener('click', () => {
      const cmd = this.el.ollamaPullCmd.textContent || '';
      if (!cmd) return;
      navigator.clipboard.writeText(cmd).then(() => {
        this.el.btnCopyPull.textContent = 'Copied';
        setTimeout(() => {
          this.el.btnCopyPull.textContent = 'Copy';
        }, 1600);
      }).catch(() => {});
    });

    // Step 4: Mic & TTS
    this.el.toggleMic.addEventListener('change', () => {
      this.state.MIC_ENABLED = this.el.toggleMic.checked;
      this.el.micDeviceGroup.classList.toggle('dimmed', !this.state.MIC_ENABLED);
    });

    this.el.ttsProviderBtns.forEach((btn) => {
      btn.addEventListener('click', () => {
        const nextProvider = btn.getAttribute('data-tts-provider');
        if (!nextProvider) return;
        this.captureCurrentTtsVoice();
        this.state.TTS_PROVIDER = nextProvider;
        this.syncTtsUI();
      });
    });

    this.el.selectTtsVoice.addEventListener('change', () => {
      this.captureCurrentTtsVoice();
    });

    this.el.btnDownloadKokoro.addEventListener('click', () => this.startKokoroDownload());

    if (this.api && this.api.onTtsProgress) {
      this.api.onTtsProgress((evt) => this.handleTtsProgress(evt));
    }
  }

  async init() {
    if (this.mode === 'reconfigure') {
      this.el.modeLabel.textContent = 'Reconfigure Settings';
    } else {
      this.el.modeLabel.textContent = 'First-Run Onboarding';
    }

    this.updateStepUI();

    if (!this.api) return;

    // Fetch version, autostart, config, and diagnostics in parallel
    const [versionInfo, autostartEnabled, cfgRes] = await Promise.all([
      this.api.getAppVersion().catch(() => ({ version: '1.0.0' })),
      this.api.getAutostartStatus().catch(() => false),
      this.api.getConfig().catch(() => null),
    ]);

    const ver = (versionInfo && versionInfo.version) || '1.0.0';
    this.el.titlebarVersion.textContent = `v${ver}`;
    this.el.welcomeVersion.textContent = `v${ver}`;
    if (versionInfo && versionInfo.platform) {
      this.applyPlatformCopy(versionInfo.platform, versionInfo.os_name);
    }

    this.initialAutostart = Boolean(autostartEnabled);
    this.el.toggleAutostart.checked = this.initialAutostart;

    if (cfgRes && cfgRes.config) {
      this.applyLoadedConfig(cfgRes.config);
    } else {
      this.syncProviderUI();
      this.syncTtsUI();
    }

    // Run system diagnostics in background so Step 2 is ready when user gets there
    this.runDiagnostics();
  }

  applyLoadedConfig(cfg) {
    this.state.USER_NAME = cfg.USER_NAME || '';
    this.state.LLM_PROVIDER = cfg.LLM_PROVIDER || 'gemini_live';
    this.state.GEMINI_MODEL = cfg.GEMINI_MODEL || 'gemini-3.5-flash-lite';
    this.state.GEMINI_LIVE_MODEL = cfg.GEMINI_LIVE_MODEL || 'gemini-4-live';
    this.state.OLLAMA_URL = cfg.OLLAMA_URL || 'http://127.0.0.1:11434/api/chat';
    this.state.OLLAMA_MODEL = cfg.OLLAMA_MODEL || 'qwen3.5:9b';
    this.state.OLLAMA_VISION_MODEL = cfg.OLLAMA_VISION_MODEL || 'qwen3-vl:8b';
    this.state.OLLAMA_EMBED_MODEL = cfg.OLLAMA_EMBED_MODEL || 'nomic-embed-text:latest';
    this.state.TTS_PROVIDER = cfg.TTS_PROVIDER || 'gemini';
    this.state.GEMINI_TTS_VOICE = cfg.GEMINI_TTS_VOICE || 'Aoede';
    this.state.KOKORO_VOICE = cfg.KOKORO_VOICE || 'bf_alice';
    this.state.EDGE_TTS_VOICE = cfg.EDGE_TTS_VOICE || 'en-US-AriaNeural';
    this.state.WHISPER_MODEL_SIZE = cfg.WHISPER_MODEL_SIZE || 'small.en';
    this.state.WHISPER_DEVICE = cfg.WHISPER_DEVICE || '';
    this.state.MIC_ENABLED = cfg.MIC_ENABLED !== false;
    this.state.INPUT_DEVICE_NAME_HINT = cfg.INPUT_DEVICE_NAME_HINT || '';
    this.state.OWW_ENABLED = cfg.OWW_ENABLED !== false;
    this.state.MEMORY_ENABLED = cfg.MEMORY_ENABLED !== false;

    this.geminiKeySet = Boolean(cfg.GEMINI_API_KEY_SET);
    this.geminiKeyMasked = cfg.GEMINI_API_KEY_MASKED || '';

    // Populate inputs
    this.el.inputUserName.value = this.state.USER_NAME;
    this.el.inputGeminiLiveModel.value = this.state.GEMINI_LIVE_MODEL;
    this.el.inputGeminiModel.value = this.state.GEMINI_MODEL;
    this.el.inputOllamaUrl.value = this.state.OLLAMA_URL;
    this.el.inputOllamaModel.value = this.state.OLLAMA_MODEL;
    this.el.inputOllamaVision.value = this.state.OLLAMA_VISION_MODEL;
    this.el.inputOllamaEmbed.value = this.state.OLLAMA_EMBED_MODEL;
    if (this.state.WHISPER_MODEL_SIZE) {
      const hasWhisperOpt = Array.from(this.el.selectWhisperSize.options).some(
        (o) => o.value === this.state.WHISPER_MODEL_SIZE
      );
      if (!hasWhisperOpt) {
        const customOpt = document.createElement('option');
        customOpt.value = this.state.WHISPER_MODEL_SIZE;
        customOpt.textContent = `${this.state.WHISPER_MODEL_SIZE} (custom)`;
        this.el.selectWhisperSize.appendChild(customOpt);
      }
      this.el.selectWhisperSize.value = this.state.WHISPER_MODEL_SIZE;
    }
    this.el.toggleMic.checked = this.state.MIC_ENABLED;
    this.el.micDeviceGroup.classList.toggle('dimmed', !this.state.MIC_ENABLED);
    this.el.toggleOww.checked = this.state.OWW_ENABLED;
    this.el.toggleMemory.checked = this.state.MEMORY_ENABLED;

    if (this.geminiKeySet) {
      this.el.geminiKeySavedBadge.classList.remove('hidden');
      this.el.inputGeminiKey.placeholder = `Saved key: ${this.geminiKeyMasked || 'AIza••••'} (leave blank to keep)`;
    } else {
      this.el.geminiKeySavedBadge.classList.add('hidden');
      this.el.inputGeminiKey.placeholder = 'Paste your Gemini API key (AIza...)';
    }

    this.updateOllamaPullCmd();
    this.syncProviderUI();
    this.syncTtsUI();
  }

  captureFormState() {
    this.state.USER_NAME = (this.el.inputUserName.value || '').trim();
    this.state.GEMINI_LIVE_MODEL = (this.el.inputGeminiLiveModel.value || '').trim() || 'gemini-4-live';
    this.state.GEMINI_MODEL = (this.el.inputGeminiModel.value || '').trim() || 'gemini-3.5-flash-lite';
    this.state.OLLAMA_URL = (this.el.inputOllamaUrl.value || '').trim() || 'http://127.0.0.1:11434/api/chat';
    this.state.OLLAMA_MODEL = (this.el.inputOllamaModel.value || '').trim() || 'qwen3.5:9b';
    this.state.OLLAMA_VISION_MODEL = (this.el.inputOllamaVision.value || '').trim() || 'qwen3-vl:8b';
    this.state.OLLAMA_EMBED_MODEL = (this.el.inputOllamaEmbed.value || '').trim() || 'nomic-embed-text:latest';
    this.state.WHISPER_MODEL_SIZE = this.el.selectWhisperSize.value || 'small.en';
    this.state.MIC_ENABLED = this.el.toggleMic.checked;
    this.state.INPUT_DEVICE_NAME_HINT = this.el.selectMicDevice.value || '';
    this.state.OWW_ENABLED = this.el.toggleOww.checked;
    this.state.MEMORY_ENABLED = this.el.toggleMemory.checked;
    this.captureCurrentTtsVoice();
  }

  captureCurrentTtsVoice() {
    const selected = this.el.selectTtsVoice.value;
    if (!selected) return;
    if (this.state.TTS_PROVIDER === 'gemini') {
      this.state.GEMINI_TTS_VOICE = selected;
    } else if (this.state.TTS_PROVIDER === 'kokoro') {
      this.state.KOKORO_VOICE = selected;
    } else if (this.state.TTS_PROVIDER === 'edge') {
      this.state.EDGE_TTS_VOICE = selected;
    }
  }

  goToStep(step) {
    if (step < 1 || step > this.totalSteps) return;
    this.captureFormState();
    this.currentStep = step;
    this.updateStepUI();
    if (this.currentStep === 2 && !this.diagnostics) {
      this.runDiagnostics();
    }
    if (this.currentStep === 5) {
      this.renderReviewSummary();
    }
    if (this.el.stageScroll) {
      this.el.stageScroll.scrollTop = 0;
    }
  }

  updateStepUI() {
    this.el.stepNavItems.forEach((btn) => {
      const s = Number(btn.getAttribute('data-step'));
      btn.classList.toggle('active', s === this.currentStep);
      btn.classList.toggle('completed', s < this.currentStep);
      if (s === this.currentStep) {
        btn.setAttribute('aria-current', 'step');
      } else {
        btn.removeAttribute('aria-current');
      }
    });

    this.el.stepPanels.forEach((panel) => {
      const s = Number(panel.getAttribute('data-step-panel'));
      panel.classList.toggle('active', s === this.currentStep);
    });

    this.el.footerStepCount.textContent = `Step ${this.currentStep} of ${this.totalSteps}`;
    this.el.btnBack.classList.toggle('hidden', this.currentStep === 1);
    this.el.btnSkip.classList.toggle('hidden', this.mode !== 'reconfigure' && this.currentStep !== this.totalSteps);
    this.el.btnNext.classList.toggle('hidden', this.currentStep === this.totalSteps);
    this.el.btnLaunch.classList.toggle('hidden', this.currentStep !== this.totalSteps);
  }

  setDiagCard(cardEl, statusClass, badgeText, detailText) {
    if (!cardEl) return;
    const badge = cardEl.querySelector('[data-badge]');
    const detail = cardEl.querySelector('[data-detail]');
    if (badge) {
      badge.className = `status-badge ${statusClass}`;
      badge.textContent = badgeText;
    }
    if (detail) {
      detail.textContent = detailText;
    }
  }

  async runDiagnostics() {
    if (!this.api) return;
    this.el.btnRescan.disabled = true;
    this.el.rescanSpinner.classList.remove('hidden');
    this.el.rescanLabel.textContent = 'Scanning...';

    const cards = [
      this.el.diagPython,
      this.el.diagPackages,
      this.el.diagGpu,
      this.el.diagOllama,
      this.el.diagKokoro,
      this.el.diagAudio,
    ];
    cards.forEach((c) => this.setDiagCard(c, 'pending', 'Scanning', 'Checking...'));

    try {
      const diag = await this.api.getDiagnostics();
      this.diagnostics = diag;
      this.renderDiagnostics(diag);
    } catch (err) {
      this.setDiagCard(this.el.diagPython, 'error', 'Error', String(err.message || err));
    } finally {
      this.el.btnRescan.disabled = false;
      this.el.rescanSpinner.classList.add('hidden');
      this.el.rescanLabel.textContent = 'Re-scan';
    }
  }

  applyPlatformCopy(platform, osName) {
    this.platform = platform || this.platform || 'win32';
    this.osName = osName || (this.platform === 'linux' ? 'Linux' : (this.platform === 'darwin' ? 'macOS' : 'Windows'));
    const isLinux = this.platform === 'linux';
    const isMac = this.platform === 'darwin';

    if (this.el.autostartToggleTitle) {
      this.el.autostartToggleTitle.textContent = isLinux
        ? 'Launch Yum on system sign-in'
        : (isMac ? 'Launch Yum on macOS login' : 'Launch Yum when Windows starts');
    }
    if (this.el.autostartToggleDesc) {
      this.el.autostartToggleDesc.textContent = isLinux
        ? 'Creates an XDG autostart entry (~/.config/autostart) to start Yum on login.'
        : 'Automatically starts Yum silently in the background on sign-in.';
    }
    if (this.el.shortcutWakeMod) {
      this.el.shortcutWakeMod.textContent = isLinux ? 'Super' : (isMac ? 'Cmd' : 'Win');
    }
    if (this.el.revAutostartLabel) {
      this.el.revAutostartLabel.textContent = isLinux ? 'Login Auto-Start' : 'Windows Auto-Start';
    }
  }

  renderDiagnostics(d) {
    if (!d) return;

    if (d.platform) {
      this.applyPlatformCopy(d.platform, d.os_name);
    }

    if (d.app && d.app.version) {
      this.el.titlebarVersion.textContent = `v${d.app.version}`;
      this.el.welcomeVersion.textContent = `v${d.app.version}`;
    }

    // 1. Python
    const py = d.python || {};
    if (py.ok) {
      this.setDiagCard(this.el.diagPython, 'ok', `Python ${py.version || ''}`.trim(), py.executable || 'Ready');
    } else {
      this.setDiagCard(this.el.diagPython, 'error', 'Missing', py.error || 'Python 3.11+ not detected.');
    }

    // 2. Packages
    const pkg = d.packages || {};
    const missing = Array.isArray(pkg.missing) ? pkg.missing : [];
    const installed = Array.isArray(pkg.installed) ? pkg.installed : [];
    if (!py.ok) {
      this.setDiagCard(this.el.diagPackages, 'error', 'Unavailable', 'Install Python first to verify packages.');
    } else if (pkg.ok) {
      this.setDiagCard(this.el.diagPackages, 'ok', `${installed.length} Ready`, 'All core Python dependencies are installed.');
    } else {
      const preview = missing.slice(0, 4).join(', ') + (missing.length > 4 ? ` +${missing.length - 4} more` : '');
      this.setDiagCard(this.el.diagPackages, 'warn', `${missing.length} Missing`, `Missing: ${preview}`);
    }

    // 3. Hardware / CUDA
    const hw = d.hardware || {};
    if (hw.cuda_available) {
      this.setDiagCard(
        this.el.diagGpu,
        'ok',
        'CUDA GPU',
        `Recommended Whisper: ${hw.whisper_recommended_model || 'distil-large-v3.5'} (${hw.whisper_recommended_device || 'cuda'})`
      );
      this.el.whisperRecHint.textContent = `CUDA GPU detected — recommended: ${hw.whisper_recommended_model || 'distil-large-v3.5'}.`;
    } else {
      this.setDiagCard(
        this.el.diagGpu,
        'pending',
        'CPU Mode',
        `Recommended Whisper: ${hw.whisper_recommended_model || 'small.en'} (CPU)`
      );
      this.el.whisperRecHint.textContent = 'No CUDA GPU detected — small.en is recommended for fast CPU transcription.';
    }

    // 4. Ollama
    const ol = d.ollama || {};
    const olModels = Array.isArray(ol.models) ? ol.models : [];
    if (ol.reachable) {
      this.setDiagCard(
        this.el.diagOllama,
        'ok',
        `${olModels.length} Models`,
        olModels.length > 0 ? `Running (${olModels.slice(0, 3).join(', ')})` : 'Server reachable, no models pulled yet.'
      );
      this.renderOllamaModelChips(olModels);
    } else {
      this.setDiagCard(this.el.diagOllama, 'pending', 'Offline', 'Optional for Gemini Live. Start Ollama to run locally.');
    }

    // 5. Kokoro TTS
    const tts = d.tts_models || {};
    if (tts.kokoro_ready) {
      const mb = tts.total_mb ? ` (${Math.round(tts.total_mb)} MB)` : '';
      this.setDiagCard(this.el.diagKokoro, 'ok', 'Ready', `Local Kokoro neural voice models installed${mb}.`);
    } else {
      this.setDiagCard(this.el.diagKokoro, 'pending', 'Not Installed', 'Optional — downloadable in Step 4 (~354 MB).');
    }
    this.syncKokoroBox();

    // 6. Audio / Microphones
    const aud = d.audio || {};
    const devices = Array.isArray(aud.input_devices) ? aud.input_devices : [];
    if (aud.ok && devices.length > 0) {
      this.setDiagCard(this.el.diagAudio, 'ok', `${devices.length} Found`, `Detected: ${devices[0].name}`);
    } else {
      this.setDiagCard(this.el.diagAudio, 'warn', 'No Mic', 'No input device detected. Text chat still works.');
    }
    this.populateMicDropdown(devices);

    // Wake word hint
    if (d.wake_word && d.wake_word.custom_model_exists) {
      this.el.owwDesc.textContent = 'Custom "Hey Yum" wake word model detected and ready offline.';
    }

    // Optional Linux desktop helper tools summary
    this.renderLinuxTools(d);

    // Recovery guidance callout
    this.renderRecoveryGuidance(py, pkg, missing);
  }

  renderLinuxTools(d) {
    if (!this.el.diagLinuxToolsBox) return;
    if ((d.platform || this.platform) !== 'linux' || !d.linux_tools) {
      this.el.diagLinuxToolsBox.classList.add('hidden');
      return;
    }

    const raw = d.linux_tools;
    const entries = [];
    if (Array.isArray(raw)) {
      raw.forEach((item) => {
        if (typeof item === 'string') entries.push([item, true]);
        else if (item && item.name) entries.push([item.name, Boolean(item.available || item.ok || item.installed)]);
      });
    } else if (typeof raw === 'object') {
      if (Array.isArray(raw.available) || Array.isArray(raw.missing)) {
        (raw.available || []).forEach((n) => entries.push([n, true]));
        (raw.missing || []).forEach((n) => entries.push([n, false]));
      } else {
        Object.entries(raw).forEach(([name, val]) => {
          const ok = typeof val === 'boolean' ? val : Boolean(val && (val.available || val.ok || val.installed));
          entries.push([name, ok]);
        });
      }
    }

    if (entries.length === 0) {
      this.el.diagLinuxToolsBox.classList.add('hidden');
      return;
    }

    const foundCount = entries.filter(([, ok]) => ok).length;
    this.el.diagLinuxToolsBadge.className = `status-badge ${foundCount > 0 ? 'ok' : 'pending'}`;
    this.el.diagLinuxToolsBadge.textContent = `${foundCount}/${entries.length} Found`;

    this.el.diagLinuxToolsPills.innerHTML = '';
    entries.forEach(([name, ok]) => {
      const span = document.createElement('span');
      span.className = `tool-pill ${ok ? 'ok' : ''}`;
      span.textContent = ok ? `✓ ${name}` : name;
      this.el.diagLinuxToolsPills.appendChild(span);
    });

    this.el.diagLinuxToolsBox.classList.remove('hidden');
  }

  renderRecoveryGuidance(py, pkg, missing) {
    this.el.diagRecoveryActions.innerHTML = '';
    const isLinux = this.platform === 'linux';
    const setupCmd = isLinux ? './setup.sh' : 'setup.bat';

    if (!py.ok) {
      this.el.diagRecoveryTitle.textContent = isLinux
        ? 'Python 3.10+ Runtime Not Detected'
        : 'Python 3.11+ Runtime Not Detected';
      this.el.diagRecoveryBody.textContent = isLinux
        ? 'Yum needs Python 3.10 or newer (python3) to run its AI engine. Install python3 and python3-venv via your package manager, then run ./setup.sh in the Yum folder and click Re-scan.'
        : 'Yum needs Python 3.11 or newer to run its AI engine. Install Python (check "Add Python to PATH"), then run setup.bat in the Yum folder and click Re-scan.';
      if (isLinux) {
        const btnCopySetup = document.createElement('button');
        btnCopySetup.type = 'button';
        btnCopySetup.className = 'btn btn-secondary btn-sm';
        btnCopySetup.textContent = 'Copy ./setup.sh command';
        btnCopySetup.addEventListener('click', () => {
          navigator.clipboard.writeText('chmod +x setup.sh && ./setup.sh').then(() => {
            btnCopySetup.textContent = 'Copied!';
            setTimeout(() => { btnCopySetup.textContent = 'Copy ./setup.sh command'; }, 1600);
          }).catch(() => {});
        });
        this.el.diagRecoveryActions.appendChild(btnCopySetup);
      } else {
        const btnPy = document.createElement('button');
        btnPy.type = 'button';
        btnPy.className = 'btn btn-secondary btn-sm';
        btnPy.textContent = 'Download Python 3.11+ ↗';
        btnPy.addEventListener('click', () => this.api && this.api.openExternal('https://www.python.org/downloads/'));
        this.el.diagRecoveryActions.appendChild(btnPy);
      }
      this.el.diagRecoveryBox.classList.remove('hidden');
      return;
    }

    if (!pkg.ok && missing.length > 0) {
      this.el.diagRecoveryTitle.textContent = 'Some Python Dependencies Are Missing';
      this.el.diagRecoveryBody.textContent =
        `Run ${setupCmd} or "pip install -r requirements.txt" in the Yum folder to install missing packages (${missing.join(', ')}), then click Re-scan.`;
      const btnCopy = document.createElement('button');
      btnCopy.type = 'button';
      btnCopy.className = 'btn btn-secondary btn-sm';
      btnCopy.textContent = isLinux ? 'Copy ./setup.sh command' : 'Copy pip install command';
      btnCopy.addEventListener('click', () => {
        const cmd = isLinux ? './setup.sh' : 'pip install -r requirements.txt';
        navigator.clipboard.writeText(cmd).then(() => {
          btnCopy.textContent = 'Copied!';
          setTimeout(() => { btnCopy.textContent = isLinux ? 'Copy ./setup.sh command' : 'Copy pip install command'; }, 1600);
        }).catch(() => {});
      });
      this.el.diagRecoveryActions.appendChild(btnCopy);
      this.el.diagRecoveryBox.classList.remove('hidden');
      return;
    }

    this.el.diagRecoveryBox.classList.add('hidden');
  }

  populateMicDropdown(devices) {
    const currentHint = this.state.INPUT_DEVICE_NAME_HINT || '';
    this.el.selectMicDevice.innerHTML = '';

    const defaultOpt = document.createElement('option');
    defaultOpt.value = '';
    defaultOpt.textContent = 'System Default';
    this.el.selectMicDevice.appendChild(defaultOpt);

    const seenNames = new Set();
    devices.forEach((dev) => {
      const name = String(dev.name || '').trim();
      if (!name || seenNames.has(name)) return;
      seenNames.add(name);
      const opt = document.createElement('option');
      opt.value = name;
      opt.textContent = name;
      if (currentHint && name.toLowerCase().includes(currentHint.toLowerCase())) {
        opt.selected = true;
      }
      this.el.selectMicDevice.appendChild(opt);
    });

    if (currentHint && this.el.selectMicDevice.value === '') {
      const customOpt = document.createElement('option');
      customOpt.value = currentHint;
      customOpt.textContent = `${currentHint} (saved)`;
      customOpt.selected = true;
      this.el.selectMicDevice.appendChild(customOpt);
    }
  }

  syncProviderUI() {
    const isOllama = this.state.LLM_PROVIDER === 'ollama';
    this.el.cardGemini.classList.toggle('active', !isOllama);
    this.el.cardGemini.setAttribute('aria-checked', String(!isOllama));
    this.el.cardOllama.classList.toggle('active', isOllama);
    this.el.cardOllama.setAttribute('aria-checked', String(isOllama));

    this.el.panelGemini.classList.toggle('hidden', isOllama);
    this.el.panelOllama.classList.toggle('hidden', !isOllama);

    const activeGeminiMode = this.state.LLM_PROVIDER === 'gemini' ? 'gemini' : 'gemini_live';
    this.el.geminiModeBtns.forEach((btn) => {
      const isActive = btn.getAttribute('data-gemini-mode') === activeGeminiMode;
      btn.classList.toggle('active', isActive);
      btn.setAttribute('aria-pressed', String(isActive));
    });
  }

  updateOllamaPullCmd() {
    const chatModel = (this.el.inputOllamaModel.value || 'qwen3.5:9b').trim();
    this.el.ollamaPullCmd.textContent = `ollama pull ${chatModel}`;
  }

  renderOllamaModelChips(models) {
    if (!Array.isArray(models) || models.length === 0) {
      this.el.ollamaModelsWrap.classList.add('hidden');
      return;
    }
    this.el.ollamaModelsWrap.classList.remove('hidden');
    this.el.ollamaModelsList.innerHTML = '';
    this.el.ollamaModelOptions.innerHTML = '';

    models.forEach((name) => {
      const opt = document.createElement('option');
      opt.value = name;
      this.el.ollamaModelOptions.appendChild(opt);

      const chip = document.createElement('button');
      chip.type = 'button';
      chip.className = 'model-chip';
      chip.textContent = name;
      chip.addEventListener('click', () => {
        this.el.inputOllamaModel.value = name;
        this.state.OLLAMA_MODEL = name;
        this.updateOllamaPullCmd();
      });
      this.el.ollamaModelsList.appendChild(chip);
    });
  }

  async testGemini() {
    if (!this.api) return;
    this.captureFormState();
    const enteredKey = (this.el.inputGeminiKey.value || '').trim();
    const provider = this.state.LLM_PROVIDER === 'gemini' ? 'gemini' : 'gemini_live';

    this.el.btnTestGemini.disabled = true;
    this.el.geminiTestResult.className = 'test-feedback';
    this.el.geminiTestResult.textContent = 'Testing Gemini API connection...';

    try {
      const res = await this.api.testProvider({
        provider,
        gemini_api_key: enteredKey,
        ollama_url: '',
      });
      if (res && res.ok) {
        this.el.geminiTestResult.className = 'test-feedback ok';
        this.el.geminiTestResult.textContent = res.message || 'Connected to Gemini successfully.';
      } else {
        this.el.geminiTestResult.className = 'test-feedback error';
        this.el.geminiTestResult.textContent = (res && res.message) || 'Connection test failed.';
      }
    } catch (err) {
      this.el.geminiTestResult.className = 'test-feedback error';
      this.el.geminiTestResult.textContent = err.message || 'Connection test failed.';
    } finally {
      this.el.btnTestGemini.disabled = false;
    }
  }

  async testOllama() {
    if (!this.api) return;
    this.captureFormState();
    this.el.btnTestOllama.disabled = true;
    this.el.ollamaTestResult.className = 'test-feedback';
    this.el.ollamaTestResult.textContent = 'Connecting to Ollama...';

    try {
      const res = await this.api.testProvider({
        provider: 'ollama',
        gemini_api_key: '',
        ollama_url: this.state.OLLAMA_URL,
      });
      if (res && res.ok) {
        const models = Array.isArray(res.models) ? res.models : [];
        this.el.ollamaTestResult.className = 'test-feedback ok';
        this.el.ollamaTestResult.textContent = res.message || `Connected (${models.length} models found).`;
        if (models.length > 0) {
          this.renderOllamaModelChips(models);
        }
      } else {
        this.el.ollamaTestResult.className = 'test-feedback error';
        this.el.ollamaTestResult.textContent = (res && res.message) || 'Could not reach Ollama.';
      }
    } catch (err) {
      this.el.ollamaTestResult.className = 'test-feedback error';
      this.el.ollamaTestResult.textContent = err.message || 'Could not reach Ollama.';
    } finally {
      this.el.btnTestOllama.disabled = false;
    }
  }

  syncTtsUI() {
    const provider = this.state.TTS_PROVIDER || 'gemini';
    this.el.ttsProviderBtns.forEach((btn) => {
      const active = btn.getAttribute('data-tts-provider') === provider;
      btn.classList.toggle('active', active);
      btn.setAttribute('aria-pressed', String(active));
    });

    const presets = VOICE_PRESETS[provider] || VOICE_PRESETS.gemini;
    let currentVoice = this.state.GEMINI_TTS_VOICE;
    if (provider === 'kokoro') currentVoice = this.state.KOKORO_VOICE;
    if (provider === 'edge') currentVoice = this.state.EDGE_TTS_VOICE;

    this.el.selectTtsVoice.innerHTML = '';
    let matched = false;
    presets.forEach((p) => {
      const opt = document.createElement('option');
      opt.value = p.id;
      opt.textContent = p.label;
      if (p.id === currentVoice) {
        opt.selected = true;
        matched = true;
      }
      this.el.selectTtsVoice.appendChild(opt);
    });

    if (currentVoice && !matched) {
      const customOpt = document.createElement('option');
      customOpt.value = currentVoice;
      customOpt.textContent = `${currentVoice} (custom)`;
      customOpt.selected = true;
      this.el.selectTtsVoice.appendChild(customOpt);
    }

    this.syncKokoroBox();
  }

  syncKokoroBox() {
    const isKokoro = this.state.TTS_PROVIDER === 'kokoro';
    this.el.kokoroBox.classList.toggle('hidden', !isKokoro);
    if (!isKokoro) return;

    const ready = Boolean(this.diagnostics && this.diagnostics.tts_models && this.diagnostics.tts_models.kokoro_ready);
    if (ready) {
      this.el.kokoroTitle.textContent = 'Kokoro Models Installed';
      this.el.kokoroDesc.textContent = 'kokoro-v1.0.onnx and voices-v1.0.bin are ready for offline speech.';
      this.el.btnDownloadKokoro.textContent = 'Ready';
      this.el.btnDownloadKokoro.disabled = true;
      this.el.btnDownloadKokoro.className = 'btn btn-secondary btn-sm';
    } else if (!this.isDownloadingTts) {
      this.el.kokoroTitle.textContent = 'Kokoro Local Neural Models';
      this.el.kokoroDesc.textContent = 'Required for offline high-definition voice (~354 MB).';
      this.el.btnDownloadKokoro.textContent = 'Download Kokoro Models (~354 MB)';
      this.el.btnDownloadKokoro.disabled = false;
      this.el.btnDownloadKokoro.className = 'btn btn-primary btn-sm';
    }
  }

  async startKokoroDownload() {
    if (!this.api || this.isDownloadingTts) return;
    this.isDownloadingTts = true;
    this.el.btnDownloadKokoro.disabled = true;
    this.el.btnDownloadKokoro.textContent = 'Downloading...';
    this.el.kokoroProgressWrap.classList.remove('hidden');
    this.el.kokoroProgressBar.style.width = '2%';
    this.el.kokoroProgressFile.textContent = 'Starting download...';
    this.el.kokoroProgressPct.textContent = '0%';

    const res = await this.api.downloadTts();
    this.isDownloadingTts = false;

    if (res && res.ok) {
      if (!this.diagnostics) this.diagnostics = {};
      this.diagnostics.tts_models = {
        ...(this.diagnostics.tts_models || {}),
        kokoro_ready: true,
        model_exists: true,
        voices_exists: true,
      };
      this.el.kokoroProgressBar.style.width = '100%';
      this.el.kokoroProgressFile.textContent = 'Kokoro models downloaded and verified.';
      this.el.kokoroProgressPct.textContent = '100%';
      this.syncKokoroBox();
      this.setDiagCard(this.el.diagKokoro, 'ok', 'Ready', 'Local Kokoro neural voice models installed.');
    } else {
      this.el.kokoroProgressFile.textContent = (res && res.message) || 'Download failed.';
      this.syncKokoroBox();
    }
  }

  handleTtsProgress(evt) {
    if (!evt || typeof evt !== 'object') return;
    this.el.kokoroProgressWrap.classList.remove('hidden');
    const pct = Number.isFinite(evt.percent) ? Math.max(0, Math.min(100, Math.round(evt.percent))) : null;
    if (pct !== null) {
      this.el.kokoroProgressBar.style.width = `${pct}%`;
      this.el.kokoroProgressPct.textContent = `${pct}%`;
    }
    if (evt.event === 'progress') {
      const dl = Number.isFinite(evt.downloaded_mb) ? evt.downloaded_mb.toFixed(1) : '?';
      const tot = Number.isFinite(evt.total_mb) ? evt.total_mb.toFixed(1) : '?';
      this.el.kokoroProgressFile.textContent = `${evt.file || 'Downloading'} (${dl} / ${tot} MB)`;
    } else if (evt.event === 'start') {
      this.el.kokoroProgressFile.textContent = `Downloading ${evt.file || 'asset'}...`;
    } else if (evt.event === 'skip') {
      this.el.kokoroProgressFile.textContent = `${evt.file || 'Asset'} already present.`;
    } else if (evt.event === 'done') {
      this.el.kokoroProgressBar.style.width = '100%';
      this.el.kokoroProgressPct.textContent = '100%';
      this.el.kokoroProgressFile.textContent = evt.message || 'Download complete.';
    } else if (evt.event === 'error') {
      this.el.kokoroProgressFile.textContent = evt.message || 'Download error.';
    }
  }

  renderReviewSummary() {
    this.captureFormState();
    this.el.revProfile.textContent = this.state.USER_NAME || 'Not specified';

    if (this.state.LLM_PROVIDER === 'ollama') {
      this.el.revBrain.textContent = `Ollama (${this.state.OLLAMA_MODEL})`;
    } else if (this.state.LLM_PROVIDER === 'gemini') {
      this.el.revBrain.textContent = `Gemini Standard (${this.state.GEMINI_MODEL})`;
    } else {
      this.el.revBrain.textContent = `Gemini Live (${this.state.GEMINI_LIVE_MODEL})`;
    }

    let voiceName = this.state.GEMINI_TTS_VOICE;
    if (this.state.TTS_PROVIDER === 'kokoro') voiceName = this.state.KOKORO_VOICE;
    if (this.state.TTS_PROVIDER === 'edge') voiceName = this.state.EDGE_TTS_VOICE;
    this.el.revVoice.textContent = `${this.state.TTS_PROVIDER} · ${voiceName}`;

    this.el.revMic.textContent = this.state.MIC_ENABLED
      ? (this.state.INPUT_DEVICE_NAME_HINT || 'System Default')
      : 'Disabled (Text Only)';

    const feats = [];
    feats.push(this.state.OWW_ENABLED ? 'Wake Word ON' : 'Wake Word OFF');
    feats.push(this.state.MEMORY_ENABLED ? 'Memory ON' : 'Memory OFF');
    this.el.revFeatures.textContent = feats.join(' · ');

    this.el.revAutostart.textContent = this.el.toggleAutostart.checked ? 'Enabled' : 'Disabled';
    this.el.saveErrorBanner.classList.add('hidden');
  }

  async handleSkip() {
    if (!this.api) return;
    if (this.mode === 'reconfigure') {
      this.api.closeWindow();
    } else {
      await this.api.completeAndLaunch({ restartEngine: false });
    }
  }

  async handleSaveAndLaunch() {
    if (!this.api || this.isSaving) return;
    this.isSaving = true;
    this.captureFormState();
    this.el.saveErrorBanner.classList.add('hidden');
    this.el.btnLaunch.disabled = true;
    this.el.launchSpinner.classList.remove('hidden');
    this.el.launchLabel.textContent = 'Saving & Launching...';

    const payload = {
      USER_NAME: this.state.USER_NAME,
      LLM_PROVIDER: this.state.LLM_PROVIDER,
      GEMINI_MODEL: this.state.GEMINI_MODEL,
      GEMINI_LIVE_MODEL: this.state.GEMINI_LIVE_MODEL,
      OLLAMA_URL: this.state.OLLAMA_URL,
      OLLAMA_MODEL: this.state.OLLAMA_MODEL,
      OLLAMA_VISION_MODEL: this.state.OLLAMA_VISION_MODEL,
      OLLAMA_EMBED_MODEL: this.state.OLLAMA_EMBED_MODEL,
      TTS_PROVIDER: this.state.TTS_PROVIDER,
      GEMINI_TTS_VOICE: this.state.GEMINI_TTS_VOICE,
      KOKORO_VOICE: this.state.KOKORO_VOICE,
      EDGE_TTS_VOICE: this.state.EDGE_TTS_VOICE,
      WHISPER_MODEL_SIZE: this.state.WHISPER_MODEL_SIZE,
      WHISPER_DEVICE: this.state.WHISPER_DEVICE,
      MIC_ENABLED: this.state.MIC_ENABLED,
      INPUT_DEVICE_NAME_HINT: this.state.INPUT_DEVICE_NAME_HINT,
      OWW_ENABLED: this.state.OWW_ENABLED,
      MEMORY_ENABLED: this.state.MEMORY_ENABLED,
      SETUP_COMPLETED: true,
    };

    // Only transmit GEMINI_API_KEY if the user entered a fresh non-masked value
    const rawKey = (this.el.inputGeminiKey.value || '').trim();
    if (rawKey && !rawKey.includes('•')) {
      payload.GEMINI_API_KEY = rawKey;
    }

    try {
      const saveRes = await this.api.saveConfig(payload);
      if (!saveRes || !saveRes.ok) {
        throw new Error((saveRes && (saveRes.error || saveRes.message)) || 'Could not save .env configuration.');
      }

      // Sync Windows auto-start only if toggled relative to initial state
      const desiredAutostart = Boolean(this.el.toggleAutostart.checked);
      if (desiredAutostart !== this.initialAutostart) {
        await this.api.toggleAutostart().catch(() => {});
      }

      await this.api.completeAndLaunch({ restartEngine: true });
    } catch (err) {
      this.el.saveErrorBanner.textContent = err.message || 'Failed to save configuration.';
      this.el.saveErrorBanner.classList.remove('hidden');
      this.el.btnLaunch.disabled = false;
      this.el.launchSpinner.classList.add('hidden');
      this.el.launchLabel.textContent = 'Save & Launch Yum';
      this.isSaving = false;
    }
  }
}

window.addEventListener('DOMContentLoaded', () => {
  window.yumSetupWizard = new YumSetupWizard();
});
