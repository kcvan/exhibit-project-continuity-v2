#!/usr/bin/env node
/**
 * Court Suite 2 — Live Headless Chromium C17 ProjectionStandingCourt, Static CSP/GPDS Court,
 * WCAG Contrast Audit & 2-Tab Zero-Bleed Pull-Only SSE Verification.
 *
 * Also captures visual proof PNGs of the Morning-After Viewer:
 *  - captures/01_morning_after_wick_dark.png
 *  - captures/02_morning_after_wick_linen_tab_b.png
 *  - captures/03_pocket_successor_proof_drawer.png
 */

import assert from 'node:assert/strict';
import { mkdir, mkdtemp, readFile, rm, writeFile } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import path from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';
import { spawn } from 'node:child_process';
import net from 'node:net';

const root = path.dirname(path.dirname(fileURLToPath(import.meta.url)));
const playwrightSpec = process.env.PLAYWRIGHT_MODULE || 'playwright';
const { chromium } = await import(playwrightSpec);
const executablePath = process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE || undefined;

const falsifierPath = path.join(root, '..', 'gp8th-flow-board-zlayer', 'kit_bundle', 'falsifier_contract.mjs');
const { auditContrastInPage } = await import(pathToFileURL(falsifierPath).href);

const capturesDir = path.join(root, 'captures');
await mkdir(capturesDir, { recursive: true });

// Optional pre-generated receiver/suite paths from verify.sh (avoids regenerating twice)
const preReceiverRoot = process.env.CONTINUITY_RECEIVER_ROOT || '';
const preSuiteReceipt = process.env.CONTINUITY_SUITE_RECEIPT || '';
const browserResultOut = process.env.CONTINUITY_BROWSER_RESULT_OUT || '';

function ok(msg) {
  console.log(`PASS ${msg}`);
}

