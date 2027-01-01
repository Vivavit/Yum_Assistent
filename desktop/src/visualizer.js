/**
 * Pure Black & White Monochrome Waveform Visualizer
 * Strictly #FFFFFF and #000000 (no color accents).
 */

class DynamicIslandVisualizer {
  constructor(canvasId = 'visualizer-canvas', avatarId = 'avatar-ring') {
    this.canvas = document.getElementById(canvasId);
    this.ctx = this.canvas ? this.canvas.getContext('2d') : null;
    this.avatarEl = document.getElementById(avatarId);

    this.targetLevel = 0.0;
    this.currentLevel = 0.0;
    this.peakLevel = 0.0;
    this.phase = 0;
    this.animationId = null;
    this.active = false;
    this.mode = 'idle';
    this.micBars = document.querySelectorAll('#mic-eq .mic-bar');

    this.setupDpr();
    window.addEventListener('resize', () => this.setupDpr());
  }

  setupDpr() {
    if (!this.canvas || !this.ctx) return;
    const dpr = window.devicePixelRatio || 1;
    const rect = this.canvas.getBoundingClientRect();
    const w = (rect.width && rect.width > 0) ? rect.width : 60;
    const h = (rect.height && rect.height > 0) ? rect.height : 16;

    this.canvas.width = Math.round(w * dpr);
    this.canvas.height = Math.round(h * dpr);
    this.ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    this.displayW = w;
    this.displayH = h;
  }

  setMode(mode) {
    this.mode = mode;
    if (mode === 'idle') {
      this.targetLevel = 0.0;
    } else if (mode === 'listening') {
      this.targetLevel = 0.14;
    } else if (mode === 'thinking' || mode === 'transcribing' || mode === 'executing_tool') {
      this.targetLevel = 0.28;
    } else if (mode === 'speaking') {
      this.targetLevel = 0.45;
    }
    this._wake();
  }

  _wake() {
    if (this.active && !this.animationId) this._tick();
  }

  start() {
    if (this.active) return;
    this.active = true;
    this._tick();
  }

  stop() {
    this.active = false;
    if (this.animationId) {
      cancelAnimationFrame(this.animationId);
      this.animationId = null;
    }
  }

  _tick() {
    this.animationId = null;
    if (!this.active) return;

    if (this.mode === 'idle') {
      this.targetLevel *= 0.85;
      if (this.targetLevel < 0.002) this.targetLevel = 0;
    }

    const effectiveTarget = this.mode === 'idle' ? 0 : this.targetLevel;
    const alpha = effectiveTarget > this.currentLevel ? 0.38 : 0.14;
    this.currentLevel += (effectiveTarget - this.currentLevel) * alpha;
    if (this.currentLevel < 0.001 && effectiveTarget === 0) {
      this.currentLevel = 0;
    }
    this.currentLevel = Math.max(0, Math.min(1, this.currentLevel));

    this.phase += this.mode === 'speaking' ? 0.22 : (this.mode === 'listening' ? 0.14 : 0.06);

    if (this.avatarEl) {
      this.avatarEl.style.setProperty('--audio-energy', this.currentLevel.toFixed(3));
    }

    if (!this.micBars || !this.micBars.length) {
      this.micBars = document.querySelectorAll('#mic-eq .mic-bar');
    }
    if (this.micBars && this.micBars.length) {
      const weights = [0.55, 0.9, 1.0, 0.85, 0.5];
      const isAudioActive = this.mode === 'listening' || this.mode === 'speaking';
      this.micBars.forEach((bar, idx) => {
        if (!bar) return;
        if (isAudioActive) {
          const w = weights[idx % weights.length];
          const ripple = 0.12 * Math.sin(this.phase + idx * 1.15);
          const scale = Math.max(0.25, Math.min(1.35, 0.3 + this.currentLevel * 0.95 * w + ripple));
          bar.style.transform = `scaleY(${scale.toFixed(3)})`;
        } else if (bar.style.transform) {
          bar.style.transform = '';
        }
      });
    }

    // Lightweight null-safe canvas draw only when visible
    if (this.ctx && this.canvas && this.displayW > 0 && this.displayH > 0 && this.canvas.offsetParent !== null) {
      this.ctx.clearRect(0, 0, this.displayW, this.displayH);
      const bars = 5;
      const gap = 4;
      const barW = Math.max(2, (this.displayW - gap * (bars - 1)) / bars);
      const weights = [0.55, 0.9, 1.0, 0.85, 0.5];
      this.ctx.fillStyle = '#FFFFFF';
      for (let i = 0; i < bars; i++) {
        const w = weights[i];
        const ripple = 0.1 * Math.sin(this.phase + i * 1.15);
        const h = Math.max(2, Math.min(this.displayH, this.displayH * (0.15 + this.currentLevel * 0.85 * w + ripple)));
        const x = i * (barW + gap);
        const y = (this.displayH - h) / 2;
        this.ctx.fillRect(x, y, barW, h);
      }
    }

    // Pause the rAF loop entirely while fully idle; setMode() resumes it.
    if (this.mode === 'idle' && this.currentLevel === 0) return;
    this.animationId = requestAnimationFrame(() => this._tick());
  }

  updateLevel(rms, peak = 0.0) {
    const validRms = Number.isFinite(rms) ? Math.max(0, rms) : 0;
    const validPeak = Number.isFinite(peak) ? Math.max(0, peak) : 0;
    const rawBoost = Math.max(0.04, validRms * 3.6 + validPeak * 0.45);
    this.targetLevel = Math.min(1.0, Math.pow(rawBoost, 0.78));
    this.peakLevel = Math.max((this.peakLevel || 0) * 0.9, validPeak);
    if (this.mode !== 'idle') this._wake();
  }
}

window.DynamicIslandVisualizer = DynamicIslandVisualizer;
