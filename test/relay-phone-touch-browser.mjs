// Actual live-page true-touch QA for QFN158. Read-only: no sends, no writes,
// no screenshots, no response bodies, no chat titles/sessionIDs/cookies logged.
// Headless keyboard.type typing is NOT proof of a phone on-screen keyboard.
import assert from 'node:assert/strict';
import {mkdir,writeFile} from 'node:fs/promises';
import {pathToFileURL} from 'node:url';

const ALLOWED_ORIGIN = 'https://emitchell.tail8c4a75.ts.net:8453';

const rawOrigin = process.env.MESH_TOUCH_ORIGIN;
assert(typeof rawOrigin === 'string' && rawOrigin.length > 0, 'MESH_TOUCH_ORIGIN is required');
assert(/^https:\/\/emitchell\.tail8c4a75\.ts\.net:8453$/.test(rawOrigin), 'MESH_TOUCH_ORIGIN must be exactly the permitted private app origin');
let parsedOrigin;
try { parsedOrigin = new URL(rawOrigin); } catch { parsedOrigin = null; }
assert(parsedOrigin && parsedOrigin.origin === rawOrigin, 'MESH_TOUCH_ORIGIN must be an exact URL origin (no path/query/hash/credentials)');
const origin = parsedOrigin.origin;

const proofDir = process.env.MESH_TOUCH_PROOF_DIR;
assert(typeof proofDir === 'string' && proofDir.length > 0, 'MESH_TOUCH_PROOF_DIR is required');
assert(proofDir.startsWith('/') || /^[A-Za-z]:[\\/]/.test(proofDir), 'MESH_TOUCH_PROOF_DIR must be an absolute path');

// Explicit M5_NODES_PLAYWRIGHT is honored as-is (invalid value must fail, never
// be silently replaced); otherwise use the existing cached module. No downloads.
const playwrightHref = process.env.M5_NODES_PLAYWRIGHT
  ? pathToFileURL(process.env.M5_NODES_PLAYWRIGHT).href
  : 'file:///C:/Users/eMitchell109/.cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules/playwright/index.mjs';
const {chromium} = await import(playwrightHref);

const READ_METHODS = ['GET', 'HEAD', 'OPTIONS'];
const READ_POST_ROUTES = [
  '/api/relay/codex/catalog',
  '/api/relay/codex/history',
  '/api/trial-session/bootstrap',
  '/api/trial-session/recovery-challenge',
  '/api/trial-session/recovery-complete',
  '/api/trial-session/logout',
];

const NAV_TIMEOUT = 25000;
const WAIT_TIMEOUT = 15000;

const ECHO_MARKER = 'Unsent touch focus probe';
const ECHO_SUFFIX = ' touch suffix';
const NIMS_MARKER = 'Unsent nims touch probe';
const NIMS_SUFFIX = ' nims suffix';

// Exclusive mkdir: fails if proofDir already exists; never overwrite, never recursive.
await mkdir(proofDir, {recursive: false});

const blocked = [];
const routeCounts = new Map();
const pageErrors = [];
const safePath = url => new URL(url).pathname.replace(/\/sessions\/[^/]+/g, '/sessions/:session');

let browser = null;
let result;
const meta = {
  origin,
  viewports: [],
  touchActions: 0,
  realPointerTypes: {},
  dialogsClosed: 0,
  onScreenKeyboardVerified: false,
  noModelMessages: true,
  privateBodiesStored: false,
  screenshotsTaken: 0,
  limitations: [
    'headless keyboard.type is not proof of a physical phone on-screen keyboard',
    'selectOption emulates the native conversation-popup selection; it is not a real finger pick in the OS popup',
  ],
};