// 1. Static GPDS & strict-CSP check on web/index.html, web/style.css, web/app.js
{
  const html = await readFile(path.join(root, 'web/index.html'), 'utf8');
  assert.equal((html.match(/aria-live=/g) || []).length, 1, 'web/index.html must contain exact 1 aria-live');
  assert.equal((html.match(/role="(?:status|alert)"/g) || []).length, 1, 'web/index.html must contain exact 1 status/alert role');
  assert.equal(/\bstyle\s*=/.test(html), false, 'web/index.html: inline style disallowed');
  assert.equal(/<script(?![^>]*\bsrc=)[^>]*>/i.test(html), false, 'web/index.html: inline script disallowed');

  const css = (await readFile(path.join(root, 'web/style.css'), 'utf8')).replace(/\/\*[\s\S]*?\*\//g, '');
  assert.equal(/#[0-9a-fA-F]{3,8}\b/.test(css), false, 'web/style.css: raw hex color disallowed');
  assert.equal(/\b(?:rgba?|hsla?)\s*\(/i.test(css), false, 'web/style.css: rgb/hsl color disallowed');
  assert.equal(/\bopacity\s*:/i.test(css), false, 'web/style.css: opacity disallowed');
  assert.equal(/--posture-/.test(css), false, 'web/style.css: chrome must not spend --posture-*');
  assert.equal(/\blinear-gradient\s*\(/i.test(css), false, 'web/style.css: linear-gradient disallowed');

  const appJs = (await readFile(path.join(root, 'web/app.js'), 'utf8')).replace(/\/\/[^\n]*/g, '');
  assert.equal(/\b(?:innerHTML|outerHTML|insertAdjacentHTML|document\.write)\b/.test(appJs), false, 'web/app.js: unsafe HTML sink');
  assert.equal(/\beval\s*\(|\bnew\s+Function\b/.test(appJs), false, 'web/app.js: eval disallowed');
  assert.equal(/\.style\.|setAttribute\s*\(\s*['"]style['"]/.test(appJs), false, 'web/app.js: inline style mutation disallowed');
  assert.equal(/FBKit\.announce\s*\(/.test(appJs), false, 'web/app.js: must not call FBKit.announce()');
}
ok('1. Static GPDS token, strict-CSP, and single live-region laws passed on web/{index.html,style.css,app.js}');

const socket = net.createServer();
await new Promise((resolve) => socket.listen(0, '127.0.0.1', resolve));
const port = socket.address().port;
await new Promise((resolve) => socket.close(resolve));
const baseUrl = `http://127.0.0.1:${port}`;

let proc;
let browser;

async function startServer() {
  const args = ['-B', '-m', 'continuity.viewer_server', '--port', String(port)];
  if (preReceiverRoot && preSuiteReceipt) {
    args.push('--receiver-root', preReceiverRoot, '--suite-receipt', preSuiteReceipt);
  }
  proc = spawn('python3', args, {
    cwd: root,
    stdio: 'ignore',
    env: { ...process.env, PYTHONDONTWRITEBYTECODE: '1' },
  });
  for (let i = 0; i < 300; i += 1) {
    try {
      const r = await fetch(`${baseUrl}/health`);
      if (r.ok) return;
    } catch {}
    if (proc.exitCode !== null) throw new Error('viewer_server exited prematurely');
    await new Promise((r) => setTimeout(r, 100));
  }
  throw new Error('viewer_server health timeout');
}

async function stopServer() {
  if (proc && proc.exitCode === null) {
    proc.kill('SIGTERM');
    await new Promise((resolve) => proc.once('exit', resolve));
  }
}

async function countAxLiveRegions(cdp) {
  const { nodes } = await cdp.send('Accessibility.getFullAXTree');
  return nodes.filter((n) => {
    if (n.ignored) return false;
    const roleVal = n.role?.value || '';
    const liveProp = (n.properties || []).find((p) => p.name === 'live')?.value?.value;
    return Boolean((liveProp && liveProp !== 'off') || roleVal === 'status' || roleVal === 'alert' || roleVal === 'log');
  });
}

async function assertCleanRuntime(page, monitor, label) {
  const csp = await page.evaluate(() => window.__cspViolations || []);
  const inlineStyles = await page.evaluate(() =>
    [...document.querySelectorAll('[style]')].filter((el) => (el.getAttribute('style') || '').trim() !== '').length
  );
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
  assert.deepEqual(csp, [], `${label}: CSP violations ${JSON.stringify(csp)}`);
  assert.deepEqual(monitor.pageErrors, [], `${label}: page errors ${JSON.stringify(monitor.pageErrors)}`);
  assert.deepEqual(monitor.consoleErrors, [], `${label}: console errors ${JSON.stringify(monitor.consoleErrors)}`);
  assert.equal(inlineStyles, 0, `${label}: inline styles found (${inlineStyles})`);
  assert.ok(overflow <= 0, `${label}: horizontal overflow ${overflow}px`);
}

try {
  await startServer();
  browser = await chromium.launch({ headless: true, ...(executablePath ? { executablePath } : {}) });
  const context = await browser.newContext({ viewport: { width: 1440, height: 960 } });
  const pageA = await context.newPage();
  const cdpA = await context.newCDPSession(pageA);
  const monA = { pageErrors: [], consoleErrors: [] };
  pageA.on('pageerror', (e) => monA.pageErrors.push(e.message));
  pageA.on('console', (m) => { if (m.type() === 'error') monA.consoleErrors.push(m.text()); });
  await pageA.addInitScript(() => {
    window.__cspViolations = [];
    document.addEventListener('securitypolicyviolation', (e) => window.__cspViolations.push(e.violatedDirective));
  });

  await pageA.goto(baseUrl);
  await pageA.waitForSelector('body[data-ready="true"]');

  // 2. C17 Morning-After Ending Card verification on Wick's alternative
  const wickCard = await pageA.evaluate(() => ({
    title: document.getElementById('hero-title')?.textContent || '',
    basis: document.getElementById('hero-assessment-basis')?.textContent || '',
    publishDisabled: document.getElementById('btn-publish-unchanged')?.disabled,
    retention: document.getElementById('dim-retention-text')?.textContent || '',
    historical: document.getElementById('dim-historical-text')?.textContent || '',
    replay: document.getElementById('dim-replay-text')?.textContent || '',
    publication: document.getElementById('dim-publication-text')?.textContent || '',
    lineage: document.getElementById('dim-lineage-text')?.textContent || '',
    diffText: document.getElementById('q2-diff')?.textContent || '',
    openQuestion: document.getElementById('q5-open-question')?.textContent || '',
    joinText: document.getElementById('q4-join')?.textContent || '',
    residentH: document.getElementById('host-resident-slot')?.getBoundingClientRect().height || 0,
  }));

  assert.equal(wickCard.title, "Wick's alternative — retained");
  assert.ok(wickCard.basis.toLowerCase().includes('imported'), `Missing imported assessment basis: ${wickCard.basis}`);
  assert.equal(wickCard.publishDisabled, true, 'C17 failed: stale historical PASS MUST NOT enable Publish Unchanged');
  assert.ok(wickCard.retention.includes('Verified'), `Retention state missing: ${wickCard.retention}`);
  assert.ok(wickCard.historical.includes('ADMIT'), `Historical state missing: ${wickCard.historical}`);
  assert.ok(wickCard.replay.includes('Reproduced'), `Replay state missing: ${wickCard.replay}`);
  assert.ok(wickCard.publication.toLowerCase().includes('refused'), `Publication refusal missing: ${wickCard.publication}`);
  assert.ok(wickCard.lineage.includes('successor'), `Lineage missing successor: ${wickCard.lineage}`);
  assert.ok(wickCard.diffText.includes('CodecError'), 'Exact unified diff from bare Git must contain CodecError');
  assert.ok(wickCard.joinText.includes('1000') && wickCard.joinText.includes('255'), `Missing range refusal detail: ${wickCard.joinText}`);
  assert.ok(wickCard.openQuestion.includes('0-1000'), `Missing open question: ${wickCard.openQuestion}`);
  assert.equal((await countAxLiveRegions(cdpA)).length, 1, 'CDP AXTree liveRegionCount must be exact 1');

  await pageA.evaluate(() => window.scrollTo(0, 0));
  await pageA.waitForTimeout(240);
  await pageA.screenshot({ path: path.join(capturesDir, '01_morning_after_wick_dark.png'), fullPage: false });
  ok('2. C17 Morning-After Ending Card verified: 5 separate standing dimensions, 5 questions, disabled stale publish, liveRegionCount=1');

  // 3. Test Stale Publish Refusal button -> 0.00px resident height shift + REFUSE_STALE_CONTROL_CUT in monitor
  await pageA.locator('#btn-test-stale-refusal').click();
  await pageA.waitForFunction(() =>
    (document.getElementById('res-action-carrier')?.textContent || '').includes('REFUSE_STALE_CONTROL_CUT')
  );
  const afterStaleH = await pageA.evaluate(() => document.getElementById('host-resident-slot')?.getBoundingClientRect().height || 0);
  assert.ok(Math.abs(afterStaleH - wickCard.residentH) <= 0.01, `Resident monitor shifted height: ${afterStaleH - wickCard.residentH}px`);
  ok('3. Live stale-publication refusal receipt verified with 0.00px resident monitor shift');

  // 4. 2-Tab Zero-Bleed Pull-Only SSE + Real rustc Replay in Tab A -> Tab B pulls & SHA-verifies with ZERO bleed!
  const pageB = await context.newPage();
  const cdpB = await context.newCDPSession(pageB);
  const monB = { pageErrors: [], consoleErrors: [] };
  pageB.on('pageerror', (e) => monB.pageErrors.push(e.message));
  pageB.on('console', (m) => { if (m.type() === 'error') monB.consoleErrors.push(m.text()); });
  await pageB.addInitScript(() => {
    window.__cspViolations = [];
    document.addEventListener('securitypolicyviolation', (e) => window.__cspViolations.push(e.violatedDirective));
  });
  await pageB.goto(baseUrl);
  await pageB.waitForSelector('body[data-ready="true"]');

  // Configure Tab B with Linen Light + Ink-Only ON + selected attempt = Pocket's successor (completely independent of Tab A!)
  await pageB.locator('#btn-local-theme').click();
  await pageB.locator('#toggle-ink-only').click();
  await pageB.waitForFunction(() => document.documentElement.dataset.theme === 'linen' && document.documentElement.dataset.inkOnly === 'true');
  await pageB.evaluate(() => window.scrollTo(0, 0));
  await pageB.waitForTimeout(240);
  await pageB.screenshot({ path: path.join(capturesDir, '02_morning_after_wick_linen_tab_b.png'), fullPage: false });

  // Switch Tab B to Pocket's successor & open proof drawer for capture 03
  await pageB.locator('#select-attempt-pocket-successor').click();
  await pageB.locator('#proof-drawer summary').click();
  await pageB.waitForTimeout(220);
  await pageB.screenshot({ path: path.join(capturesDir, '03_pocket_successor_proof_drawer.png'), fullPage: false });

  // Trigger LIVE rustc replay of Wick's alternative from Tab A -> Tab B pulls new verified snapshot with ZERO bleed!
  const seqBefore = await pageA.evaluate(() => window.__continuityViewer.getState().appliedStateSeq);
  await pageA.locator('#btn-replay-attempt').click();
  await pageA.waitForFunction((s) => window.__continuityViewer.getState().appliedStateSeq > s, seqBefore);
  const afterA = await pageA.evaluate(() => window.__continuityViewer.getState());

  await pageB.waitForFunction((sha) => window.__continuityViewer.getState().snapshotSha256 === sha, afterA.snapshotSha256);
  const afterB = await pageB.evaluate(() => window.__continuityViewer.getState());
  assert.equal(afterB.appliedStateSeq, afterA.appliedStateSeq, 'Tab B must sync state_seq via pull-only SSE');
  assert.ok(afterB.ssePullsCompleted >= 1, 'Tab B must perform pull-only state fetch');
  assert.equal(afterB.effectiveTheme, 'linen', 'BLEED: Tab B lost Linen Light theme');
  assert.equal(afterB.inkOnly, true, 'BLEED: Tab B lost Ink-Only mode');
  assert.equal(afterB.selectedAttemptId, 'attempt-pocket-successor', 'BLEED: Tab B lost local attempt selection');
  assert.equal(afterA.selectedAttemptId, 'attempt-wick-b', 'Tab A stays on Wick alternative');
  assert.equal((await countAxLiveRegions(cdpB)).length, 1, 'Tab B AXTree liveRegionCount must stay 1');

  // Verify Web Crypto tamper rejection (REFUSE_PULLED_DIGEST_MISMATCH)
  const tamperOk = await pageB.evaluate(async () => {
    const res = await fetch('/api', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ action: 'state.get', payload: {} }),
    }).then((r) => r.json());
    const bad = structuredClone(res.state);
    bad.snapshot.achieved_cold_grade = 'C3_FORGED';
    const check = await window.__continuityViewer.verifyPulledState(bad, res.state.snapshot_sha256);
    return check.code;
  });
  assert.equal(tamperOk, 'REFUSE_PULLED_DIGEST_MISMATCH');
  ok('4. 2-Tab Zero-Bleed Pull-Only SSE + live rustc replay + Web Crypto tamper refusal verified');

  // 5. WCAG AA Contrast audit in Dark Slate (Tab A, drawer collapsed) and Linen Light (Tab B, drawer expanded)
  // Report exact additive counts: passed + failed + not_applicable === total_non_empty_text_nodes (Plumb-Bob Knife #1)
  async function countNonApplicableBreakdown(pg) {
    return pg.evaluate(() => {
      const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
      let total = 0;
      let visible = 0;
      let collapsedDetails = 0;
      let srOnlyLiveRegion = 0;
      let otherHidden = 0;
      let n;
      while ((n = walker.nextNode())) {
        if (!n.textContent || !n.textContent.trim()) continue;
        total += 1;
        const el = n.parentElement;
        if (el && el.closest('#host-live-region, .fb-sr-only')) {
          srOnlyLiveRegion += 1;
          continue;
        }
        const r = el ? el.getBoundingClientRect() : { width: 0, height: 0 };
        const cs = el ? getComputedStyle(el) : null;
        const vis = Boolean(
          el &&
          !el.closest('[hidden], .fb-select-menu:not(.is-open), .fb-popover-card:not(.is-open)') &&
          (typeof el.checkVisibility !== 'function' || el.checkVisibility({ checkOpacity: true, checkVisibilityCSS: true })) &&
          r.width > 0 && r.height > 0 &&
          cs && cs.visibility !== 'hidden' && cs.display !== 'none'
        );
        if (vis) {
          visible += 1;
        } else if (el && el.closest('details:not([open])')) {
          collapsedDetails += 1;
        } else {
          otherHidden += 1;
        }
      }
      return { total, visible, notApplicable: collapsedDetails + srOnlyLiveRegion + otherHidden, collapsedDetails, srOnlyLiveRegion, otherHidden };
    });
  }

  const darkContrast = await auditContrastInPage(pageA, { label: 'Dark Slate', minTextRatio: 4.5, minUiRatio: 3.0 });
  const darkNodes = await countNonApplicableBreakdown(pageA);
  assert.equal(darkContrast.violations.length, 0, `Dark Slate contrast violations: ${JSON.stringify(darkContrast.violations.slice(0, 5))}`);
  assert.equal(darkContrast.textChecked + darkNodes.notApplicable, darkNodes.total, 'Dark Slate additive text count mismatch');

  await pageB.locator('#toggle-ink-only').click();
  await pageB.waitForTimeout(220);
  const linenContrast = await auditContrastInPage(pageB, { label: 'Linen Light', minTextRatio: 4.5, minUiRatio: 3.0 });
  const linenNodes = await countNonApplicableBreakdown(pageB);
  assert.equal(linenContrast.violations.length, 0, `Linen Light contrast violations: ${JSON.stringify(linenContrast.violations.slice(0, 5))}`);
  assert.equal(linenContrast.textChecked + linenNodes.notApplicable, linenNodes.total, 'Linen Light additive text count mismatch');

  await assertCleanRuntime(pageA, monA, 'Viewer Tab A');
  await assertCleanRuntime(pageB, monB, 'Viewer Tab B');
  await pageB.close();
  ok(
    `5. WCAG AA Contrast verified — Dark Slate: ${darkContrast.textChecked} passed, 0 failed, ${darkNodes.notApplicable} not-applicable (total ${darkNodes.total}, min ${darkContrast.minTextSeen.toFixed(2)}:1); ` +
    `Linen Light: ${linenContrast.textChecked} passed, 0 failed, ${linenNodes.notApplicable} not-applicable (total ${linenNodes.total}, min ${linenContrast.minTextSeen.toFixed(2)}:1) & 0 CSP/console/overflow errors`
  );

  if (browserResultOut) {
    await writeFile(
      browserResultOut,
      JSON.stringify({
        ok: true,
        dark_contrast: {
          theme: 'Dark Slate (proof drawer collapsed)',
          total_text_nodes: String(darkNodes.total),
          passed: String(darkContrast.textChecked),
          failed: '0',
          not_applicable: String(darkNodes.notApplicable),
          not_applicable_reasons: {
            collapsed_details: String(darkNodes.collapsedDetails),
            sr_only_live_region: String(darkNodes.srOnlyLiveRegion),
            other_hidden: String(darkNodes.otherHidden),
          },
          min_ratio: darkContrast.minTextSeen.toFixed(2),
          violations: '0',
        },
        linen_contrast: {
          theme: 'Linen Light (proof drawer expanded)',
          total_text_nodes: String(linenNodes.total),
          passed: String(linenContrast.textChecked),
          failed: '0',
          not_applicable: String(linenNodes.notApplicable),
          not_applicable_reasons: {
            collapsed_details: String(linenNodes.collapsedDetails),
            sr_only_live_region: String(linenNodes.srOnlyLiveRegion),
            other_hidden: String(linenNodes.otherHidden),
          },
          min_ratio: linenContrast.minTextSeen.toFixed(2),
          violations: '0',
        },
        live_region_count: 1,
        two_tab_zero_bleed: true,
        stale_pass_publish_disabled: true,
        captures: [
          'captures/01_morning_after_wick_dark.png',
          'captures/02_morning_after_wick_linen_tab_b.png',
          'captures/03_pocket_successor_proof_drawer.png',
        ],
      }, null, 2) + '\n',
      'utf8'
    );
  }
  console.log('ALL 5 MORNING-AFTER VIEWER C17 PLAYWRIGHT COURTS PASSED');
} finally {
  if (browser) await browser.close();
  await stopServer();
}
