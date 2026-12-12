import RFB from './novnc/core/rfb.js';

// noVNC accepts a raw, ordered byte channel. Bluetooth carries the RFB payload;
// there is no WebSocket server or remote page in the APK.
const channel = {
    binaryType: 'arraybuffer', protocol: '', readyState: 1,
    onerror: null, onmessage: null, onopen: null, onclose: null,
    send(bytes) {
        const input = new Uint8Array(bytes);
        for (let i = 0; i < input.length; i += 12288) {
            Pi.write(btoa(String.fromCharCode(...input.subarray(i, i + 12288))));
        }
    },
    close() {
        if (this.readyState === 3) return;
        this.readyState = 3;
        if (this.onclose) this.onclose({code: 1000, reason: 'Detached', wasClean: true});
    }
};

// Some Android WebViews measure a percentage-height document at zero until
// the first layout or rotation. Use the actual viewport, including IME changes.
function resizeDesktop() {
    const height = Math.max(1, window.innerHeight);
    document.documentElement.style.height = height + 'px';
    document.getElementById('screen').style.height = height + 'px';
}
window.addEventListener('resize', resizeDesktop);
resizeDesktop();
const rfb = new RFB(document.getElementById('screen'), channel, {shared: true});
rfb.scaleViewport = true;
rfb.compressionLevel = 6;
rfb.qualityLevel = 4;
rfb.background = '#0c1015';
rfb.addEventListener('connect', () => Pi.state('connected'));
rfb.addEventListener('disconnect', () => Pi.state('closed'));
rfb.addEventListener('securityfailure', () => Pi.state('closed'));

window.feed = encoded => {
    if (channel.readyState !== 1) return false;
    const data = Uint8Array.from(atob(encoded), c => c.charCodeAt(0));
    channel.onmessage({data: data.buffer});
    return true;
};
window.viewport = (zoomed, pan) => {
    rfb.scaleViewport = !zoomed;
    rfb.clipViewport = zoomed;
    rfb.dragViewport = zoomed && pan;
};
window.key = (keysym, ctrl) => {
    if (ctrl) rfb.sendKey(0xffe3, 'ControlLeft', true);
    rfb.sendKey(keysym);
    if (ctrl) rfb.sendKey(0xffe3, 'ControlLeft', false);
};
window.typeText = async text => {
    for (const ch of text) {
        const cp = ch.codePointAt(0);
        if (cp >= 32) rfb.sendKey(cp <= 255 ? cp : 0x01000000 | cp);
        // Keep bursts below the Bluetooth write queue limit.
        await new Promise(resolve => setTimeout(resolve, 18));
    }
};
Pi.state('ready');
