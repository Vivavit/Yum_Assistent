/**
 * Yum Companion Controller (Pure Black & White Face Edition)
 * Features:
 * - Fix for unclickable screen bug via pixel-accurate mouse hit-testing + dynamic window sizing
 * - Expressive monochrome face animations: natural blinking, cursor-following eyes & ears,
 *   ear wiggles, single-click poke squish, double-click voice wake, right-click menu,
 *   sleepy/yawning animation when idle, and real-time voice-synced mouth morphing.
 */

class YumDynamicIsland {
  constructor() {
    this.ws = null;
    this.reconnectTimer = null;
    this.currentState = 'idle';
    this.modelMode = 'fast'; // 'fast' or 'brain'

    // UI Drawer & Card state
    this.isDrawerOpen = false;
    this.activeTab = 'chat';
    this.isCardOpen = false;
    this.isBubbleExpanded = false;
    this.isCardPinned = false;
    this.currentSpokenText = '';

    // Prompt input history
    this.promptHistory = [];
    this.historyIndex = -1;
    this.currentTypedBuffer = '';

    // Animation & Interaction Timers
    this.clickDetailTimer = null;
    this.blinkTimer = null;
    this.earWiggleTimer = null;
    this.idleSleepTimer = null;
    this.yawnTimeout = null;
    this.isSleepy = false;
    this.isYawning = false;
    this.lastActivityTime = Date.now();
    this.isMouseIgnored = true;
    this.resizeTimeout = null;
    this.voiceSignalTimer = null;
    this.wakingPopTimer = null;
    this.happyDoneTimer = null;
    this.hadActiveWork = false;
    this.listeningModeLabel = 'LISTENING';
    this.hasConnectedOnce = false;
    this.isBridgeConnected = false;
    this.isEngineRestarting = false;
    this.offlineHintTimer = null;
    this.offlineHintDismissed = false;
    this.appInfo = {
      name: 'Yum AI Companion',
      version: '1.0.0',
      channel: 'stable',
      llm_provider: '',
      tts_provider: '',
    };

    // Mouth paths (Pure White on Black)
    this.MOUTH_SMILE = 'M 48 50.5 Q 60 56.5 72 50.5';
    this.MOUTH_SLEEP = 'M 54 52 Q 60 53.5 66 52';

    // DOM Elements - Top Face Box
    this.container = document.getElementById('island-container');
    this.pill = document.getElementById('island-pill');
    this.pillWakeTrigger = document.getElementById('pill-wake-trigger');
    this.avatarRing = document.getElementById('avatar-ring');
    this.statusLabel = document.getElementById('status-label');
    this.visageMouthWave = document.getElementById('visage-mouth-wave');
    this.eyesNormal = document.getElementById('eyes-normal');
    this.earsLayer = document.getElementById('ears-layer');
    this.mouthLayer = document.getElementById('mouth-layer');
    this.faceStatusBadge = document.getElementById('face-status-badge');
    this.eyePupilLeft = document.getElementById('eye-pupil-left') || document.querySelector('.eye-pupil-left');
    this.eyePupilRight = document.getElementById('eye-pupil-right') || document.querySelector('.eye-pupil-right');

    this.modelToggleBtn = document.getElementById('model-toggle-btn');
    this.modelName = document.getElementById('model-name');
    this.modelIcon = document.getElementById('model-icon');
    this.quickChatBtn = document.getElementById('quick-chat-btn');
    this.voiceWakeBtn = document.getElementById('voice-wake-btn');
    this.drawerToggleBtn = document.getElementById('drawer-toggle-btn');

    // Input Bar
    this.inputBar = document.getElementById('island-input-bar');
    this.promptInput = document.getElementById('prompt-input');
    this.sendPromptBtn = document.getElementById('send-prompt-btn');

    // Step & Confirmation Banner
    this.stepBanner = document.getElementById('step-banner');
    this.stepTitle = document.getElementById('step-title');
    this.stepDesc = document.getElementById('step-desc');
    this.confirmActions = document.getElementById('confirm-actions');
    this.btnConfirmYes = document.getElementById('confirm-yes-btn');
    this.btnConfirmNo = document.getElementById('confirm-no-btn');

    // Answer Card
    this.islandCard = document.getElementById('island-card');
    this.cardContent = document.getElementById('card-content');
    this.expandCardBtn = document.getElementById('expand-card-btn');
    this.pinCardBtn = document.getElementById('pin-card-btn');
    this.copyCardBtn = document.getElementById('copy-card-btn');
    this.openChatTabBtn = document.getElementById('open-chat-tab-btn');
    this.closeCardBtn = document.getElementById('close-card-btn');
    this.autoDismissTimerEl = document.getElementById('auto-dismiss-timer');
    this.cardUserPrompt = document.getElementById('card-user-prompt');
    this.userPromptText = document.getElementById('user-prompt-text');
    this.autoDismissInterval = null;
    this.autoDismissRemaining = 0;

    // Management Drawer & Tabs
    this.managementDrawer = document.getElementById('management-drawer');
    this.closeDrawerBtn = document.getElementById('close-drawer-btn');
    this.tabBtns = document.querySelectorAll('.drawer-tab');
    this.tabPanes = document.querySelectorAll('.tab-pane');

    // Chat Tab Elements
    this.historyStream = document.getElementById('history-stream');
    this.clearHistoryBtn = document.getElementById('clear-history-btn');

    // Tasks Tab Elements
    this.newTodoInput = document.getElementById('new-todo-input');
    this.addTodoBtn = document.getElementById('add-todo-btn');
    this.todosList = document.getElementById('todos-list');
    this.tasksBadge = document.getElementById('tasks-badge');

    // Memory Tab Elements
    this.memoryList = document.getElementById('memory-list');
    this.memoryBadge = document.getElementById('memory-badge');
    this.refreshMemoryBtn = document.getElementById('refresh-memory-btn');

    // Settings Tab Elements
    this.micSelect = document.getElementById('mic-select');
    this.voiceSelect = document.getElementById('voice-select');
    this.autostartToggle = document.getElementById('autostart-toggle');
    this.autostartLabel = document.getElementById('autostart-label');
    this.hudWakeShortcut = document.getElementById('hud-wake-shortcut');
    this.timersDisplay = document.getElementById('timers-display');
    this.quitAppBtn = document.getElementById('quit-app-btn');

    // About & Diagnostics Card + Offline Recovery Banner
    this.aboutAppName = document.getElementById('about-app-name');
    this.aboutVersionBadge = document.getElementById('about-version-badge');
    this.aboutBridgeState = document.getElementById('about-bridge-state');
    this.aboutLlmProvider = document.getElementById('about-llm-provider');
    this.aboutTtsProvider = document.getElementById('about-tts-provider');
    this.openWizardBtn = document.getElementById('open-wizard-btn');
    this.restartEngineBtn = document.getElementById('restart-engine-btn');
    this.openLogsBtn = document.getElementById('open-logs-btn');

    this.offlineRecoveryBanner = document.getElementById('offline-recovery-banner');
    this.offlineRecoveryText = document.getElementById('offline-recovery-text');
    this.offlineRecoveryDesc = document.getElementById('offline-recovery-desc');
    this.offlineRestartBtn = document.getElementById('offline-restart-btn');
    this.offlineWizardBtn = document.getElementById('offline-wizard-btn');
    this.dismissOfflineBtn = document.getElementById('dismiss-offline-btn');

    // Optional visualizer compatibility
    const VisualizerClass = window.DynamicIslandVisualizer || (typeof DynamicIslandVisualizer !== 'undefined' ? DynamicIslandVisualizer : null);
    this.visualizer = VisualizerClass ? new VisualizerClass('visualizer-canvas', 'avatar-ring') : null;
    if (this.visualizer) {
      this.visualizer.start();
    }

    this.initEventListeners();
    this.initFaceLifeAnimations();
    this.loadAppVersionAndStatus();
    this.connectWebSocket();
    this.updateModelUI('fast');
    this.syncWindowSize();
  }

  /**
   * Sets ignoreMouseEvents only when state changes to avoid flooding IPC.
   */
  setClickThrough(ignore) {
    const shouldIgnore = Boolean(ignore);
    if (this.isMouseIgnored === shouldIgnore) return;
    this.isMouseIgnored = shouldIgnore;
    if (window.electronAPI && window.electronAPI.setIgnoreMouseEvents) {
      window.electronAPI.setIgnoreMouseEvents(shouldIgnore);
    }
  }

