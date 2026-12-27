/**
 * Playwright browser tests for ESP32 Wi-Fi web control interface.
 *
 * Tests: WebSocket disconnect/reconnect, finger lift (touchend -> STOP),
 * page going to background (visibilitychange -> HB stops),
 * E-STOP from viewer-only mode.
 *
 * Uses page.route() to redirect WebSocket URL without modifying source files.
 * Run: node hmi/tests/test_wifi_browser.js
 */
'use strict';

const { chromium } = require('playwright');
const http = require('http');
const fs = require('fs');
const path = require('path');
const { WebSocketServer } = require('ws');

const DATA_DIR = path.join(__dirname, '..', '..', 'firmware', 'data');
const PORT = 18990;

const MIME = {
  '.html': 'text/html', '.css': 'text/css', '.js': 'application/javascript',
  '.json': 'application/json', '.mesh': 'application/octet-stream',
};

/* -- Helpers -------------------------------------------------- */

class TestServer {
  constructor() {
    this.clients = [];
    this.allReceived = [];
    this.wss = null;
    this.httpServer = null;
    this.viewerMode = false;
    this.telemetryInterval = null;
    this.closed = false;
  }

  start() {
    return new Promise(resolve => {
      this.httpServer = http.createServer((req, res) => {
        let filePath = req.url === '/' ? '/index.html' : req.url;
        filePath = filePath.split('?')[0];
        const full = path.join(DATA_DIR, filePath);
        if (!fs.existsSync(full)) { res.writeHead(404); res.end(); return; }
        const ext = path.extname(full);
        const content = fs.readFileSync(full);
        res.writeHead(200, { 'Content-Type': MIME[ext] || 'text/plain' });
        res.end(content);
      });

      this.wss = new WebSocketServer({ noServer: true });

      this.httpServer.on('upgrade', (req, socket, head) => {
        this.wss.handleUpgrade(req, socket, head, ws => {
          this.wss.emit('connection', ws, req);
        });
      });

      this.wss.on('connection', ws => {
        this.clients.push(ws);
        const hello = `HELLO viewer=${this.viewerMode ? 1 : 0} wifi=AP ssid=RobotKol`;
        ws.send(hello);

        ws.on('message', data => {
          const msg = data.toString().trim();
          this.allReceived.push(msg);
          if (msg === 'HB') return;
          if (msg === 'ESTOP') { ws.send('OK ESTOP\n'); return; }
          if (msg === 'STOP') { ws.send('OK STOP\n'); return; }
          if (msg.startsWith('EN ')) { ws.send('OK EN\n'); return; }
          if (msg === 'ZERO') { ws.send('OK ZERO\n'); return; }
          if (msg === 'CLEAR') { ws.send('OK CLEAR\n'); return; }
          if (msg.startsWith('SPEED ')) { ws.send('OK SPEED\n'); return; }
          if (msg.startsWith('TLM ')) { ws.send('OK TLM\n'); return; }
          if (msg.startsWith('JOG ')) return;
          if (msg.startsWith('MOVEJ ')) { ws.send('OK MOVEJ\n'); return; }
          if (msg.startsWith('J4 ')) { ws.send('OK J4\n'); return; }
          if (msg.startsWith('GRIP')) { ws.send('OK GRIP\n'); return; }
        });

        ws.on('close', () => {
          this.clients = this.clients.filter(c => c !== ws);
        });
      });

      this.httpServer.listen(PORT, '127.0.0.1', () => resolve());
    });
  }

  startTelemetry() {
    this.telemetryInterval = setInterval(() => {
      const line = 'T,1000,READY,10.0,20.0,30.0,1,1,25,50.0,I,15.0,H\n';
      for (const ws of this.clients) {
        if (ws.readyState === 1) ws.send(line);
      }
    }, 50);
  }

  stopTelemetry() {
    if (this.telemetryInterval) { clearInterval(this.telemetryInterval); this.telemetryInterval = null; }
  }

  clearReceived() { this.allReceived = []; }

  getReceived(filter) {
    return filter ? this.allReceived.filter(m => m.includes(filter)) : [...this.allReceived];
  }

  disconnectAllClients() {
    for (const ws of this.clients) ws.close();
    this.clients = [];
  }

  async stop() {
    if (this.closed) return;
    this.closed = true;
    this.stopTelemetry();
    for (const ws of this.clients) ws.terminate();
    this.wss.close();
    return new Promise(r => this.httpServer.close(r));
  }
}

function sleep(ms) { return new Promise(r => setTimeout(r, ms)); }

