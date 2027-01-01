const { contextBridge, ipcRenderer } = require('electron');

contextBridge.exposeInMainWorld('overlayAPI', {
  onCommand: (cb) => ipcRenderer.on('overlay-command', (_e, cmd) => cb(cmd)),
  notifyEmpty: () => ipcRenderer.send('overlay-empty'),
});