  initEventListeners() {
    // 1. Pixel-accurate click-through & mouse-look tracking across the window
    window.addEventListener('mousemove', (e) => {
      if (!this.container) return;
      const rect = this.container.getBoundingClientRect();
      const insideBox = (
        e.clientX >= rect.left &&
        e.clientX <= rect.right &&
        e.clientY >= rect.top &&
        e.clientY <= rect.bottom
      );

      if (insideBox) {
        this.setClickThrough(false);
        this.container.classList.add('is-hovered');
        this.wakeFromSleepy();
      } else {
        this.container.classList.remove('is-hovered');
        this.setClickThrough(true);
      }

      // Smoothly move Yum's eyes & ears toward cursor when idle or listening
      this.updateEyeCursorTracking(e.clientX, e.clientY, rect);
    });

    document.addEventListener('mouseleave', () => {
      if (this.container) this.container.classList.remove('is-hovered');
      this.resetEyeCursorTracking();
      this.setClickThrough(true);
    });

    if (this.container) {
      this.container.addEventListener('mouseenter', () => {
        this.setClickThrough(false);
        this.container.classList.add('is-hovered');
        this.wakeFromSleepy();
        this.triggerEarWiggle();
      });

      this.container.addEventListener('mouseleave', () => {
        this.container.classList.remove('is-hovered');
        this.resetEyeCursorTracking();
        this.setClickThrough(true);
      });

      // Right-click anywhere on Yum opens/toggles the clean Monochrome Hub Panel
      this.container.addEventListener('contextmenu', (e) => {
        e.preventDefault();
        this.wakeFromSleepy();
        this.toggleDrawer('chat');
      });
    }

    // 2. Drag-to-move anywhere on screen + Single-Click (Poke) / Double-Click (Wake/Listen)
    if (this.pillWakeTrigger) {
      let dragging = false;
      let moved = false;
      let lastX = 0;
      let lastY = 0;

      this.pillWakeTrigger.addEventListener('pointerdown', (e) => {
        if (e.button !== 0) return;
        dragging = true;
        moved = false;
        lastX = e.screenX;
        lastY = e.screenY;
        try { this.pillWakeTrigger.setPointerCapture(e.pointerId); } catch (_) {}
      });

      this.pillWakeTrigger.addEventListener('pointermove', (e) => {
        if (!dragging) return;
        const dx = e.screenX - lastX;
        const dy = e.screenY - lastY;
        if (!moved && Math.hypot(dx, dy) < 5) return;
        moved = true;
        lastX = e.screenX;
        lastY = e.screenY;
        if (window.electronAPI && window.electronAPI.moveWindowBy) {
          window.electronAPI.moveWindowBy(dx, dy);
        }
      });

      const endDrag = () => {
        if (dragging && moved && window.electronAPI && window.electronAPI.saveWindowPos) {
          window.electronAPI.saveWindowPos();
        }
        dragging = false;
      };
      this.pillWakeTrigger.addEventListener('pointerup', endDrag);
      this.pillWakeTrigger.addEventListener('pointercancel', endDrag);

      this.pillWakeTrigger.addEventListener('keydown', (e) => {
        if (e.key !== 'Enter' && e.key !== ' ') return;
        e.preventDefault();
        this.wakeFromSleepy();
        if (this.currentState === 'speaking') {
          this.triggerCorePoke();
          this.sendWsMessage({ type: 'INTERRUPT' });
        } else if (this.currentState !== 'listening' && this.currentState !== 'transcribing') {
          this.triggerEarWiggle();
          this.sendWsMessage({ type: 'TRIGGER_WAKE' });
        }
      });

      this.pillWakeTrigger.addEventListener('click', (e) => {
        e.stopPropagation();
        if (moved) {
          moved = false;
          return;
        }
        this.wakeFromSleepy();

        // If Yum is speaking, clicking immediately interrupts speech
        if (this.currentState === 'speaking') {
          this.triggerCorePoke();
          this.sendWsMessage({ type: 'INTERRUPT' });
          return;
        }

        if (e.detail === 1) {
          // Single-click: immediately play cute poke animation
          this.triggerCorePoke();
        } else if (e.detail === 2) {
          if (this.currentState === 'listening' || this.currentState === 'transcribing') return;
          // Double-click: wake Yum to listen!
          this.triggerEarWiggle();
          this.sendWsMessage({ type: 'TRIGGER_WAKE' });
        }
      });
    }

    // Voice Wake Button (inside Right-Click Drawer)
    if (this.voiceWakeBtn) {
      this.voiceWakeBtn.addEventListener('click', (e) => {
        e.stopPropagation();
        this.wakeFromSleepy();
        this.triggerCorePoke();
        if (this.currentState === 'speaking') {
          this.sendWsMessage({ type: 'INTERRUPT' });
        } else if (this.currentState !== 'listening' && this.currentState !== 'transcribing') {
          this.sendWsMessage({ type: 'TRIGGER_WAKE' });
        }
      });
    }

    // Quick Chat Button
    if (this.quickChatBtn) {
      this.quickChatBtn.addEventListener('click', (e) => {
        e.stopPropagation();
        this.toggleInputBar();
      });
    }

    // Hub / Drawer Toggle Button
    if (this.drawerToggleBtn) {
      this.drawerToggleBtn.addEventListener('click', (e) => {
        e.stopPropagation();
        this.toggleDrawer('chat');
      });
    }

    // Close Drawer Inline Button
    if (this.closeDrawerBtn) {
      this.closeDrawerBtn.addEventListener('click', (e) => {
        e.stopPropagation();
        this.isDrawerOpen = false;
        this.managementDrawer.style.display = 'none';
        this.syncWindowSize();
      });
    }

    // Model Mode Toggle (Chat ⚡ <-> Agent 🧠)
    if (this.modelToggleBtn) {
      this.modelToggleBtn.addEventListener('click', (e) => {
        e.stopPropagation();
        const newMode = this.modelMode === 'fast' ? 'brain' : 'fast';
        this.setModelMode(newMode);
      });
    }

    // Expand/Collapse Long Text Bubble Button
    if (this.expandCardBtn) {
      this.expandCardBtn.addEventListener('click', () => {
        this.isBubbleExpanded = !this.isBubbleExpanded;
        if (this.islandCard) {
          this.islandCard.classList.toggle('is-bubble-expanded', this.isBubbleExpanded);
        }
        this.expandCardBtn.textContent = this.isBubbleExpanded ? 'Collapse' : 'Expand';
        this.syncWindowSize();
      });
    }

    // Pin Card Button
    if (this.pinCardBtn) {
      this.pinCardBtn.addEventListener('click', () => {
        this.togglePinCard();
      });
    }

    // Copy Card Response Button
    if (this.copyCardBtn) {
      this.copyCardBtn.addEventListener('click', () => {
        const textToCopy = this.cardContent ? (this.cardContent.innerText || this.currentSpokenText) : '';
        if (!textToCopy) return;
        navigator.clipboard.writeText(textToCopy).then(() => {
          const originalText = this.copyCardBtn.textContent;
          this.copyCardBtn.textContent = '✔ Copied';
          setTimeout(() => {
            this.copyCardBtn.textContent = originalText;
          }, 1800);
        });
      });
    }

    // Open Chat Tab from Card
    if (this.openChatTabBtn) {
      this.openChatTabBtn.addEventListener('click', () => {
        this.toggleDrawer('chat');
      });
    }

    // Close Card Button
    if (this.closeCardBtn) {
      this.closeCardBtn.addEventListener('click', () => {
        this.isCardPinned = false;
        this.updatePinUI();
        this.closeCard();
      });
    }

    // Pause auto-dismiss when hovering over the card
    if (this.islandCard) {
      this.islandCard.addEventListener('mouseenter', () => {
        this.clearAutoDismiss();
      });
      this.islandCard.addEventListener('mouseleave', () => {
        if (this.isCardOpen && this.currentState === 'idle' && !this.isCardPinned) {
          const hasCode = Boolean(this.cardContent && this.cardContent.querySelector('.code-card'));
          if (!hasCode) {
            this.scheduleAutoDismiss(6);
          }
        }
      });
    }

    // Send Prompt Button & Enter Key
    if (this.sendPromptBtn) {
      this.sendPromptBtn.addEventListener('click', () => {
        this.handlePromptSubmit();
      });
    }

    if (this.promptInput) {
      this.promptInput.addEventListener('keydown', (e) => {
        if (e.key === 'Enter') {
          e.preventDefault();
          this.handlePromptSubmit();
        } else if (e.key === 'ArrowUp') {
          if (this.promptHistory.length === 0) return;
          e.preventDefault();
          if (this.historyIndex === -1) {
            this.currentTypedBuffer = this.promptInput.value;
            this.historyIndex = this.promptHistory.length - 1;
          } else if (this.historyIndex > 0) {
            this.historyIndex--;
          }
          this.promptInput.value = this.promptHistory[this.historyIndex];
        } else if (e.key === 'ArrowDown') {
          if (this.promptHistory.length === 0 || this.historyIndex === -1) return;
          e.preventDefault();
          if (this.historyIndex < this.promptHistory.length - 1) {
            this.historyIndex++;
            this.promptInput.value = this.promptHistory[this.historyIndex];
          } else {
            this.historyIndex = -1;
            this.promptInput.value = this.currentTypedBuffer;
          }
        }
      });
    }

    // Confirmation Buttons
    if (this.btnConfirmYes) {
      this.btnConfirmYes.addEventListener('click', () => {
        this.sendWsMessage({ type: 'CONFIRM_ACTION', approved: true });
        this.hideStepBanner();
      });
    }
    if (this.btnConfirmNo) {
      this.btnConfirmNo.addEventListener('click', () => {
        this.sendWsMessage({ type: 'CONFIRM_ACTION', approved: false });
        this.hideStepBanner();
      });
    }

    // Drawer Tabs switching
    this.tabBtns.forEach((btn) => {
      btn.addEventListener('click', () => {
        const tab = btn.getAttribute('data-tab');
        this.switchTab(tab);
      });
    });

    // Clear History Button
    if (this.clearHistoryBtn) {
      this.clearHistoryBtn.addEventListener('click', () => {
        if (this.historyStream) {
          this.historyStream.innerHTML = '';
          this.addHistoryBubble('assistant', 'History cleared. Ready for your next request!');
        }
      });
    }

    // Task Tab: Add Todo
    if (this.addTodoBtn && this.newTodoInput) {
      const submitTodo = () => {
        const text = (this.newTodoInput.value || '').trim();
        if (!text) return;
        this.sendWsMessage({ type: 'ADD_TODO', task: text, due_date: 'today' });
        this.newTodoInput.value = '';
      };
      this.addTodoBtn.addEventListener('click', submitTodo);
      this.newTodoInput.addEventListener('keydown', (e) => {
        if (e.key === 'Enter') {
          e.preventDefault();
          submitTodo();
        }
      });
    }

    // Refresh Memory Button
    if (this.refreshMemoryBtn) {
      this.refreshMemoryBtn.addEventListener('click', () => {
        this.sendWsMessage({ type: 'GET_MEMORIES' });
      });
    }

    // Hardware Settings
    if (this.micSelect) {
      this.micSelect.addEventListener('change', () => {
        const devIdx = this.micSelect.value === '' ? null : parseInt(this.micSelect.value, 10);
        this.sendWsMessage({ type: 'SET_INPUT_DEVICE', device_index: devIdx });
      });
    }

    if (this.voiceSelect) {
      this.voiceSelect.addEventListener('change', () => {
        const voice = this.voiceSelect.value;
        if (voice) {
          this.sendWsMessage({ type: 'SET_VOICE', voice });
        }
      });
    }

    if (this.autostartToggle) {
      this.autostartToggle.addEventListener('change', () => {
        this.sendWsMessage({ type: 'TOGGLE_AUTOSTART' });
      });
    }

    if (this.quitAppBtn) {
      this.quitAppBtn.addEventListener('click', () => {
        if (window.electronAPI && window.electronAPI.closeApp) {
          window.electronAPI.closeApp();
        }
      });
    }

    if (this.openWizardBtn) {
      this.openWizardBtn.addEventListener('click', () => {
        if (window.electronAPI && window.electronAPI.openSetupWizard) {
          window.electronAPI.openSetupWizard();
        }
      });
    }

    if (this.restartEngineBtn) {
      this.restartEngineBtn.addEventListener('click', () => {
        this.triggerEngineRestart();
      });
    }

    if (this.openLogsBtn) {
      this.openLogsBtn.addEventListener('click', () => {
        if (window.electronAPI && window.electronAPI.openLogsFolder) {
          window.electronAPI.openLogsFolder();
        }
      });
    }

    if (this.offlineRestartBtn) {
      this.offlineRestartBtn.addEventListener('click', () => {
        this.triggerEngineRestart();
      });
    }

    if (this.offlineWizardBtn) {
      this.offlineWizardBtn.addEventListener('click', () => {
        if (window.electronAPI && window.electronAPI.openSetupWizard) {
          window.electronAPI.openSetupWizard();
        }
      });
    }

    if (this.dismissOfflineBtn) {
      this.dismissOfflineBtn.addEventListener('click', () => {
        this.offlineHintDismissed = true;
        this.hideOfflineRecoveryBanner();
      });
    }

    // Global Key Shortcuts
    window.addEventListener('keydown', (e) => {
      this.wakeFromSleepy();
      if (e.key === 'Escape') {
        if (this.stepBanner && this.stepBanner.style.display !== 'none' && this.confirmActions.style.display !== 'none') {
          this.sendWsMessage({ type: 'CONFIRM_ACTION', approved: false });
          this.hideStepBanner();
        } else {
          this.foldIsland(false);
        }
      } else if (e.ctrlKey && e.key === 'Enter' && this.stepBanner && this.stepBanner.style.display !== 'none' && this.confirmActions.style.display !== 'none') {
        e.preventDefault();
        this.sendWsMessage({ type: 'CONFIRM_ACTION', approved: true });
        this.hideStepBanner();
      } else if (e.ctrlKey && e.key.toLowerCase() === 'h') {
        e.preventDefault();
        this.toggleDrawer('chat');
      } else if (e.ctrlKey && e.key.toLowerCase() === 'k') {
        e.preventDefault();
        this.toggleInputBar();
      }
    });

    // Electron API Hotkey & Trigger Listeners
    if (window.electronAPI) {
      if (window.electronAPI.onToggleQuickChat) {
        window.electronAPI.onToggleQuickChat(() => {
          this.wakeFromSleepy();
          this.toggleInputBar(true);
        });
      }
      if (window.electronAPI.onTriggerWake) {
        window.electronAPI.onTriggerWake(() => {
          this.wakeFromSleepy();
          this.triggerCorePoke();
          if (this.currentState === 'listening' || this.currentState === 'transcribing') {
            return;
          }
          this.sendWsMessage({ type: 'TRIGGER_WAKE' });
        });
      }
      if (window.electronAPI.onAreaAsk) {
        window.electronAPI.onAreaAsk((rect) => {
          this.wakeFromSleepy();
          this.currentSpokenText = '';
          this.setStatus('thinking', 'Analyzing selected area...');
          this.setFaceBadge('VISION');
          this.showCard('Selected Area', 'Analyzing selected area...');
          this.sendWsMessage({ type: 'AREA_ASK', rect });
        });
      }
      if (window.electronAPI.onEngineStatus) {
        window.electronAPI.onEngineStatus((status) => {
          if (!status) return;
          if (status.version) this.appInfo.version = status.version;
          this.isEngineRestarting = Boolean(status.restarting);
          this.renderAboutCard();
        });
      }
    }
  }