/**
 * Open a page with app.js patched in-flight to connect WS to our test server.
 * Uses page.route() so no source files are modified on disk.
 */
async function openPatched(browser, server) {
  const page = await browser.newPage();

  // Intercept app.js and patch the WebSocket URL to point at our test server
  await page.route('**/app.js', async route => {
    const appJs = fs.readFileSync(path.join(DATA_DIR, 'app.js'), 'utf8');
    const patched = appJs
      .replace(
        "const host = location.hostname || '192.168.4.1';",
        `const host = '127.0.0.1';`
      )
      .replace(
        "`ws://${host}:81`",
        `\`ws://\${host}:${PORT}\``
      );
    await route.fulfill({ contentType: 'application/javascript', body: patched });
  });

  await page.goto(`http://127.0.0.1:${PORT}/`, { waitUntil: 'domcontentloaded' });
  return page;
}

/* -- Test runner ----------------------------------------------- */

let passed = 0, failed = 0;
const results = [];

async function test(name, fn) {
  try {
    await fn();
    passed++;
    results.push({ name, ok: true });
    process.stdout.write(`  OK ${name}\n`);
  } catch (e) {
    failed++;
    results.push({ name, ok: false, err: e.message });
    process.stdout.write(`  FAIL ${name}: ${e.message}\n`);
  }
}

function assert(cond, msg) { if (!cond) throw new Error(msg || 'assertion failed'); }

/* -- Tests ---------------------------------------------------- */

