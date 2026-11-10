// Import-map shim for the binding's Node-only branch (see index.html).
// Never called in a browser: engine.js reads the .wasm from disk under Node
// only; the browser branch fetches it over http.
export function readFileSync() {
  throw new Error('node:fs is unavailable in the browser (kylinmask-lite browser branch must not use it)');
}

export default { readFileSync };