  // =========================================================================
  // Expressive Monochrome Face Animations (Blink, Glance, Ear Wiggle, Sleepy)
  // =========================================================================

  initFaceLifeAnimations() {
    // 1. Randomized Natural Blinking (single or occasional double-blink)
    const scheduleBlink = () => {
      const delay = 2400 + Math.random() * 3800;
      this.blinkTimer = setTimeout(() => {
        if (this.avatarRing && !this.isYawning && !this.isSleepy && this.currentState !== 'thinking') {
          this.avatarRing.classList.add('is-blinking');
          setTimeout(() => {
            if (this.avatarRing) this.avatarRing.classList.remove('is-blinking');
            // 22% chance of a cute quick double-blink
            if (Math.random() < 0.22) {
              setTimeout(() => {
                if (this.avatarRing) this.avatarRing.classList.add('is-blinking');
                setTimeout(() => {
                  if (this.avatarRing) this.avatarRing.classList.remove('is-blinking');
                }, 110);
              }, 120);
            }
          }, 125);
        }
        scheduleBlink();
      }, delay);
    };
    scheduleBlink();

    // 2. Occasional Cute Ear Twitch + Random Glance when Idle
    const scheduleEarTwitch = () => {
      const delay = 5000 + Math.random() * 6000;
      this.earWiggleTimer = setTimeout(() => {
        if (this.currentState === 'idle' && !this.isSleepy && !this.isYawning) {
          this.triggerEarWiggle();
          // Subtle random glance if mouse is not hovering
          if (this.container && !this.container.classList.contains('is-hovered')) {
            const rx = (Math.random() - 0.5) * 6;
            const ry = (Math.random() - 0.5) * 3;
            this.applyFaceLookOffset(rx, ry);
            setTimeout(() => {
              if (this.container && !this.container.classList.contains('is-hovered')) {
                this.resetEyeCursorTracking();
              }
            }, 1400);
          }
        }
        scheduleEarTwitch();
      }, delay);
    };
    scheduleEarTwitch();

    // 3. Sleepy & Yawning Check (triggers after 45 seconds of idle inactivity)
    this.idleSleepTimer = setInterval(() => {
      if (this.currentState !== 'idle' || this.isCardOpen || this.isDrawerOpen) {
        this.lastActivityTime = Date.now();
        if (this.isSleepy || this.isYawning) this.wakeFromSleepy();
        return;
      }
      const idleMs = Date.now() - this.lastActivityTime;
      if (idleMs > 45000 && !this.isSleepy && !this.isYawning) {
        this.enterSleepyState();
      }
    }, 3000);
  }

  updateEyeCursorTracking(clientX, clientY, boxRect) {
    if (this.currentState === 'thinking' || this.isSleepy || this.isYawning) return;
    const centerX = boxRect.left + boxRect.width / 2;
    const centerY = boxRect.top + 28;
    const dx = Math.max(-1, Math.min(1, (clientX - centerX) / 140));
    const dy = Math.max(-1, Math.min(1, (clientY - centerY) / 110));
    this.applyFaceLookOffset(dx * 4.5, dy * 3.0);
  }

  applyFaceLookOffset(offsetX, offsetY) {
    if (this.eyesNormal) {
      this.eyesNormal.style.transform = `translate(${offsetX.toFixed(1)}px, ${offsetY.toFixed(1)}px)`;
    }
    const pupilTransform = `translate(${(offsetX * 0.55).toFixed(1)}px, ${(offsetY * 0.55).toFixed(1)}px)`;
    if (this.eyePupilLeft) {
      this.eyePupilLeft.style.transform = pupilTransform;
    }
    if (this.eyePupilRight) {
      this.eyePupilRight.style.transform = pupilTransform;
    }
    if (this.earsLayer) {
      this.earsLayer.style.transform = `translate(${(offsetX * 0.55).toFixed(1)}px, ${(offsetY * 0.45).toFixed(1)}px)`;
    }
    if (this.mouthLayer) {
      this.mouthLayer.style.transform = `translate(${(offsetX * 0.35).toFixed(1)}px, ${(offsetY * 0.25).toFixed(1)}px)`;
    }
  }

