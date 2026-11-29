// The only bridge between the native shell and the page it shows (the hosted Land Registry app, or the built-in
// connection screen). It exposes a tiny, safe API: the web app can learn it's running in the desktop shell and
// receive a .landreg file opened from the OS; the built-in error page can read connection info, change the server
// address, and retry. Everything else about the page is unchanged from the browser.
const { contextBridge, ipcRenderer } = require("electron");

contextBridge.exposeInMainWorld("landRegistryDesktop", {
  isDesktop: true,
  info: () => ipcRenderer.invoke("landregistry:info"),
  retry: () => ipcRenderer.invoke("landregistry:retry"),
  setServer: (url) => ipcRenderer.invoke("landregistry:set-url", url),
  // Register a handler for a file opened from the OS. Returns an unsubscribe function.
  onOpenPack: (cb) => {
    const h = (_e, payload) => { try { cb(payload); } catch { /* ignore */ } };
    ipcRenderer.on("landregistry:open-pack", h);
    return () => ipcRenderer.removeListener("landregistry:open-pack", h);
  },
});