try {
  browser = await chromium.launch({headless: true});
  for (const viewport of [{width: 390, height: 844}, {width: 844, height: 390}]) {
    const context = await browser.newContext({viewport, isMobile: true, hasTouch: true});
    const page = await context.newPage();
    page.setDefaultTimeout(WAIT_TIMEOUT);
    const vmeta = {viewport: `${viewport.width}x${viewport.height}`, checks: {}};
    try {
      // Guard must be installed before goto. Captures pointerType names/count only.
      await page.addInitScript(() => {
        window.__touchProbe = {counts: {}};
        document.addEventListener('pointerdown', e => {
          const t = String(e.pointerType || 'unknown');
          window.__touchProbe.counts[t] = (window.__touchProbe.counts[t] || 0) + 1;
        }, {capture: true});
      });

      // Route guard: same-origin only; only read methods plus exact read POST routes.
      await page.route('**/*', async route => {
        const req = route.request();
        const url = new URL(req.url());
        const path = url.pathname;
        const method = req.method();
        if (url.origin !== origin) {
          blocked.push({reason: 'external-origin', method});
          return route.abort();
        }
        const allowed = READ_METHODS.includes(method) || (method === 'POST' && READ_POST_ROUTES.includes(path));
        if (!allowed) {
          blocked.push({reason:'non-read-request',path:safePath(url),method});
          return route.fulfill({status:503,contentType:'application/json',body:'{"error":"QA blocks non-read requests"}'});
        }
        const key = `${method} ${safePath(url)}`;
        routeCounts.set(key, (routeCounts.get(key) || 0) + 1);
        return route.continue().catch(() => {});
      });

      page.on('pageerror', e => pageErrors.push(String(e.message).slice(0, 160)));

      await page.goto(origin + '/#relay', {waitUntil: 'domcontentloaded', timeout: NAV_TIMEOUT});

      // Wait for the real agent badge to be enabled.
      await page.waitForFunction(() => {
        const b = document.getElementById('relay-agent-toggle');
        return !!b && !b.disabled;
      }, null, {timeout: WAIT_TIMEOUT});
      vmeta.checks.badgeEnabled = true;

      const tap = async locator => {await locator.tap(); meta.touchActions++;};
      const chooseAgent = async id => {
        await tap(page.locator('#relay-agent-toggle'));
        await page.waitForFunction(agentId => {
          const d = document.getElementById('relay-agent-drawer');
          const b = d && d.querySelector(`button[data-agent-id="${agentId}"]`);
          return !!b && !b.disabled;
        }, id, {timeout: WAIT_TIMEOUT});
        await tap(page.locator(`#relay-agent-drawer button[data-agent-id="${id}"]`));
      };
      const focusCheck = () => page.evaluate(() => {
        const a = document.activeElement;
        return !!a && (a.id === 'relay-text' || a.matches('[data-nims-text]'));
      });

      // Echo: tap-select agent, tap textarea, keyboard.type an unsent marker.
      await chooseAgent('echo');
      await page.waitForFunction(() => {
        const t = document.getElementById('relay-text');
        return !!t && !t.disabled && t.offsetParent !== null;
      }, null, {timeout: WAIT_TIMEOUT});
      await tap(page.locator('#relay-text'));
      await page.keyboard.type(ECHO_MARKER);
      assert.equal(await page.locator('#relay-text').inputValue(), ECHO_MARKER, 'echo typed marker must land in the textarea value');
      assert.equal(await page.evaluate(() => document.activeElement === document.getElementById('relay-text')), true, 'echo textarea must hold real keyboard focus after tap');
      vmeta.checks.echoTypedFocused = true;

      // Nims: tap badge, open Chats dialog via tap, pick an EXISTING conversation.
      await chooseAgent('nims');
      await tap(page.locator('#relay-history-toggle'));
      await page.waitForFunction(() => {
        const d = document.getElementById('relay-history-drawer');
        const s = d && (d.querySelector('#nims-native-conversation') || d.querySelector('[data-nims-conversation]'));
        if (!s || s.disabled) return false;
        return Array.from(s.options).some(o => (o.value || '').trim() !== '' && !o.disabled);
      }, null, {timeout: WAIT_TIMEOUT});
      const select = page.locator('#relay-history-drawer #nims-native-conversation').first()
        .or(page.locator('#relay-history-drawer [data-nims-conversation]').first());
      const firstValue = await page.evaluate(() => {
        const d = document.getElementById('relay-history-drawer');
        const s = d.querySelector('#nims-native-conversation') || d.querySelector('[data-nims-conversation]');
        const opt = Array.from(s.options).find(o => (o.value || '').trim() !== '' && !o.disabled);
        return opt ? opt.value : null;
      });
      assert(firstValue, 'an existing nims conversation option must exist (value read only, never reported)');
      await select.selectOption(firstValue);
      // The real change listener should close the chats drawer.
      await page.waitForFunction(() => {
        const d = document.getElementById('relay-history-drawer');
        return !d || !d.open;
      }, null, {timeout: WAIT_TIMEOUT});
      meta.dialogsClosed++;

      // Native composer must become visible for the selected writable conversation.
      await page.waitForFunction(() => {
        const f = document.querySelector('[data-nims-compose]');
        const t = document.querySelector('[data-nims-text]');
        return !!f && f.offsetParent !== null && !!t && t.offsetParent !== null && !t.disabled;
      }, null, {timeout: WAIT_TIMEOUT});
      vmeta.checks.nimsComposerVisible = true;
      await tap(page.locator('[data-nims-text]'));
      await page.keyboard.type(NIMS_MARKER);
      assert.equal(await page.locator('[data-nims-text]').inputValue(), NIMS_MARKER, 'nims typed marker must land in the native textarea value');
      assert.equal(await page.evaluate(() => {
        const t = document.querySelector('[data-nims-text]');
        return document.activeElement === t;
      }), true, 'nims textarea must hold real keyboard focus after tap');
      vmeta.checks.nimsTypedFocused = true;

      // Draft isolation: switch back to Echo via real taps; echo draft must be untouched.
      await chooseAgent('echo');
      await page.waitForFunction(() => {
        const t = document.getElementById('relay-text');
        return !!t && !t.disabled && t.offsetParent !== null;
      }, null, {timeout: WAIT_TIMEOUT});
      assert.equal(await page.locator('#relay-text').inputValue(), ECHO_MARKER, 'echo draft must survive agent switch');
      await tap(page.locator('#relay-text'));
      const echoExpectedCaret=await page.locator('#relay-text').evaluate(el=>({start:el.selectionStart,end:el.selectionEnd}));
      const echoExpected=ECHO_MARKER.slice(0,echoExpectedCaret.start)+ECHO_SUFFIX+ECHO_MARKER.slice(echoExpectedCaret.end);
      await page.keyboard.type(ECHO_SUFFIX);
      assert.equal(await page.locator('#relay-text').inputValue(), echoExpected, 'echo suffix must type into the focused textarea');
      assert.equal(await page.evaluate(() => document.activeElement === document.getElementById('relay-text')), true, 'echo focus after suffix typing');

      // Switch back to Nims; nims draft must be untouched.
      await chooseAgent('nims');
      await page.waitForFunction(() => {
        const t = document.querySelector('[data-nims-text]');
        return !!t && !t.disabled && t.offsetParent !== null;
      }, null, {timeout: WAIT_TIMEOUT});
      assert.equal(await page.locator('[data-nims-text]').inputValue(), NIMS_MARKER, 'nims draft must survive agent switch');
      await tap(page.locator('[data-nims-text]'));
      const nimsExpectedCaret=await page.locator('[data-nims-text]').evaluate(el=>({start:el.selectionStart,end:el.selectionEnd}));
      const nimsExpected=NIMS_MARKER.slice(0,nimsExpectedCaret.start)+NIMS_SUFFIX+NIMS_MARKER.slice(nimsExpectedCaret.end);
      await page.keyboard.type(NIMS_SUFFIX);
      assert.equal(await page.locator('[data-nims-text]').inputValue(), nimsExpected, 'nims suffix must type into the focused textarea');

      // Repeat Echo/Nims switches twice more with actual taps; no history body assertions.
      for (let round = 0; round < 2; round++) {
        await chooseAgent('echo');
        await page.waitForFunction(() => {
          const t = document.getElementById('relay-text');
          return !!t && !t.disabled && t.offsetParent !== null;
        }, null, {timeout: WAIT_TIMEOUT});
        assert.equal(await page.locator('#relay-text').inputValue(), echoExpected, 'echo draft stable across repeated switches');
        await chooseAgent('nims');
        await page.waitForFunction(() => {
          const t = document.querySelector('[data-nims-text]');
          return !!t && !t.disabled && t.offsetParent !== null;
        }, null, {timeout: WAIT_TIMEOUT});
        assert.equal(await page.locator('[data-nims-text]').inputValue(), nimsExpected, 'nims draft stable across repeated switches');
      }

      // Tap immediately after selection closes the drawer, then allow the
      // queued close event to run. It must not steal the textarea's focus.
      assert.equal(await page.evaluate(() => ['relay-agent-drawer','relay-history-drawer'].every(id=>!document.getElementById(id).open)),true,'drawers actually closed');
      await tap(page.locator('[data-nims-text]'));
      await page.waitForTimeout(200);
      assert.equal(await page.evaluate(() => document.activeElement===document.querySelector('[data-nims-text]')),true,'queued close must not steal touch focus');
      vmeta.checks.focusAfterDialogClose = true;

      // Cleanup only: clear both synthetic drafts, end on Echo.
      await page.locator('[data-nims-text]').fill('');
      await chooseAgent('echo');
      await page.waitForFunction(() => {
        const t = document.getElementById('relay-text');
        return !!t && !t.disabled;
      }, null, {timeout: WAIT_TIMEOUT});
      await page.locator('#relay-text').fill('');

      const probe = await page.evaluate(() => window.__touchProbe ? window.__touchProbe.counts : {});
      const touchCount = (probe.touch || 0);
      assert(touchCount > 0, 'real touch pointerdown events must be observed in-page');
      for (const [type, count] of Object.entries(probe)) {
        meta.realPointerTypes[type] = (meta.realPointerTypes[type] || 0) + count;
      }
      vmeta.checks.touchPointerObserved = touchCount;
      vmeta.checks.passed = true;
    } finally {
      meta.viewports.push(vmeta);
      await context.close();
    }
  }

  assert.equal(pageErrors.length, 0, 'no page errors expected');
  assert.equal(blocked.length, 0, 'no blocked/non-read requests expected');

  const routes = {};
  for (const [key, count] of routeCounts) routes[key] = count;
  result = {
    status: 'PASS',
    touchActions: meta.touchActions,
    realPointerTypes: meta.realPointerTypes,
    dialogsClosed: meta.dialogsClosed,
    onScreenKeyboardVerified: false,
    noModelMessages: true,
    privateBodiesStored: false,
    screenshotsTaken: 0,
    pageErrors: 0,
    routes,
    viewports: meta.viewports,
    limitations: meta.limitations,
  };
} catch (error) {
  result = {
    status: 'FAIL',
    error: String(error && error.message ? error.message : error),
    touchActions: meta.touchActions,
    realPointerTypes: meta.realPointerTypes,
    dialogsClosed: meta.dialogsClosed,
    onScreenKeyboardVerified: false,
    noModelMessages: true,
    privateBodiesStored: false,
    screenshotsTaken: 0,
    pageErrors: pageErrors.length,
    blocked: blocked.slice(0, 20),
    viewports: meta.viewports,
    limitations: meta.limitations,
  };
  throw error;
} finally {
  if (browser) await browser.close();
  await writeFile(proofDir + '/RESULT.json', JSON.stringify(result, null, 2));
}