  resetEyeCursorTracking() {
    if (this.eyesNormal) this.eyesNormal.style.transform = '';
    if (this.eyePupilLeft) this.eyePupilLeft.style.transform = '';
    if (this.eyePupilRight) this.eyePupilRight.style.transform = '';
    if (this.earsLayer) this.earsLayer.style.transform = '';
    if (this.mouthLayer) this.mouthLayer.style.transform = '';
  }

  setFaceBadge(text) {
    if (!this.faceStatusBadge) return;
    const val = text || '';
    this.faceStatusBadge.textContent = val;
    this.faceStatusBadge.style.display = val ? '' : 'none';
  }

  triggerWakingPop() {
    if (!this.avatarRing) return;
    if (this.wakingPopTimer) clearTimeout(this.wakingPopTimer);
    this.avatarRing.classList.remove('is-waking');
    void this.avatarRing.offsetWidth;
    this.avatarRing.classList.add('is-waking');
    this.wakingPopTimer = setTimeout(() => {
      if (this.avatarRing) this.avatarRing.classList.remove('is-waking');
      this.wakingPopTimer = null;
    }, 480);
  }

  triggerHappyDone() {
    if (!this.avatarRing) return;
    if (this.happyDoneTimer) clearTimeout(this.happyDoneTimer);
    this.avatarRing.classList.remove('is-happy-done');
    void this.avatarRing.offsetWidth;
    this.avatarRing.classList.add('is-happy-done');
    this.happyDoneTimer = setTimeout(() => {
      if (this.avatarRing) this.avatarRing.classList.remove('is-happy-done');
      this.happyDoneTimer = null;
    }, 850);
  }

  triggerEarWiggle() {
    if (!this.avatarRing || this.isSleepy) return;
    this.avatarRing.classList.remove('ear-wiggle');
    void this.avatarRing.offsetWidth;
    this.avatarRing.classList.add('ear-wiggle');
    setTimeout(() => {
      if (this.avatarRing) this.avatarRing.classList.remove('ear-wiggle');
    }, 500);
  }

  enterSleepyState() {
    if (!this.avatarRing || this.isSleepy || this.isYawning) return;
    this.isYawning = true;
    this.resetEyeCursorTracking();
    this.avatarRing.classList.add('is-yawning');

    // Morph mouth into a big cute round yawn oval
    if (this.visageMouthWave) {
      this.visageMouthWave.setAttribute(
        'd',
        'M 52 50 C 52 44, 68 44, 68 50 C 68 57, 52 57, 52 50 Z'
      );
      this.visageMouthWave.setAttribute('fill', '#FFFFFF');
    }

    this.yawnTimeout = setTimeout(() => {
      this.isYawning = false;
      this.isSleepy = true;
      if (this.avatarRing) {
        this.avatarRing.classList.remove('is-yawning');
        this.avatarRing.classList.add('is-sleepy');
      }
      if (this.visageMouthWave) {
        this.visageMouthWave.setAttribute('d', this.MOUTH_SLEEP);
        this.visageMouthWave.setAttribute('fill', 'none');
      }
    }, 1700);
  }

  wakeFromSleepy() {
    this.lastActivityTime = Date.now();
    if (!this.isSleepy && !this.isYawning) return;
    if (this.yawnTimeout) {
      clearTimeout(this.yawnTimeout);
      this.yawnTimeout = null;
    }
    this.isYawning = false;
    this.isSleepy = false;
    if (this.avatarRing) {
      this.avatarRing.classList.remove('is-yawning', 'is-sleepy');
    }
    if (this.visageMouthWave && this.currentState !== 'speaking') {
      this.visageMouthWave.setAttribute('d', this.MOUTH_SMILE);
      this.visageMouthWave.setAttribute('fill', 'none');
    }
    this.triggerEarWiggle();
  }

  // Cute Squish & Happy (^ ^) Poke Interaction on Yum's Face
  triggerCorePoke() {
    this.wakeFromSleepy();
    if (!this.avatarRing) return;
    this.avatarRing.classList.remove('core-poke', 'kirby-poke');
    void this.avatarRing.offsetWidth; // Force reflow
    this.avatarRing.classList.add('core-poke', 'kirby-poke');
    this.spawnParticleBurst();
    setTimeout(() => {
      if (this.avatarRing) this.avatarRing.classList.remove('core-poke', 'kirby-poke');
    }, 650);
  }

  // Pure White Monochrome Particle Burst on Poke
  spawnParticleBurst() {
    const burstContainer = document.getElementById('particle-burst-container');
    if (!burstContainer) return;
    burstContainer.innerHTML = '';

    const particleTypes = [
      { text: '✦', size: 9 },
      { text: '•', size: 8 },
      { text: '✦', size: 7 },
      { text: '•', size: 6 },
      { text: '✦', size: 8 },
      { text: '•', size: 7 }
    ];

    const numParticles = particleTypes.length;
    for (let i = 0; i < numParticles; i++) {
      const p = particleTypes[i];
      const span = document.createElement('span');
      span.className = 'burst-particle';
      span.textContent = p.text;
      span.style.color = '#FFFFFF';
      span.style.fontSize = `${p.size}px`;

      const angle = (i / numParticles) * 2 * Math.PI + (Math.random() * 0.3 - 0.15);
      const distance = 24 + Math.random() * 12;
      const targetX = Math.round(Math.cos(angle) * distance);
      const targetY = Math.round(Math.sin(angle) * distance);

      span.style.setProperty('--dx', `${targetX}px`);
      span.style.setProperty('--dy', `${targetY}px`);
      burstContainer.appendChild(span);
    }

    setTimeout(() => {
      if (burstContainer) burstContainer.innerHTML = '';
    }, 620);
  }

  // Backwards compatibility alias
  triggerKirbyPoke() {
    this.triggerCorePoke();
  }

  handlePromptSubmit() {
    if (!this.promptInput) return;
    const text = this.promptInput.value.trim();
    if (!text) return;
    this.promptHistory.push(text);
    this.historyIndex = -1;
    this.currentTypedBuffer = '';
    this.submitQuery(text);
    this.promptInput.value = '';
    this.inputBar.style.display = 'none';
    this.syncWindowSize();
  }

  async connectWebSocket() {
    try {
      this.ws = new WebSocket('ws://127.0.0.1:8765');

      this.ws.onopen = async () => {
        console.log('[Island] Connected to Yum Bridge');
        this.hasConnectedOnce = true;
        this.isBridgeConnected = true;
        this.isEngineRestarting = false;
        this.offlineHintDismissed = false;
        this.clearOfflineRecoveryTimer();
        this.hideOfflineRecoveryBanner();
        if (this.container) this.container.classList.remove('is-offline');
        this.setFaceBadge('');
        this.setStatus('idle', 'Ready');
        this.renderAboutCard();

        if (window.electronAPI && window.electronAPI.getBridgeToken) {
          try {
            const token = await window.electronAPI.getBridgeToken();
            if (token) {
              this.sendWsMessage({ type: 'AUTH', token });
            }
          } catch (err) {
            console.warn('[Island] Token fetch error:', err);
          }
        }

        this.sendWsMessage({ type: 'GET_APP_INFO' });
        this.sendWsMessage({ type: 'GET_MODEL_MODE' });
        this.sendWsMessage({ type: 'GET_SETTINGS' });
        this.sendWsMessage({ type: 'GET_TODOS' });
        this.sendWsMessage({ type: 'GET_MEMORIES' });
        this.sendWsMessage({ type: 'GET_TIMERS' });
      };

      this.ws.onmessage = (event) => {
        try {
          const data = JSON.parse(event.data);
          this.handleBridgeMessage(data);
        } catch (e) {
          console.error('[Island] JSON parse error:', e);
        }
      };

      this.ws.onclose = () => {
        this.isBridgeConnected = false;
        const label = this.isEngineRestarting
          ? 'RESTARTING'
          : (this.hasConnectedOnce ? 'RECONNECTING' : 'OFFLINE');
        if (this.container) this.container.classList.add('is-offline');
        this.setFaceBadge(label);
        this.setStatus('idle', label);
        this.renderAboutCard();
        this.scheduleOfflineRecoveryBanner();
        this.scheduleReconnect();
      };

      this.ws.onerror = () => {
        this.isBridgeConnected = false;
        const label = this.isEngineRestarting
          ? 'RESTARTING'
          : (this.hasConnectedOnce ? 'RECONNECTING' : 'OFFLINE');
        if (this.container) this.container.classList.add('is-offline');
        this.setFaceBadge(label);
        this.setStatus('idle', label);
        this.renderAboutCard();
        this.scheduleOfflineRecoveryBanner();
      };
    } catch (_) {
      this.scheduleReconnect();
    }
  }

