const { contextBridge, ipcRenderer } = require('electron');

contextBridge.exposeInMainWorld('wizardAPI', {
  getAppVersion: () => ipcRenderer.invoke('get-app-version'),
  getDiagnostics: () => ipcRenderer.invoke('wizard:get-diagnostics'),
  getConfig: () => ipcRenderer.invoke('wizard:get-config'),
  saveConfig: (config) => ipcRenderer.invoke('wizard:save-config', config),
  testProvider: (payload) => ipcRenderer.invoke('wizard:test-provider', payload),
  downloadTts: () => ipcRenderer.invoke('wizard:download-tts'),
  onTtsProgress: (callback) => {
    const handler = (_event, data) => callback(data);
    ipcRenderer.on('wizard:tts-progress', handler);
    return () => ipcRenderer.removeListener('wizard:tts-progress', handler);
  },
  getAutostartStatus: () => ipcRenderer.invoke('get-autostart-status'),
  toggleAutostart: () => ipcRenderer.invoke('toggle-autostart'),
  completeAndLaunch: (options) => ipcRenderer.invoke('wizard:complete-and-launch', options),
  closeWindow: () => ipcRenderer.send('wizard:close'),
  minimizeWindow: () => ipcRenderer.send('wizard:minimize'),
  openExternal: (url) => ipcRenderer.invoke('wizard:open-external', url),
  openLogsFolder: () => ipcRenderer.invoke('open-logs-folder'),
});