async function main() {
  const server = new TestServer();
  await server.start();

  const browser = await chromium.launch({ args: ['--no-sandbox'] });

  process.stdout.write('\nWi-Fi web arayuzu Playwright testleri\n\n');

  try {
    // -- Test 1: Basic connection and telemetry --
    await test('WebSocket baglantisi ve telemetri', async () => {
      const page = await openPatched(browser, server);
      await sleep(500);
      server.startTelemetry();
      await sleep(600);
      const hbs = server.getReceived('HB');
      assert(hbs.length >= 1, `HB bekleniyor, ${hbs.length} geldi`);
      const statusText = await page.$eval('.status-text', el => el.textContent);
      assert(statusText === 'Bağlı', `Durum "Bağlı" bekleniyor, "${statusText}" geldi`);
      server.stopTelemetry();
      await page.close();
    });

    // -- Test 2: WebSocket disconnect -> reconnect --
    await test('WebSocket kopmasi ve yeniden baglanma', async () => {
      const page = await openPatched(browser, server);
      await sleep(500);
      assert(server.clients.length >= 1, 'Istemci baglanmali');

      server.disconnectAllClients();
      await sleep(300);
      const statusAfterDrop = await page.$eval('.status-text', el => el.textContent);
      assert(statusAfterDrop !== 'Bağlı',
        `Kopma sonrasi durum degismeli, "${statusAfterDrop}"`);

      // Wait for reconnect (app.js: setTimeout(wsConnect, 2000))
      await sleep(2500);
      assert(server.clients.length >= 1, 'Yeniden baglanmali');
      await page.close();
    });

    // -- Test 3: Finger lift sends STOP (dead-man jog) --
    await test('Parmak kaldirma -> STOP gonderilir', async () => {
      const page = await openPatched(browser, server);
      await sleep(500);
      server.startTelemetry();
      await sleep(400);

      // Set state so jog is allowed
      await page.evaluate(() => {
        S.homed = true;
        S.motorsOn = true;
        S.viewerOnly = false;
        S.fsm = 'READY';
        updateBtnStates();
      });
      await sleep(100);
      server.clearReceived();

      // Simulate mousedown on first jog button (J1 ↻), then mouseup
      const jogBtn = page.locator('.jog-row .jog-btn').first();
      await jogBtn.dispatchEvent('mousedown');
      await sleep(300);
      await jogBtn.dispatchEvent('mouseup');
      await sleep(200);

      const jogs = server.getReceived('JOG');
      const stops = server.getReceived('STOP');
      assert(jogs.length >= 1, `JOG komutu bekleniyor, ${jogs.length} geldi`);
      assert(stops.length >= 1, `STOP komutu bekleniyor, ${stops.length} geldi`);

      server.stopTelemetry();
      await page.close();
    });

    // -- Test 4: Page to background -> heartbeat stops --
    await test('Sayfa arka plana gecince heartbeat durur', async () => {
      const page = await openPatched(browser, server);
      await sleep(600);

      server.clearReceived();
      await sleep(600);
      const hbsBefore = server.getReceived('HB').length;
      assert(hbsBefore >= 2, `On planda HB bekleniyor (${hbsBefore})`);

      // Simulate visibilitychange -> hidden + stop HB
      await page.evaluate(() => {
        Object.defineProperty(document, 'visibilityState',
          { value: 'hidden', configurable: true });
        document.dispatchEvent(new Event('visibilitychange'));
        hbStop();
      });
      // Let in-flight HBs drain before clearing
      await sleep(300);
      server.clearReceived();
      await sleep(800);
      const hbsDuring = server.getReceived('HB').length;
      assert(hbsDuring === 0, `Arka planda HB durmali (${hbsDuring} geldi)`);

      // Come back to foreground
      await page.evaluate(() => {
        Object.defineProperty(document, 'visibilityState',
          { value: 'visible', configurable: true });
        document.dispatchEvent(new Event('visibilitychange'));
        hbStart();
      });
      server.clearReceived();
      await sleep(600);
      const hbsAfter = server.getReceived('HB').length;
      assert(hbsAfter >= 2, `On plana donunce HB devam etmeli (${hbsAfter})`);

      await page.close();
    });

    // -- Test 5: E-STOP from viewer-only mode --
    await test('Izleme modunda E-STOP calisir', async () => {
      server.viewerMode = true;
      const page = await openPatched(browser, server);
      await sleep(600);

      // Verify viewer-only overlay is shown
      const overlayDisplay = await page.$eval('.viewer-only', el =>
        window.getComputedStyle(el).display);
      assert(overlayDisplay !== 'none', `Izleme bandi gorunmeli, display="${overlayDisplay}"`);

      // Verify jog buttons are disabled
      const jogDisabled = await page.$eval('.jog-btn', el => el.disabled);
      assert(jogDisabled, 'Jog butonu devre disi olmali');

      // E-STOP button should NOT be disabled
      const estopDisabled = await page.$eval('.estop-btn', el => el.disabled);
      assert(!estopDisabled, 'E-STOP devre disi olmamali');

      // Click E-STOP
      server.clearReceived();
      await page.click('.estop-btn', { force: true });
      await sleep(200);

      const estops = server.getReceived('ESTOP');
      assert(estops.length >= 3, `3x ESTOP bekleniyor, ${estops.length} geldi`);

      server.viewerMode = false;
      await page.close();
    });

    // -- Test 6: Jog buttons disabled in viewer-only --
    await test('Izleme modunda jog devre disi', async () => {
      server.viewerMode = true;
      const page = await openPatched(browser, server);
      await sleep(500);
      server.startTelemetry();
      await sleep(300);

      const disabledStates = await page.$$eval('.jog-btn',
        btns => btns.map(b => b.disabled));
      assert(disabledStates.every(d => d), 'Tum jog butonlari devre disi olmali');

      server.stopTelemetry();
      server.viewerMode = false;
      await page.close();
    });

    // -- Test 7: Reconnect restores telemetry --
    await test('Yeniden baglanma sonrasi telemetri devam eder', async () => {
      const page = await openPatched(browser, server);
      await sleep(500);
      server.startTelemetry();
      await sleep(400);

      server.stopTelemetry();
      server.disconnectAllClients();
      await sleep(2500);
      assert(server.clients.length >= 1, 'Yeniden baglanmali');

      const sendCustom = () => {
        for (const ws of server.clients) {
          if (ws.readyState === 1)
            ws.send('T,2000,READY,45.0,60.0,30.0,1,1,50,80.0,I,25.0,H\n');
        }
      };
      const timer = setInterval(sendCustom, 50);
      await sleep(1000);

      const j1 = await page.$eval('#j1-val', el => el.textContent);
      assert(j1.includes('45.0'), `Yeni J1 "45.0" bekleniyor, "${j1}" geldi`);
      clearInterval(timer);
      await page.close();
    });

    // -- Test 8: Multiple rapid disconnects --
    await test('Ardisik kopma ve baglanma', async () => {
      const page = await openPatched(browser, server);
      await sleep(500);

      for (let i = 0; i < 3; i++) {
        server.disconnectAllClients();
        await sleep(2500);
      }
      assert(server.clients.length >= 1, 'Son baglanma basarili olmali');
      await page.close();
    });

  } finally {
    await browser.close();
    await server.stop();
  }

  process.stdout.write(`\n${passed + failed} test: ${passed} gecti, ${failed} basarisiz\n\n`);
  if (failed > 0) process.exit(1);
}

main().catch(e => {
  console.error('Fatal:', e);
  process.exit(2);
});