  scheduleReconnect() {
    if (this.reconnectTimer) return;
    this.reconnectTimer = setTimeout(() => {
      this.reconnectTimer = null;
      this.connectWebSocket();
    }, 1500);
  }

  sendWsMessage(payload) {
    if (this.ws && this.ws.readyState === WebSocket.OPEN) {
      this.ws.send(JSON.stringify(payload));
    }
  }

  handleBridgeMessage(data) {
    const rawType = data.type || data.event || '';
    const type = rawType.toUpperCase();

    switch (type) {
      case 'INITIAL_STATE':
        if (data.model_mode) this.updateModelUI(data.model_mode);
        if (data.state) this.handleStateChange(data.state, data.details || {});
        break;

      case 'APP_INFO':
        this.appInfo = {
          ...this.appInfo,
          name: data.name || this.appInfo.name,
          version: data.version || this.appInfo.version,
          channel: data.channel || this.appInfo.channel,
          llm_provider: data.llm_provider || this.appInfo.llm_provider,
          tts_provider: data.tts_provider || this.appInfo.tts_provider,
        };
        this.renderAboutCard();
        break;

      case 'AUDIO_LEVEL': {
        const rms = Number.isFinite(data.rms) ? Math.max(0, data.rms) : 0;
        const peak = Number.isFinite(data.peak) ? Math.max(0, data.peak) : 0;
        if (this.visualizer) {
          this.visualizer.updateLevel(rms, peak);
        }
        const energy = Math.min(1, rms * 3.8 + peak * 0.45);
        if (this.currentState === 'listening') {
          if (energy > 0.14) {
            if (this.container) {
              this.container.classList.add('has-voice-signal');
              this.container.classList.remove('mic-silent', 'mic-disconnected');
            }
            this.setFaceBadge('HEARING...');
            if (this.voiceSignalTimer) clearTimeout(this.voiceSignalTimer);
            this.voiceSignalTimer = setTimeout(() => {
              if (this.container) this.container.classList.remove('has-voice-signal');
              if (this.currentState === 'listening') {
                this.setFaceBadge(this.listeningModeLabel || 'LISTENING');
              }
              this.voiceSignalTimer = null;
            }, 550);
          }
        }
        // Real-time cute mouth talking animation synced to Yum's voice
        if (this.visageMouthWave && this.currentState === 'speaking') {
          if (energy > 0.12) {
            // Open talking mouth (D-shape / rounded oval scaled by voice loudness)
            const openDepth = (51.5 + energy * 10.5).toFixed(1);
            const topLift = (50.0 - energy * 2.5).toFixed(1);
            this.visageMouthWave.setAttribute(
              'd',
              `M 48 50.5 Q 60 ${topLift} 72 50.5 Q 60 ${openDepth} 48 50.5 Z`
            );
            this.visageMouthWave.setAttribute('fill', '#FFFFFF');
          } else {
            this.visageMouthWave.setAttribute('d', this.MOUTH_SMILE);
            this.visageMouthWave.setAttribute('fill', 'none');
          }
        }
        break;
      }

      case 'STATE':
      case 'STATE_CHANGED':
        this.handleStateChange(data.state, data.details || data);
        break;

      case 'MODEL_MODE_CHANGED':
        if (data.mode) {
          this.updateModelUI(data.mode);
        }
        break;

      case 'TRANSCRIPTION':
        if (data.text) {
          this.currentSpokenText = '';
          if (data.source !== 'text') {
            this.addHistoryBubble('user', data.text);
            this.setUserPromptInCard(data.text);
          }
          this.setStatus('thinking', 'Thinking...');
        }
        break;

      case 'SPEAKING':
      case 'SPEECH_CHUNK':
        if (data.text) {
          this.handleIncomingSpeechChunk(data.text);
        }
        break;

      case 'ASSISTANT_RESPONSE':
        if (data.text) {
          this.finishSpeakingResponse(data.text);
        }
        break;

      case 'TOOL_EVENT':
        this.showToolEvent(data.tool || 'Action', data.status, data.details);
        break;

      case 'CONFIRMATION_REQUIRED':
        this.showConfirmation(data.message || 'Confirm action?');
        break;

      case 'CARD':
        this.showCard(data.title || 'Notice', data.content || '');
        break;

      case 'OVERLAY':
        if (window.electronAPI && window.electronAPI.sendOverlayCommand) {
          window.electronAPI.sendOverlayCommand(data);
        }
        break;

      case 'SETTINGS_DATA':
        this.updateSettingsUI(data);
        break;

      case 'VOICE_CHANGED':
        if (this.voiceSelect && data.voice) {
          this.voiceSelect.value = data.voice;
        }
        break;

      case 'INPUT_DEVICE_CHANGED':
        if (this.micSelect) {
          this.micSelect.value = data.device_index === null || data.device_index === undefined ? '' : String(data.device_index);
        }
        break;

      case 'TODOS_DATA':
        this.renderTodos(data.todos || []);
        break;

      case 'MEMORIES_DATA':
        this.renderMemories(data.facts || []);
        break;

      case 'TIMERS_DATA':
        this.renderTimers(data.text || '');
        break;

      case 'AUTOSTART_STATUS':
        if (this.autostartToggle && typeof data.enabled === 'boolean') {
          this.autostartToggle.checked = Boolean(data.enabled);
        }
        break;
    }
  }

  handleStateChange(state, details = {}) {
    const prevState = this.currentState;
    const wasSleepyOrYawning = this.isSleepy || this.isYawning;
    this.currentState = state;
    this.wakeFromSleepy();

    if (state !== 'listening') {
      if (this.voiceSignalTimer) {
        clearTimeout(this.voiceSignalTimer);
        this.voiceSignalTimer = null;
      }
      if (this.container) {
        this.container.classList.remove('has-voice-signal');
      }
    }

    if (this.container) {
      const classesToRemove = [];
      this.container.classList.forEach((cls) => {
        if (cls.startsWith('state-')) {
          classesToRemove.push(cls);
        }
      });
      classesToRemove.forEach(cls => this.container.classList.remove(cls));
      this.container.classList.add(`state-${state}`);

      if (details && details.mic_status === 'disconnected') {
        this.container.classList.add('mic-disconnected');
        this.container.classList.remove('mic-silent');
      } else if (details && details.mic_status === 'silent') {
        this.container.classList.add('mic-silent');
        this.container.classList.remove('mic-disconnected');
      } else if (details && details.mic_status === 'connected') {
        this.container.classList.remove('mic-disconnected', 'mic-silent');
      }
    }

    if (state === 'listening' && (prevState === 'idle' || wasSleepyOrYawning) && prevState !== 'listening') {
      this.triggerWakingPop();
    }

    if (state === 'executing_tool') {
      this.hadActiveWork = true;
    }

    if (state === 'idle' && (this.hadActiveWork || prevState === 'executing_tool' || prevState === 'thinking')) {
      this.hadActiveWork = false;
      this.triggerHappyDone();
    }

    if (this.visualizer) {
      this.visualizer.setMode(state);
    }

    // Reset mouth to cute smile when not speaking
    if (state !== 'speaking') {
      if (this.visageMouthWave) {
        if (state === 'listening') {
          // Cute slightly parted attentive mouth when listening
          this.visageMouthWave.setAttribute('d', 'M 50 51 Q 60 56 70 51');
          this.visageMouthWave.setAttribute('fill', 'none');
        } else if (state === 'thinking' || state === 'transcribing' || state === 'executing_tool') {
          // Cute small 'o' / pondering mouth when thinking
          this.visageMouthWave.setAttribute('d', 'M 55 51.5 Q 60 54 65 51.5');
          this.visageMouthWave.setAttribute('fill', 'none');
        } else {
          this.visageMouthWave.setAttribute('d', this.MOUTH_SMILE);
          this.visageMouthWave.setAttribute('fill', 'none');
        }
        this.visageMouthWave.style.strokeWidth = '4.4px';
      }
    }

    switch (state) {
      case 'idle': {
        const isDisconnected = details && details.mic_status === 'disconnected'
          || (this.container && this.container.classList.contains('mic-disconnected'));
        const isSilent = details && details.mic_status === 'silent'
          || (this.container && this.container.classList.contains('mic-silent'));
        if (isDisconnected) {
          this.setStatus('idle', 'No Mic');
          this.setFaceBadge('NO MIC');
        } else if (isSilent) {
          this.setStatus('idle', 'Ready');
          this.setFaceBadge('MIC QUIET');
        } else {
          this.setStatus('idle', 'Ready');
          this.setFaceBadge('');
        }
        this.hideStepBanner();
        if (this.pendingAutoDismissSeconds && this.isCardOpen && !this.isCardPinned) {
          this.scheduleAutoDismiss(this.pendingAutoDismissSeconds);
        }
        this.pendingAutoDismissSeconds = null;
        break;
      }

      case 'listening': {
        const modeLabel = details.mode === 'followup' ? 'Follow-up' : 'Listening...';
        this.listeningModeLabel = details.mode === 'followup' ? 'FOLLOW-UP' : 'LISTENING';
        this.currentSpokenText = '';
        this.pendingAutoDismissSeconds = null;
        this.setStatus('listening', modeLabel);
        this.setFaceBadge(this.listeningModeLabel);
        this.hideStepBanner();
        this.clearAutoDismiss();
        break;
      }

      case 'transcribing':
        this.setStatus('thinking', 'Transcribing...');
        this.setFaceBadge('HEARING...');
        break;

      case 'thinking':
        this.setStatus('thinking', 'Thinking...');
        this.setFaceBadge('THINKING');
        break;

      case 'executing_tool': {
        const toolName = details.tool || 'Action';
        this.setStatus('thinking', `Running: ${toolName}`);
        this.setFaceBadge('DOING');
        this.showStepBanner(`Tool: ${toolName}`, details.details || 'Executing action...', false);
        break;
      }

      case 'speaking':
        this.setStatus('speaking', 'Speaking...');
        this.setFaceBadge('');
        this.hideStepBanner();
        if (details.text) {
          this.handleIncomingSpeechChunk(details.text, Boolean(details.replace));
        }
        break;

      case 'confirmation':
        this.setStatus('listening', 'Safety Check');
        this.setFaceBadge('CONFIRM');
        this.showConfirmation(details.message || 'Confirm action?');
        break;
    }

    this.syncWindowSize();
  }

