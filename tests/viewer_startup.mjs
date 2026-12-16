// Run with Node 22+ after :app:offlineAssets. Exercise the actual shipped module.
// The Android WebView can leave VideoDecoder.flush() pending forever (noVNC #2034).
import assert from 'node:assert/strict';
import { test } from 'node:test';

const browser = new URL('../android/app/build/offlineAssets/novnc/core/util/browser.js', import.meta.url);
globalThis.window = globalThis;
globalThis.addEventListener = () => {};
globalThis.document = {
    documentElement: {},
    createElement: () => ({style: {}, appendChild() {}, offsetWidth: 100}),
    body: {appendChild(child) { child.parentNode = this; }, removeChild() {}},
};
globalThis.EncodedVideoChunk = class {};

test('desktop startup does not wait for a hung Android video decoder', async () => {
    let finish;
    globalThis.VideoDecoder = class {
        static async isConfigSupported() { return {supported: true}; }
        constructor(callbacks) { this.output = callbacks.output; }
        configure() {}
        decode() {}
        flush() {
            return new Promise(resolve => {
                finish = () => { this.output({close() {}}); resolve(); };
            });
        }
    };
    let timer;
    try {
        const module = await Promise.race([
            import(browser),
            new Promise((_, reject) => {
                timer = setTimeout(() => reject(new Error('noVNC startup blocked on VideoDecoder.flush()')), 2000);
            }),
        ]);
        assert.equal(module.supportsWebCodecsH264Decode, false);
        finish();
        await new Promise(resolve => setImmediate(resolve));
        assert.equal(module.supportsWebCodecsH264Decode, true);
    } finally {
        clearTimeout(timer);
    }
});

test('a rejected codec check leaves the desktop usable without H.264', async () => {
    globalThis.VideoDecoder = class {
        static async isConfigSupported() { throw new Error('Codec unavailable'); }
    };
    const module = await import(browser.href + '?unavailable');
    await new Promise(resolve => setImmediate(resolve));
    assert.equal(module.supportsWebCodecsH264Decode, false);
});

test('the viewer also loads on WebViews without WebCodecs', async () => {
    delete globalThis.VideoDecoder;
    const module = await import(browser.href + '?missing');
    assert.equal(module.supportsWebCodecsH264Decode, false);
});
