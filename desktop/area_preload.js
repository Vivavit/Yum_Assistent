const { contextBridge, ipcRenderer } = require('electron');

contextBridge.exposeInMainWorld('areaAPI', {
  submit: (rect) => ipcRenderer.send('area-selected', rect),
  cancel: () => ipcRenderer.send('area-cancel'),
});