  handleIncomingSpeechChunk(sentence, replace = false) {
    if (!sentence || !sentence.trim() || !this.cardContent) return;

    this.closeDrawerSilent();
    this.isCardOpen = true;
    if (this.islandCard) this.islandCard.style.display = 'flex';

    const prevText = (this.currentSpokenText || '').trim();
    const nextText = sentence.trim();
    if (replace === true || (prevText.length > 0 && nextText.startsWith(prevText))) {
      this.currentSpokenText = sentence;
      this.cardContent.innerHTML = '';
      const span = document.createElement('span');
      span.className = 'spoken-sentence active';
      span.textContent = sentence;
      this.cardContent.appendChild(span);
      this.cardContent.scrollTop = this.cardContent.scrollHeight;
      this.updateBubbleOverflow();
      this.syncWindowSize();
      return;
    }

    if (this.cardContent.querySelector('.status-label') || this.currentSpokenText === '') {
      this.cardContent.innerHTML = '';
    }

    const prevActive = this.cardContent.querySelectorAll('.spoken-sentence.active');
    prevActive.forEach(el => {
      el.classList.remove('active');
      el.classList.add('past');
    });

    const isNewBlock = /^(?:\d+[\.\)]|[-*•]|\n)/.test(sentence.trim());

    const span = document.createElement('span');
    span.className = `spoken-sentence active ${isNewBlock ? 'is-block' : ''}`;
    span.textContent = sentence + ' ';
    this.cardContent.appendChild(span);

    this.currentSpokenText += sentence + ' ';

    this.updateBubbleOverflow();
    this.syncWindowSize();
    this.scrollToActiveSentence(span);
  }

  scrollToActiveSentence(span) {
    if (!span || !this.cardContent) return;
    requestAnimationFrame(() => {
      const container = this.cardContent;
      const spanTop = span.offsetTop;
      const containerHeight = container.clientHeight;

      const idealScrollTop = Math.max(0, spanTop - Math.round(containerHeight * 0.4));
      container.scrollTo({
        top: idealScrollTop,
        behavior: 'smooth'
      });
    });
  }

  setUserPromptInCard(promptText) {
    if (!promptText || !this.userPromptText || !this.cardUserPrompt || !this.cardContent) return;
    this.closeDrawerSilent();
    this.userPromptText.textContent = promptText;
    this.cardUserPrompt.style.display = 'flex';
    this.isCardOpen = true;
    if (this.islandCard) this.islandCard.style.display = 'flex';
    this.cardContent.innerHTML = '<span class="status-label">Thinking...</span>';
    this.syncWindowSize();
  }

  finishSpeakingResponse(fullText) {
    this.closeDrawerSilent();
    this.currentSpokenText = fullText;
    this.isCardOpen = true;
    if (this.islandCard) this.islandCard.style.display = 'flex';

    if (this.cardContent) {
      const prevScrollTop = this.cardContent.scrollTop;
      this.cardContent.innerHTML = this.parseMarkdown(fullText);
      this.attachCodeCopyHandlers(this.cardContent);
      this.cardContent.scrollTop = prevScrollTop;
    }

    this.addHistoryBubble('assistant', fullText);
    this.updateBubbleOverflow();
    this.syncWindowSize();

    const hasCode = Boolean(this.cardContent && this.cardContent.querySelector('.code-card'));
    this.pendingAutoDismissSeconds = null;
    if (!this.isCardPinned && !hasCode) {
      const words = (fullText || '').split(/\s+/).length;
      const dynamicDismissTime = Math.min(35, Math.max(10, Math.round(words * 0.28)));
      if (this.currentState === 'speaking') {
        this.pendingAutoDismissSeconds = dynamicDismissTime;
      } else {
        this.scheduleAutoDismiss(dynamicDismissTime);
      }
    } else {
      this.clearAutoDismiss();
    }
  }

  scheduleAutoDismiss(seconds = 10) {
    if (this.isCardPinned) {
      this.clearAutoDismiss();
      return;
    }
    this.clearAutoDismiss();
    this.autoDismissRemaining = seconds;
    if (this.autoDismissTimerEl) {
      this.autoDismissTimerEl.style.display = 'inline-block';
      this.autoDismissTimerEl.textContent = `${this.autoDismissRemaining}s`;
    }

    this.autoDismissInterval = setInterval(() => {
      this.autoDismissRemaining--;
      if (this.autoDismissRemaining <= 0) {
        this.clearAutoDismiss();
        if (!this.isCardPinned) {
          this.closeCard();
        }
      } else if (this.autoDismissTimerEl) {
        this.autoDismissTimerEl.textContent = `${this.autoDismissRemaining}s`;
      }
    }, 1000);
  }

  clearAutoDismiss() {
    if (this.autoDismissInterval) {
      clearInterval(this.autoDismissInterval);
      this.autoDismissInterval = null;
    }
    if (this.autoDismissTimerEl) {
      this.autoDismissTimerEl.style.display = 'none';
    }
  }

  togglePinCard() {
    this.isCardPinned = !this.isCardPinned;
    this.updatePinUI();
    if (this.isCardPinned) {
      this.clearAutoDismiss();
    } else if (this.currentState === 'idle') {
      const hasCode = Boolean(this.cardContent && this.cardContent.querySelector('.code-card'));
      if (!hasCode) {
        this.scheduleAutoDismiss(8);
      }
    }
  }

  updatePinUI() {
    if (!this.pinCardBtn) return;
    if (this.isCardPinned) {
      this.pinCardBtn.textContent = 'Pinned';
      this.pinCardBtn.classList.add('pinned');
    } else {
      this.pinCardBtn.textContent = 'Pin';
      this.pinCardBtn.classList.remove('pinned');
    }
  }

  closeCard() {
    this.clearAutoDismiss();
    this.isCardOpen = false;
    if (this.islandCard) this.islandCard.style.display = 'none';
    if (this.cardUserPrompt) this.cardUserPrompt.style.display = 'none';
    this.syncWindowSize();
  }

  submitQuery(text) {
    this.addHistoryBubble('user', text);
    this.setUserPromptInCard(text);
    this.currentSpokenText = '';
    this.sendWsMessage({ type: 'TEXT_INPUT', text });
    this.setStatus('thinking', 'Processing...');
    this.syncWindowSize();
  }

  setModelMode(mode) {
    this.modelMode = mode;
    this.updateModelUI(mode);
    this.sendWsMessage({ type: 'SET_MODEL_MODE', mode });
  }

  updateModelUI(mode) {
    this.modelMode = mode;
    if (!this.modelToggleBtn || !this.modelIcon || !this.modelName) return;
    if (mode === 'brain') {
      this.modelToggleBtn.className = 'mono-pill-btn mode-brain';
      this.modelIcon.textContent = '🧠';
      this.modelName.textContent = 'Agent';
    } else {
      this.modelToggleBtn.className = 'mono-pill-btn';
      this.modelIcon.textContent = '⚡';
      this.modelName.textContent = 'Chat';
    }
  }

  setStatus(stateClass, text) {
    if (this.statusLabel) {
      this.statusLabel.textContent = text;
    }
  }

  showToolEvent(tool, status, details) {
    this.hadActiveWork = true;
    this.showStepBanner(`Tool: ${tool}`, details || status, false);
  }

  showConfirmation(message) {
    this.showStepBanner('Safety Confirmation', message, true);
  }

  showStepBanner(title, desc, isConfirmation = false) {
    if (!this.stepBanner) return;
    if (this.stepTitle) this.stepTitle.textContent = title;
    if (this.stepDesc) this.stepDesc.textContent = desc;
    this.stepBanner.classList.toggle('is-confirmation', Boolean(isConfirmation));
    const spinner = document.getElementById('step-spinner');
    if (spinner) spinner.style.display = isConfirmation ? 'none' : '';
    if (this.confirmActions) this.confirmActions.style.display = isConfirmation ? 'flex' : 'none';
    this.stepBanner.style.display = 'flex';
    this.syncWindowSize();
  }

  hideStepBanner() {
    if (this.stepBanner) {
      this.stepBanner.style.display = 'none';
      this.stepBanner.classList.remove('is-confirmation');
    }
    if (this.confirmActions) this.confirmActions.style.display = 'none';
    this.syncWindowSize();
  }

  closeDrawerSilent() {
    this.isDrawerOpen = false;
    if (this.managementDrawer) this.managementDrawer.style.display = 'none';
  }

  updateBubbleOverflow() {
    if (!this.cardContent || !this.expandCardBtn) return;
    requestAnimationFrame(() => {
      if (!this.cardContent || !this.expandCardBtn) return;
      const isOverflowing = this.cardContent.scrollHeight > 112;
      this.expandCardBtn.style.display = (isOverflowing || this.isBubbleExpanded) ? 'inline-block' : 'none';
      this.expandCardBtn.textContent = this.isBubbleExpanded ? 'Collapse' : 'Expand';
    });
  }

  closeCardSilent() {
    this.clearAutoDismiss();
    this.isCardOpen = false;
    this.isBubbleExpanded = false;
    if (this.islandCard) {
      this.islandCard.style.display = 'none';
      this.islandCard.classList.remove('is-bubble-expanded');
    }
    if (this.expandCardBtn) this.expandCardBtn.style.display = 'none';
    if (this.cardUserPrompt) this.cardUserPrompt.style.display = 'none';
  }

  showCard(title, content) {
    this.closeDrawerSilent();
    this.isCardOpen = true;
    this.isBubbleExpanded = false;
    if (this.islandCard) {
      this.islandCard.style.display = 'flex';
      this.islandCard.classList.remove('is-bubble-expanded');
    }
    const tag = document.getElementById('card-tag');
    if (tag) tag.textContent = title;
    if (this.cardContent) {
      this.cardContent.innerHTML = this.parseMarkdown(content);
      this.attachCodeCopyHandlers(this.cardContent);
    }
    this.updateBubbleOverflow();
    this.syncWindowSize();
  }

  toggleDrawer(tabName = 'chat') {
    if (!this.managementDrawer) return;
    if (this.isDrawerOpen && this.activeTab === tabName) {
      this.isDrawerOpen = false;
      this.managementDrawer.style.display = 'none';
    } else {
      this.closeCardSilent();
      this.isDrawerOpen = true;
      this.managementDrawer.style.display = 'flex';
      this.switchTab(tabName);
    }
    this.syncWindowSize();
  }

  switchTab(tabName) {
    this.activeTab = tabName;
    this.tabBtns.forEach(btn => {
      btn.classList.toggle('active', btn.getAttribute('data-tab') === tabName);
    });
    this.tabPanes.forEach(pane => {
      pane.classList.toggle('active', pane.id === `tab-pane-${tabName}`);
    });

    if (tabName === 'tasks') {
      this.sendWsMessage({ type: 'GET_TODOS' });
    } else if (tabName === 'memory') {
      this.sendWsMessage({ type: 'GET_MEMORIES' });
    } else if (tabName === 'settings') {
      this.sendWsMessage({ type: 'GET_APP_INFO' });
      this.sendWsMessage({ type: 'GET_SETTINGS' });
      this.sendWsMessage({ type: 'GET_TIMERS' });
      this.renderAboutCard();
    }
    this.syncWindowSize();
  }

  renderTodos(todos) {
    if (!this.todosList) return;
    this.todosList.innerHTML = '';

    const pendingCount = todos.filter(t => !t.completed).length;
    if (this.tasksBadge) {
      if (pendingCount > 0) {
        this.tasksBadge.textContent = pendingCount;
        this.tasksBadge.style.display = 'inline-block';
      } else {
        this.tasksBadge.style.display = 'none';
      }
    }

    if (todos.length === 0) {
      this.todosList.innerHTML = '<div class="pane-empty">No active tasks.</div>';
      return;
    }

    todos.forEach((todo) => {
      const item = document.createElement('div');
      item.className = `todo-item ${todo.completed ? 'completed' : ''}`;

      const check = document.createElement('input');
      check.type = 'checkbox';
      check.className = 'todo-check';
      check.checked = Boolean(todo.completed);
      check.addEventListener('change', () => {
        this.sendWsMessage({ type: 'COMPLETE_TODO', id: todo.id });
      });

      const text = document.createElement('span');
      text.className = 'todo-text';
      text.textContent = todo.task;

      const meta = document.createElement('span');
      meta.className = 'todo-due';
      meta.textContent = todo.due_date || 'today';

      const delBtn = document.createElement('button');
      delBtn.className = 'item-del-btn';
      delBtn.textContent = '✕';
      delBtn.title = 'Delete task';
      delBtn.setAttribute('aria-label', 'Delete task');
      delBtn.addEventListener('click', (e) => {
        e.stopPropagation();
        this.sendWsMessage({ type: 'DELETE_TODO', id: todo.id });
      });

      item.appendChild(check);
      item.appendChild(text);
      item.appendChild(meta);
      item.appendChild(delBtn);
      this.todosList.appendChild(item);
    });
  }

  renderMemories(facts) {
    if (!this.memoryList) return;
    this.memoryList.innerHTML = '';

    if (this.memoryBadge) {
      if (facts && facts.length > 0) {
        this.memoryBadge.textContent = String(facts.length);
        this.memoryBadge.style.display = 'inline-block';
      } else {
        this.memoryBadge.style.display = 'none';
      }
    }

    if (!facts || facts.length === 0) {
      this.memoryList.innerHTML = '<div class="pane-empty">No saved facts yet.</div>';
      return;
    }

    facts.forEach((fact) => {
      const card = document.createElement('div');
      card.className = 'memory-card';

      const header = document.createElement('div');
      header.className = 'memory-header';

      const keySpan = document.createElement('span');
      keySpan.className = 'memory-key';
      keySpan.textContent = fact.key;

      const confBadge = document.createElement('span');
      confBadge.className = 'memory-conf';
      const pct = Math.round((fact.confidence || 1.0) * 100);
      confBadge.textContent = `${pct}%`;

      const delBtn = document.createElement('button');
      delBtn.className = 'item-del-btn';
      delBtn.textContent = '✕';
      delBtn.title = 'Delete fact';
      delBtn.setAttribute('aria-label', 'Delete fact');
      delBtn.addEventListener('click', (e) => {
        e.stopPropagation();
        this.sendWsMessage({ type: 'DELETE_MEMORY', key: fact.key });
      });

      header.appendChild(keySpan);
      header.appendChild(confBadge);
      header.appendChild(delBtn);

      const valDiv = document.createElement('div');
      valDiv.className = 'memory-value';
      valDiv.textContent = fact.value;

      card.appendChild(header);
      card.appendChild(valDiv);
      this.memoryList.appendChild(card);
    });
  }

  renderTimers(timersText) {
    if (!this.timersDisplay) return;
    this.timersDisplay.textContent = '';
    if (!timersText || timersText.includes('No active')) {
      const empty = document.createElement('span');
      empty.className = 'pane-empty';
      empty.textContent = 'No active timers.';
      this.timersDisplay.appendChild(empty);
    } else {
      const pre = document.createElement('pre');
      pre.className = 'timers-text';
      pre.textContent = String(timersText);
      this.timersDisplay.appendChild(pre);
    }
  }

  updateSettingsUI(data) {
    if (this.micSelect && Array.isArray(data.input_devices)) {
      this.micSelect.innerHTML = '<option value="">Default Microphone</option>';
      data.input_devices.forEach((dev) => {
        const opt = document.createElement('option');
        opt.value = String(dev.index);
        opt.textContent = `${dev.name} (#${dev.index})`;
        if (data.current_device_index !== null && data.current_device_index === dev.index) {
          opt.selected = true;
        }
        this.micSelect.appendChild(opt);
      });
    }

    if (this.voiceSelect && Array.isArray(data.voices)) {
      this.voiceSelect.innerHTML = '';
      data.voices.forEach((v) => {
        const id = typeof v === 'string' ? v : v.id;
        const label = typeof v === 'string' ? v : `${v.id} (${v.name})`;
        if (!id) return;
        const opt = document.createElement('option');
        opt.value = id;
        opt.textContent = label;
        if (data.current_voice && data.current_voice === id) {
          opt.selected = true;
        }
        this.voiceSelect.appendChild(opt);
      });
    }

    if (this.autostartToggle && typeof data.autostart_enabled === 'boolean') {
      this.autostartToggle.checked = data.autostart_enabled;
    }
  }

  toggleInputBar(forceOpen = false) {
    if (!this.inputBar || !this.promptInput) return;
    const isVisible = this.inputBar.style.display === 'flex';
    if (forceOpen || !isVisible) {
      this.inputBar.style.display = 'flex';
      this.setClickThrough(false);
      this.promptInput.focus();
    } else {
      this.inputBar.style.display = 'none';
    }
    this.syncWindowSize();
  }

  foldIsland(force = false) {
    this.clearAutoDismiss();
    if (force || !this.isCardPinned) {
      this.isCardOpen = false;
      if (this.islandCard) this.islandCard.style.display = 'none';
      if (this.cardUserPrompt) this.cardUserPrompt.style.display = 'none';
    }
    this.isDrawerOpen = false;
    if (this.managementDrawer) this.managementDrawer.style.display = 'none';
    if (this.inputBar) this.inputBar.style.display = 'none';
    this.hideStepBanner();
    this.syncWindowSize();
  }

  addHistoryBubble(role, text) {
    if (!text || !this.historyStream) return;
    const emptyEl = this.historyStream.querySelector('.pane-empty');
    if (emptyEl) emptyEl.remove();

    const bubble = document.createElement('div');
    bubble.className = `history-bubble ${role}`;
    bubble.innerHTML = this.parseMarkdown(text);
    this.attachCodeCopyHandlers(bubble);
    this.historyStream.appendChild(bubble);
    this.historyStream.scrollTop = this.historyStream.scrollHeight;
  }

  parseMarkdown(text) {
    if (!text) return '';
    const escapeHtml = (str) => String(str)
      .replace(/&/g, '&amp;')
      .replace(/</g, '&lt;')
      .replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;');

    const codeBlocks = [];
    const withPlaceholders = String(text).replace(/```([a-zA-Z0-9_\-\+]*)\r?\n([\s\S]*?)```/g, (_match, lang, rawCode) => {
      const language = escapeHtml((lang || '').trim() || 'code');
      const trimmed = rawCode.trim();
      const idx = codeBlocks.length;
      codeBlocks.push(
        `<div class="code-card">` +
          `<div class="code-header">` +
            `<span class="code-lang">${language}</span>` +
            `<button class="code-copy-btn" data-code="${encodeURIComponent(trimmed)}">Copy</button>` +
          `</div>` +
          `<pre class="code-content"><code>${escapeHtml(trimmed)}</code></pre>` +
        `</div>`
      );
      return `\u0000CODEBLOCK_${idx}\u0000`;
    });

    let html = escapeHtml(withPlaceholders);
    html = html.replace(/`([^`]+)`/g, '<code class="inline-code">$1</code>');
    html = html.replace(/\*\*([^*]+)\*\*/g, '<strong>$1</strong>');
    html = html.replace(/\*([^*]+)\*/g, '<em>$1</em>');
    html = html.replace(/\r?\n/g, '<br/>');

    return html.replace(/\u0000CODEBLOCK_(\d+)\u0000/g, (_m, i) => codeBlocks[Number(i)] || '');
  }

  attachCodeCopyHandlers(container) {
    if (!container) return;
    const btns = container.querySelectorAll('.code-copy-btn');
    btns.forEach((btn) => {
      btn.addEventListener('click', (e) => {
        e.stopPropagation();
        const code = decodeURIComponent(btn.getAttribute('data-code') || '');
        navigator.clipboard.writeText(code).then(() => {
          btn.textContent = '✔ Copied!';
          setTimeout(() => {
            btn.textContent = 'Copy';
          }, 1800);
        });
      });
    });
  }

  async loadAppVersionAndStatus() {
    if (!window.electronAPI) return;
    try {
      if (window.electronAPI.getAppVersion) {
        const info = await window.electronAPI.getAppVersion();
        if (info) {
          if (info.name) this.appInfo.name = info.name;
          if (info.version) this.appInfo.version = info.version;
          if (info.channel) this.appInfo.channel = info.channel;
          if (info.platform) this.applyPlatformLabels(info.platform);
        }
      }
    } catch (_) {}
    this.renderAboutCard();
  }

  applyPlatformLabels(platform) {
    const isLinux = platform === 'linux';
    if (this.autostartLabel) {
      this.autostartLabel.textContent = isLinux ? 'Start Yum on Login' : 'Start Yum with Windows';
    }
    if (this.hudWakeShortcut) {
      this.hudWakeShortcut.textContent = isLinux ? 'Alt+Y / Super+Alt+Space' : 'Alt+Y / Win+Alt+Space';
    }
    if (this.voiceWakeBtn) {
      this.voiceWakeBtn.title = isLinux
        ? 'Wake Yum & Listen (Alt+Y / Super+Alt+Space)'
        : 'Wake Yum & Listen (Alt+Y / Win+Alt+Space)';
    }
  }

  renderAboutCard() {
    if (this.aboutAppName) {
      this.aboutAppName.textContent = this.appInfo.name || 'Yum AI Companion';
    }
    if (this.aboutVersionBadge) {
      this.aboutVersionBadge.textContent = `v${this.appInfo.version || '1.0.0'}`;
    }
    if (this.aboutBridgeState) {
      if (this.isEngineRestarting) {
        this.aboutBridgeState.textContent = 'Restarting...';
      } else if (this.isBridgeConnected) {
        this.aboutBridgeState.textContent = 'Connected';
      } else {
        this.aboutBridgeState.textContent = 'Offline';
      }
    }
    if (this.aboutLlmProvider) {
      this.aboutLlmProvider.textContent = this.appInfo.llm_provider || '—';
    }
    if (this.aboutTtsProvider) {
      this.aboutTtsProvider.textContent = this.appInfo.tts_provider || '—';
    }
  }

  clearOfflineRecoveryTimer() {
    if (this.offlineHintTimer) {
      clearTimeout(this.offlineHintTimer);
      this.offlineHintTimer = null;
    }
  }

  scheduleOfflineRecoveryBanner() {
    if (this.isBridgeConnected || this.offlineHintDismissed || this.offlineHintTimer) return;
    this.offlineHintTimer = setTimeout(() => {
      this.offlineHintTimer = null;
      if (!this.isBridgeConnected && !this.offlineHintDismissed && this.offlineRecoveryBanner) {
        if (this.offlineRecoveryText) {
          this.offlineRecoveryText.textContent = this.isEngineRestarting ? 'Restarting AI Engine...' : 'AI Engine Offline';
        }
        if (this.offlineRecoveryDesc) {
          this.offlineRecoveryDesc.textContent = this.isEngineRestarting
            ? 'Starting Yum backend and reconnecting bridge...'
            : 'Yum\'s local engine is not responding. Restart it or open Setup Wizard.';
        }
        this.offlineRecoveryBanner.style.display = 'flex';
        this.syncWindowSize();
      }
    }, 5200);
  }

  hideOfflineRecoveryBanner() {
    if (this.offlineRecoveryBanner && this.offlineRecoveryBanner.style.display !== 'none') {
      this.offlineRecoveryBanner.style.display = 'none';
      this.syncWindowSize();
    }
  }

  async triggerEngineRestart() {
    if (!window.electronAPI || !window.electronAPI.restartEngine || this.isEngineRestarting) return;
    this.isEngineRestarting = true;
    this.offlineHintDismissed = false;
    this.renderAboutCard();
    if (this.restartEngineBtn) {
      this.restartEngineBtn.disabled = true;
      this.restartEngineBtn.textContent = 'Restarting...';
    }
    if (this.offlineRestartBtn) {
      this.offlineRestartBtn.disabled = true;
      this.offlineRestartBtn.textContent = 'Restarting...';
    }
    if (this.offlineRecoveryText) {
      this.offlineRecoveryText.textContent = 'Restarting AI Engine...';
    }
    try {
      await window.electronAPI.restartEngine();
    } catch (_) {}
    this.isEngineRestarting = false;
    if (this.restartEngineBtn) {
      this.restartEngineBtn.disabled = false;
      this.restartEngineBtn.textContent = 'Restart Engine';
    }
    if (this.offlineRestartBtn) {
      this.offlineRestartBtn.disabled = false;
      this.offlineRestartBtn.textContent = 'Restart Engine';
    }
    this.renderAboutCard();
    if (!this.isBridgeConnected) {
      if (this.reconnectTimer) {
        clearTimeout(this.reconnectTimer);
        this.reconnectTimer = null;
      }
      this.connectWebSocket();
    }
  }

  /**
   * Synchronizes the CSS expanded state AND resizes the Electron window
   * so that when Yum is idle, the OS window is tiny (~150x76) and never blocks the screen.
   */
  syncWindowSize() {
    const isExpanded = Boolean(
      (this.inputBar && this.inputBar.style.display === 'flex') ||
      (this.stepBanner && this.stepBanner.style.display !== 'none') ||
      (this.offlineRecoveryBanner && this.offlineRecoveryBanner.style.display !== 'none') ||
      (this.isCardOpen && this.islandCard && this.islandCard.style.display !== 'none') ||
      (this.isDrawerOpen && this.managementDrawer && this.managementDrawer.style.display !== 'none')
    );

    if (this.container) {
      this.container.classList.toggle('is-expanded', isExpanded);
    }

    // Measure actual DOM height after layout and resize Electron window tightly
    if (this.resizeTimeout) clearTimeout(this.resizeTimeout);
    this.resizeTimeout = setTimeout(() => {
      if (!window.electronAPI || !window.electronAPI.resizeWindow) return;
      if (!isExpanded) {
        // Compact idle face box window (108px height preserves drop-shadow & listening glow)
        window.electronAPI.resizeWindow({ width: 150, height: 108 });
        if (this.container && !this.container.classList.contains('is-hovered')) {
          this.setClickThrough(true);
        }
      } else {
        const rect = this.container ? this.container.getBoundingClientRect() : { width: 344, height: 320 };
        const targetW = 376;
        const targetH = Math.max(132, Math.min(560, Math.ceil(rect.height) + 40));
        window.electronAPI.resizeWindow({ width: targetW, height: targetH });
      }
    }, 20);
  }
}

// Export for global access & testability
window.YumDynamicIsland = YumDynamicIsland;

// Initialize on DOM ready
window.addEventListener('DOMContentLoaded', () => {
  window.yumIsland = new YumDynamicIsland();
});
