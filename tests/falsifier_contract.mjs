// Reusable App-Agnostic Playwright Falsifier Contract for UI-A11y Primitive Kit
// Zero application hardcoding: targets only chartered .fb-* / [data-fb-*] primitives and caller options.
// Exports 7 structured audit helpers:
//   1. auditContrastInPage
//   2. auditDropdownZeroOcclusion
//   3. auditTooltipZeroOcclusion
//   4. auditThreeSilhouettes
//   5. auditGestaltProximity
//   6. auditZeroJumpSlot
//   7. auditSingleTopBarAndPopovers

import assert from 'node:assert/strict';

async function waitForUiSettle(page, settleMs = 160) {
  if (settleMs > 0) await page.waitForTimeout(settleMs);
  await page.evaluate(async () => {
    if (typeof document.getAnimations === 'function') {
      await Promise.allSettled(document.getAnimations().map(a => a.finished));
    }
    await new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)));
  });
}

function rectOverlap(a, b) {
  const x = Math.max(0, Math.min(a.right, b.right) - Math.max(a.left, b.left));
  const y = Math.max(0, Math.min(a.bottom, b.bottom) - Math.max(a.top, b.top));
  return x * y;
}

/**
 * 1. Audit WCAG 2.2 AA/AAA rendered text & non-text UI contrast inside `rootSelector`.
 */
export async function auditContrastInPage(page, options = {}) {
  const {
    minTextRatio = 4.5,
    minUiRatio = 3.0,
    label = 'contrast',
    rootSelector = 'body',
    ignoreSelector = '.fb-sr-only, [hidden], .fb-select-menu:not(.is-open), .fb-popover-card:not(.is-open)',
    extraStrokeSelectors = [],
    settleMs = 160,
    throwOnViolation = true,
  } = options;

  await waitForUiSettle(page, settleMs);

  const report = await page.evaluate(({ rootSel, ignoreSel, strokeSels }) => {
    function parseCssColor(str) {
      if (!str || str === 'transparent') return null;
      const m = str.match(/rgba?\(\s*([\d.]+)\s*[,\s]\s*([\d.]+)\s*[,\s]\s*([\d.]+)(?:\s*[,/]\s*([\d.]+))?\s*\)/i);
      if (!m) return null;
      return { r: Number(m[1]), g: Number(m[2]), b: Number(m[3]), a: m[4] === undefined ? 1 : Number(m[4]) };
    }
    function blend(fg, bg) {
      const a = fg.a ?? 1;
      return {
        r: fg.r * a + bg.r * (1 - a),
        g: fg.g * a + bg.g * (1 - a),
        b: fg.b * a + bg.b * (1 - a),
        a: 1,
      };
    }
    function effectiveBg(el) {
      const layers = [];
      let cur = el;
      while (cur && cur.nodeType === 1) {
        const bg = parseCssColor(getComputedStyle(cur).backgroundColor);
        if (bg && bg.a > 0) layers.push(bg);
        cur = cur.parentElement;
      }
      const rootBg = parseCssColor(getComputedStyle(document.documentElement).backgroundColor) || { r: 17, g: 19, b: 21, a: 1 };
      let out = rootBg;
      for (let i = layers.length - 1; i >= 0; i--) {
        out = blend(layers[i], out);
      }
      return out;
    }
    function lum(c) {
      const ch = [c.r, c.g, c.b].map(v => v / 255).map(v => (v <= 0.04045 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4));
      return ch[0] * 0.2126 + ch[1] * 0.7152 + ch[2] * 0.0722;
    }
    function ratio(a, b) {
      const l1 = lum(a);
      const l2 = lum(b);
      return (Math.max(l1, l2) + 0.05) / (Math.min(l1, l2) + 0.05);
    }

    const scopeRoot = document.querySelector(rootSel) || document.body;
    const isElemVisible = el => {
      if (!el) return false;
      if (ignoreSel && typeof el.closest === 'function' && el.closest(ignoreSel)) return false;
      if (typeof el.checkVisibility === 'function' && !el.checkVisibility({ checkOpacity: true, checkVisibilityCSS: true })) return false;
      const r = el.getBoundingClientRect();
      if (r.width === 0 || r.height === 0) return false;
      const cs = getComputedStyle(el);
      return cs.visibility !== 'hidden' && cs.display !== 'none';
    };

    const textSamples = [];
    let minTextSeen = Infinity;
    let textChecked = 0;

    const walker = document.createTreeWalker(scopeRoot, NodeFilter.SHOW_TEXT);
    let node;
    while ((node = walker.nextNode())) {
      if (!node.textContent || !node.textContent.trim()) continue;
      const el = node.parentElement;
      if (!isElemVisible(el)) continue;
      const cs = getComputedStyle(el);
      const fg = parseCssColor(cs.color);
      const bg = effectiveBg(el);
      if (!fg || !bg) continue;
      const cr = ratio(blend(fg, bg), bg);
      textChecked++;
      if (cr < minTextSeen) minTextSeen = cr;
      textSamples.push({ tag: el.tagName, id: el.id, cls: el.className, text: node.textContent.trim().slice(0, 40), ratio: cr });
    }

    for (const svgText of scopeRoot.querySelectorAll('svg text')) {
      if (!isElemVisible(svgText)) continue;
      const svgEl = svgText.closest('svg');
      const bg = effectiveBg(svgEl?.parentElement || svgEl);
      const fg = parseCssColor(getComputedStyle(svgText).fill);
      if (!fg || !bg) continue;
      const cr = ratio(fg, bg);
      textChecked++;
      if (cr < minTextSeen) minTextSeen = cr;
      textSamples.push({ tag: 'svg:text', id: svgText.id, cls: svgText.getAttribute('class') || '', text: svgText.textContent.trim().slice(0, 40), ratio: cr });
    }

    const uiChecks = [];

    for (const f of scopeRoot.querySelectorAll('.fb-field')) {
      if (!isElemVisible(f)) continue;
      const cs = getComputedStyle(f);
      const bc = parseCssColor(cs.borderTopColor);
      const bg = effectiveBg(f);
      const parentBg = effectiveBg(f.parentElement);
      if (bc && bg) uiChecks.push({ kind: 'fb-field-inner', id: f.id, ratio: ratio(bc, bg) });
      if (bc && parentBg) uiChecks.push({ kind: 'fb-field-outer', id: f.id, ratio: ratio(bc, parentBg) });
    }

    for (const c of scopeRoot.querySelectorAll('.fb-carrier')) {
      if (!isElemVisible(c)) continue;
      const cs = getComputedStyle(c);
      const bc = parseCssColor(cs.borderTopColor);
      const bg = effectiveBg(c);
      if (bc && bg) uiChecks.push({ kind: 'fb-carrier-border', id: c.id || c.dataset.posture, ratio: ratio(bc, bg) });
    }

    for (const sep of scopeRoot.querySelectorAll('[role="separator"]')) {
      if (sep.hidden || !isElemVisible(sep)) continue;
      const pill = sep.querySelector('.fb-splitter-pill');
      const dot = sep.querySelector('.fb-splitter-dot');
      if (pill) {
        const pillBg = parseCssColor(getComputedStyle(pill).backgroundColor);
        const laneBg = effectiveBg(sep);
        const prevPane = sep.previousElementSibling;
        const paneBg = prevPane ? effectiveBg(prevPane) : laneBg;
        if (pillBg && laneBg) uiChecks.push({ kind: 'splitter-pill-vs-lane', id: sep.id, ratio: ratio(pillBg, laneBg) });
        if (pillBg && paneBg) uiChecks.push({ kind: 'splitter-pill-vs-pane', id: sep.id, ratio: ratio(pillBg, paneBg) });
        if (pillBg && dot) {
          const dotBg = parseCssColor(getComputedStyle(dot).backgroundColor);
          if (dotBg) uiChecks.push({ kind: 'splitter-dot-vs-pill', id: sep.id, ratio: ratio(dotBg, pillBg) });
        }
      }
    }

    for (const al of scopeRoot.querySelectorAll('.fb-resident-alert')) {
      if (al.hidden || !isElemVisible(al)) continue;
      const oc = parseCssColor(getComputedStyle(al).outlineColor);
      const bg = effectiveBg(al);
      if (oc && bg) uiChecks.push({ kind: 'resident-alert-outline', id: al.id, ratio: ratio(oc, bg) });
    }

    for (const hb of scopeRoot.querySelectorAll('.fb-help-btn')) {
      if (!isElemVisible(hb)) continue;
      const btnCs = getComputedStyle(hb);
      const discCs = getComputedStyle(hb, '::before');
      const outerBg = effectiveBg(hb);
      const rawDiscBg = parseCssColor(discCs.backgroundColor);
      const discBg = rawDiscBg ? blend(rawDiscBg, outerBg) : outerBg;
      const discBorder = parseCssColor(discCs.borderTopColor);
      const glyphFg = parseCssColor(btnCs.color);
      if (discBorder && discBg) uiChecks.push({ kind: 'help-disc-border-inner', id: hb.id, ratio: ratio(discBorder, discBg) });
      if (discBorder && outerBg) uiChecks.push({ kind: 'help-disc-border-outer', id: hb.id, ratio: ratio(discBorder, outerBg) });
      if (glyphFg && discBg) {
        const cr = ratio(blend(glyphFg, discBg), discBg);
        textChecked++;
        if (cr < minTextSeen) minTextSeen = cr;
        textSamples.push({ tag: 'BUTTON.fb-help-btn', id: hb.id, cls: hb.className, text: hb.textContent.trim(), ratio: cr });
      }
    }

    for (const tr of scopeRoot.querySelectorAll('.fb-accordion-trigger')) {
      if (!isElemVisible(tr)) continue;
      const trCs = getComputedStyle(tr);
      const trigBg = effectiveBg(tr);
      const parentBg = effectiveBg(tr.parentElement);
      const hairline = parseCssColor(trCs.borderBottomColor);
      if (hairline && trigBg) uiChecks.push({ kind: 'accordion-hairline-inner', id: tr.id, ratio: ratio(hairline, trigBg) });
      if (hairline && parentBg) uiChecks.push({ kind: 'accordion-hairline-outer', id: tr.id, ratio: ratio(hairline, parentBg) });
      const chevFg = parseCssColor(getComputedStyle(tr, '::before').color);
      if (chevFg && trigBg) {
        const cr = ratio(blend(chevFg, trigBg), trigBg);
        textChecked++;
        if (cr < minTextSeen) minTextSeen = cr;
        textSamples.push({ tag: 'BUTTON.fb-accordion-trigger::before', id: tr.id, cls: tr.className, text: '▸/▾', ratio: cr });
      }
    }

    const pageGround = effectiveBg(document.body);
    for (const card of scopeRoot.querySelectorAll('.fb-popover-card, .fb-reveal-pill, #fb-reveal-pill')) {
      if (!isElemVisible(card)) continue;
      const cs = getComputedStyle(card);
      const bc = parseCssColor(cs.borderTopColor);
      const cardBg = effectiveBg(card);
      if (bc && cardBg) uiChecks.push({ kind: 'popover-border-inner', id: card.id, ratio: ratio(bc, cardBg) });
      if (bc && pageGround) uiChecks.push({ kind: 'popover-border-outer', id: card.id, ratio: ratio(bc, pageGround) });
    }

    for (const item of strokeSels || []) {
      const sel = typeof item === 'string' ? item : item?.selector;
      const contSel = typeof item === 'object' ? item?.containerSelector : null;
      if (!sel) continue;
      const container = contSel ? scopeRoot.querySelector(contSel) : null;
      const targetRoot = container || scopeRoot;
      if (container && !isElemVisible(container)) continue;
      for (const el of targetRoot.querySelectorAll(sel)) {
        if (!isElemVisible(el)) continue;
        const sc = parseCssColor(getComputedStyle(el).stroke);
        const bg = effectiveBg(container || el.closest('svg')?.parentElement || el.parentElement);
        if (sc && bg) uiChecks.push({ kind: 'svg-stroke', id: el.id || el.getAttribute('class') || el.tagName, ratio: ratio(sc, bg) });
      }
    }

    return { textChecked, minTextSeen, textSamples, uiChecks };
  }, { rootSel: rootSelector, ignoreSel: ignoreSelector, strokeSels: extraStrokeSelectors });

  const textViolations = report.textSamples.filter(v => v.ratio < minTextRatio);
  const uiViolations = report.uiChecks.filter(v => v.ratio < minUiRatio);
  const minUiSeen = report.uiChecks.length ? Math.min(...report.uiChecks.map(x => x.ratio)) : Infinity;
  const ok = textViolations.length === 0 && uiViolations.length === 0;
  const result = {
    ok,
    label,
    textChecked: report.textChecked,
    minTextSeen: report.minTextSeen,
    uiChecked: report.uiChecks.length,
    minUiSeen,
    textViolations,
    uiViolations,
    violations: [...textViolations, ...uiViolations],
  };

  if (throwOnViolation && !ok) {
    assert.equal(textViolations.length, 0, `${label}: text contrast < ${minTextRatio}:1: ${JSON.stringify(textViolations.slice(0, 5))}`);
    assert.equal(uiViolations.length, 0, `${label}: UI boundary contrast < ${minUiRatio}:1: ${JSON.stringify(uiViolations.slice(0, 5))}`);
  }
  return result;
}

/**
 * 2. Audit `.fb-select` downward opening, viewport clamping, 0px trigger/label occlusion, Escape & keyboard navigation.
 */
export async function auditDropdownZeroOcclusion(page, selectIdOrOpts, options = {}) {
  const merged = typeof selectIdOrOpts === 'string'
    ? { selectId: selectIdOrOpts, ...options }
    : { ...(selectIdOrOpts || {}), ...options };
  const {
    selectId,
    expectFlip = false,
    testKeyboard = true,
    expectedPickIndex = -1,
    minHeight = 40,
    label = selectId || 'dropdown',
    throwOnViolation = true,
  } = merged;

  assert.ok(selectId, 'auditDropdownZeroOcclusion requires selectId');
  const trigger = page.locator(`#${selectId}-trigger`);
  const violations = [];

  await page.evaluate(({ id, center }) => {
    const el = document.getElementById(`${id}-trigger`);
    el?.scrollIntoView({ block: center ? 'center' : 'nearest' });
  }, { id: selectId, center: !expectFlip });
  await page.evaluate(() => new Promise(r => requestAnimationFrame(r)));

  await trigger.click();
  await page.waitForFunction(id => document.getElementById(`${id}-trigger`)?.getAttribute('aria-expanded') === 'true', selectId);
  await page.evaluate(() => new Promise(r => requestAnimationFrame(r)));

  const geom = await page.evaluate(id => {
    const trig = document.getElementById(`${id}-trigger`);
    const m = document.getElementById(`${id}-menu`);
    const lbl = document.querySelector(`label[for="${id}-trigger"]`);
    const tr = trig.getBoundingClientRect();
    const mr = m.getBoundingClientRect();
    const lr = lbl ? lbl.getBoundingClientRect() : null;
    return {
      vw: window.innerWidth,
      vh: window.innerHeight,
      trig: { top: tr.top, bottom: tr.bottom, left: tr.left, right: tr.right, width: tr.width, height: tr.height },
      menu: { top: mr.top, bottom: mr.bottom, left: mr.left, right: mr.right, width: mr.width, height: mr.height },
      label: lr ? { top: lr.top, bottom: lr.bottom, left: lr.left, right: lr.right, width: lr.width, height: lr.height } : null,
      placement: m.dataset.placement || '',
      optionCount: m.querySelectorAll('[role="option"]').length,
    };
  }, selectId);

  if (!(geom.menu.width >= Math.min(geom.trig.width, geom.vw - 16) - 1)) {
    violations.push(`${label}: menu width ${geom.menu.width} too narrow vs trigger ${geom.trig.width}`);
  }
  if (!(geom.menu.height >= minHeight)) {
    violations.push(`${label}: menu height ${geom.menu.height} < ${minHeight}`);
  }
  if (!(geom.menu.left >= 0 && geom.menu.right <= geom.vw + 0.5)) {
    violations.push(`${label}: menu horizontally outside viewport (${geom.menu.left}..${geom.menu.right} vs ${geom.vw})`);
  }
  if (!(geom.menu.top >= 0 && geom.menu.bottom <= geom.vh + 0.5)) {
    violations.push(`${label}: menu vertically outside viewport (${geom.menu.top}..${geom.menu.bottom} vs ${geom.vh})`);
  }
  if (rectOverlap(geom.menu, geom.trig) !== 0) {
    violations.push(`${label}: menu overlaps trigger`);
  }
  if (geom.label && rectOverlap(geom.menu, geom.label) !== 0) {
    violations.push(`${label}: menu overlaps its <label>`);
  }
  if (!expectFlip && !(geom.menu.top >= geom.trig.bottom - 0.5)) {
    violations.push(`${label}: expected downward open (menu.top=${geom.menu.top} >= trig.bottom=${geom.trig.bottom})`);
  }

  await trigger.focus();
  await page.keyboard.press('Escape');
  if ((await trigger.getAttribute('aria-expanded')) !== 'false') {
    violations.push(`${label}: Escape did not close menu`);
  }
  if ((await trigger.getAttribute('aria-activedescendant')) !== null) {
    violations.push(`${label}: aria-activedescendant lingered after Escape`);
  }
  if ((await page.evaluate(() => document.activeElement?.id)) !== `${selectId}-trigger`) {
    violations.push(`${label}: Escape did not keep focus on trigger`);
  }

  if (testKeyboard && geom.optionCount > 1) {
    await page.keyboard.press('ArrowDown');
    if ((await trigger.getAttribute('aria-expanded')) !== 'true') {
      violations.push(`${label}: ArrowDown did not open menu`);
    }
    const activeBefore = await trigger.getAttribute('aria-activedescendant');
    await page.keyboard.press('ArrowDown');
    const activeAfter = await trigger.getAttribute('aria-activedescendant');
    if (expectedPickIndex >= 0) {
      await page.keyboard.press('Home');
      for (let i = 0; i < expectedPickIndex; i++) await page.keyboard.press('ArrowDown');
      await page.keyboard.press('Enter');
      if ((await trigger.getAttribute('aria-expanded')) !== 'false') {
        violations.push(`${label}: Enter did not close after pick`);
      }
      if ((await page.evaluate(() => document.activeElement?.id)) !== `${selectId}-trigger`) {
        violations.push(`${label}: Enter did not restore focus to trigger`);
      }
    } else {
      if (activeBefore === activeAfter) {
        violations.push(`${label}: ArrowDown did not advance active option`);
      }
      await page.keyboard.press('Escape');
    }
  }

  const ok = violations.length === 0;
  const result = { ok, label, selectId, geom, violations };
  if (throwOnViolation && !ok) {
    assert.deepEqual(violations, [], `${label}: dropdown occlusion/a11y violations: ${violations.join('; ')}`);
  }
  return result;
}

/**
 * 3. Audit `[data-fb-hint]` / `.fb-help-btn` tooltips for 0px anchor/label/neighbor occlusion,
 *    tether <= maxTetherPx, viewport containment, and focus-safe Escape dismissal (WCAG 1.4.13).
 */
export async function auditTooltipZeroOcclusion(page, options = {}) {
  const {
    triggerIds = null,
    triggerSelector = '[data-fb-hint]',
    stickyTopSelector = '[data-fb-sticky-top="true"], [data-witness-strip="true"]',
    maxTetherPx = 28.5,
    hoverDelayMs = 430,
    label = 'tooltips',
    throwOnViolation = true,
  } = options;

  const targets = Array.isArray(triggerIds)
    ? triggerIds.map(id => ({ id, selector: `#${id}` }))
    : await page.evaluate(sel => {
        const list = [];
        let idx = 0;
        for (const el of document.querySelectorAll(sel)) {
          if (el.classList?.contains('fb-sr-only') || el.closest('[hidden], .fb-select-menu:not(.is-open), .fb-popover-card:not(.is-open)')) continue;
          const r = el.getBoundingClientRect();
          if (r.width <= 0 || r.height <= 0) continue;
          const cs = getComputedStyle(el);
          if (cs.display === 'none' || cs.visibility === 'hidden') continue;
          if (!el.id) el.id = `fb-audit-hint-${++idx}`;
          list.push({ id: el.id, selector: `#${el.id}` });
        }
        return list;
      }, triggerSelector);

  const results = [];
  const violations = [];

  for (const target of targets) {
    const id = target.id;
    await page.mouse.move(1, 1);
    await page.evaluate(({ tid, stickySel }) => {
      const el = document.getElementById(tid);
      if (!el) return;
      let inSticky = false;
      if (stickySel) {
        try {
          for (const s of document.querySelectorAll(stickySel)) {
            if (s.contains(el)) { inSticky = true; break; }
          }
        } catch {}
      }
      if (inSticky) window.scrollTo(0, 0);
      else el.scrollIntoView({ block: 'center' });
    }, { tid: id, stickySel: stickyTopSelector });
    await page.evaluate(() => new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r))));

    const beforeActiveId = await page.evaluate(() => document.activeElement?.id || '');
    const isHelpBtn = await page.evaluate(tid => Boolean(document.getElementById(tid)?.classList.contains('fb-help-btn')), id);

    if (isHelpBtn) {
      await page.locator(`#${id}`).click();
    } else {
      const box = await page.locator(`#${id}`).boundingBox();
      if (!box) {
        violations.push(`${label} #${id}: missing boundingBox`);
        continue;
      }
      await page.mouse.move(box.x + box.width / 2, box.y + box.height / 2);
      await page.waitForTimeout(hoverDelayMs);
    }
    await page.locator('#fb-help-tip').waitFor({ state: 'visible' });

    const audit = await page.evaluate(({ tid, stickySel }) => {
      const overlap = (a, b) => {
        const x = Math.max(0, Math.min(a.right, b.right) - Math.max(a.left, b.left));
        const y = Math.max(0, Math.min(a.bottom, b.bottom) - Math.max(a.top, b.top));
        return x * y;
      };
      const anchor = document.getElementById(tid);
      const tip = document.getElementById('fb-help-tip');
      const ar = anchor.getBoundingClientRect();
      const tr = tip.getBoundingClientRect();
      const lbl = document.querySelector(`label[for="${tid}"]`);
      const lr = lbl ? lbl.getBoundingClientRect() : null;
      const vw = window.innerWidth;
      const vh = window.innerHeight;
      const dx = tr.right < ar.left ? (ar.left - tr.right) : (tr.left > ar.right ? (tr.left - ar.right) : 0);
      const dy = tr.bottom < ar.top ? (ar.top - tr.bottom) : (tr.top > ar.bottom ? (tr.top - ar.bottom) : 0);

      const hits = [];
      if (stickySel) {
        try {
          for (const strip of document.querySelectorAll(stickySel)) {
            if (!strip || strip.contains(anchor)) continue;
            const cs = getComputedStyle(strip);
            if (cs.position !== 'sticky' && cs.position !== 'fixed') continue;
            const sr = strip.getBoundingClientRect();
            const area = overlap(tr, sr);
            if (area > 0.25) hits.push({ id: strip.id || strip.className || 'sticky-top', area: Math.round(area * 10) / 10 });
          }
        } catch {}
      }

      const clippedRect = el => {
        const b = el.getBoundingClientRect();
        let left = b.left;
        let right = b.right;
        let top = b.top;
        let bottom = b.bottom;
        if (right <= left || bottom <= top) return null;
        let cur = el.parentElement;
        while (cur && cur !== document.documentElement) {
          const cs = getComputedStyle(cur);
          const cx = cs.overflowX === 'hidden' || cs.overflowX === 'auto' || cs.overflowX === 'scroll' || cs.overflowX === 'clip';
          const cy = cs.overflowY === 'hidden' || cs.overflowY === 'auto' || cs.overflowY === 'scroll' || cs.overflowY === 'clip';
          if (cx || cy) {
            const cr = cur.getBoundingClientRect();
            if (cx) { left = Math.max(left, cr.left); right = Math.min(right, cr.right); }
            if (cy) { top = Math.max(top, cr.top); bottom = Math.min(bottom, cr.bottom); }
            if (right <= left || bottom <= top) return null;
          }
          cur = cur.parentElement;
        }
        return { left, right, top, bottom, width: right - left, height: bottom - top };
      };

      const openPopoverCards = [...document.querySelectorAll('.fb-popover-card.is-open')]
        .filter(p => !p.hidden && p.getBoundingClientRect().width > 0 && p.getBoundingClientRect().height > 0)
        .map(p => ({ el: p, rect: p.getBoundingClientRect() }));

      const intersectBox = (a, b) => {
        const left = Math.max(a.left, b.left);
        const right = Math.min(a.right, b.right);
        const top = Math.max(a.top, b.top);
        const bottom = Math.min(a.bottom, b.bottom);
        return right > left && bottom > top ? { left, right, top, bottom } : null;
      };

      for (const el of document.querySelectorAll('button, [role="combobox"], input, textarea, summary, a, .fb-splitter-pill')) {
        if (el === anchor || el.classList.contains('fb-sr-only') || el.closest('[hidden], .fb-select-menu:not(.is-open), .fb-popover-card:not(.is-open)')) continue;
        const r = clippedRect(el);
        if (!r || r.width <= 0 || r.height <= 0 || r.right <= 0 || r.left >= vw || r.bottom <= 0 || r.top >= vh) continue;
        const hitBox = intersectBox(tr, r);
        if (!hitBox) continue;
        let area = (hitBox.right - hitBox.left) * (hitBox.bottom - hitBox.top);
        for (const pop of openPopoverCards) {
          if (pop.el.contains(el)) continue;
          area = Math.max(0, area - overlap(hitBox, pop.rect));
        }
        if (area > 0.25) {
          hits.push({
            id: el.id || el.className || el.tagName,
            text: (el.textContent || '').trim().slice(0, 28),
            area: Math.round(area * 10) / 10,
          });
        }
      }

      return {
        id: tid,
        vw,
        vh,
        placement: tip.dataset.placement || '',
        tip: { left: tr.left, right: tr.right, top: tr.top, bottom: tr.bottom, width: tr.width, height: tr.height },
        anchorOverlap: overlap(tr, ar),
        labelOverlap: lr ? overlap(tr, lr) : 0,
        dx,
        dy,
        hits,
      };
    }, { tid: id, stickySel: stickyTopSelector });

    const itemViolations = [];
    if (!(audit.tip.left >= 0 && audit.tip.right <= audit.vw + 0.5)) itemViolations.push(`#${id}: tooltip X escaped viewport`);
    if (!(audit.tip.top >= 0 && audit.tip.bottom <= audit.vh + 0.5)) itemViolations.push(`#${id}: tooltip Y escaped viewport`);
    if (audit.anchorOverlap !== 0) itemViolations.push(`#${id}: tooltip overlapped anchor`);
    if (audit.labelOverlap !== 0) itemViolations.push(`#${id}: tooltip overlapped <label>`);
    if (!(audit.dx <= maxTetherPx && audit.dy <= maxTetherPx)) itemViolations.push(`#${id}: tooltip untethered (dx=${audit.dx.toFixed(1)}, dy=${audit.dy.toFixed(1)})`);
    if (audit.hits.length > 0) itemViolations.push(`#${id} (${audit.placement}): occluded neighbors ${JSON.stringify(audit.hits)}`);

    await page.mouse.move(1, 1);
    await page.keyboard.press('Escape');
    if (await page.locator('#fb-help-tip').isVisible()) {
      itemViolations.push(`#${id}: Escape did not dismiss tooltip`);
    }
    if (!isHelpBtn) {
      const afterActiveId = await page.evaluate(() => document.activeElement?.id || '');
      if (afterActiveId !== beforeActiveId) {
        itemViolations.push(`#${id}: Escape on hovered tooltip stole focus (${beforeActiveId} -> ${afterActiveId})`);
      }
    }

    results.push({ ...audit, violations: itemViolations });
    for (const v of itemViolations) violations.push(`${label} ${v}`);
  }

  const ok = violations.length === 0;
  const report = { ok, label, checkedCount: results.length, results, violations };
  if (throwOnViolation && !ok) {
    assert.deepEqual(violations, [], `${label}: tooltip occlusion violations: ${violations.join('; ')}`);
  }
  return report;
}

/**
 * 4. Audit Law E5's 3 distinct interactive silhouettes (.fb-btn vs .fb-accordion-trigger vs .fb-help-btn),
 *    >= 44px target floors, .fb-field uniformity, and panel containment.
 */
export async function auditThreeSilhouettes(page, options = {}) {
  const {
    rootSelector = 'body',
    minHitFloor = 43.9,
    discSizePx = 22,
    discTolerancePx = 0.5,
    requireButtons = 1,
    requireAccordions = 1,
    requireHelpButtons = 1,
    checkFields = true,
    checkContainment = true,
    label = 'three-silhouettes',
    throwOnViolation = true,
  } = options;

  const data = await page.evaluate(({ rootSel, minFloor, discPx, discTol, checkF, checkCont }) => {
    const scope = document.querySelector(rootSel) || document.body;
    const isVis = el => {
      if (!el || el.classList?.contains('fb-sr-only') || el.closest('[hidden], .fb-select-menu:not(.is-open), .fb-popover-card:not(.is-open)')) return false;
      const r = el.getBoundingClientRect();
      if (r.width <= 0 || r.height <= 0) return false;
      const cs = getComputedStyle(el);
      return cs.display !== 'none' && cs.visibility !== 'hidden';
    };

    const smallTargets = [];
    const escapedControls = [];
    const violations = [];

    for (const el of scope.querySelectorAll('button, a, input:not([type="hidden"]), select:not(.fb-select-native), textarea, summary, [role="combobox"]')) {
      if (!isVis(el) || el.classList.contains('fb-skip-link')) continue;
      const r = el.getBoundingClientRect();
      if (r.width < minFloor || r.height < minFloor) {
        smallTargets.push({ id: el.id || el.className || el.tagName, width: Math.round(r.width * 10) / 10, height: Math.round(r.height * 10) / 10 });
      }
      if (checkCont) {
        const panel = el.closest('.fb-panel, .fb-panel-inset, .fb-popover-card, .fb-split-pane');
        if (panel && isVis(panel)) {
          const pr = panel.getBoundingClientRect();
          if (r.left < pr.left - 1.5 || r.right > pr.right + 1.5) {
            escapedControls.push({ id: el.id || el.className || el.tagName, panel: panel.id || panel.className, left: r.left, right: r.right, panelLeft: pr.left, panelRight: pr.right });
          }
        }
      }
    }

    const buttons = [...scope.querySelectorAll('.fb-btn:not(.fb-item-btn):not(.fb-help-btn):not(.fb-skip-link)')].filter(isVis);
    for (const btn of buttons) {
      const cs = getComputedStyle(btn);
      const r = btn.getBoundingClientRect();
      if (parseFloat(cs.borderTopWidth) < 1) {
        violations.push(`fb-btn ${btn.id || btn.textContent.trim()} missing framed border (${cs.borderTopWidth})`);
      }
      if (r.width < minFloor || r.height < minFloor) {
        violations.push(`fb-btn ${btn.id || btn.textContent.trim()} below hit floor (${r.width.toFixed(1)}x${r.height.toFixed(1)})`);
      }
    }

    const accordions = [...scope.querySelectorAll('.fb-accordion-trigger')].filter(isVis);
    for (const acc of accordions) {
      const cs = getComputedStyle(acc);
      const beforeCs = getComputedStyle(acc, '::before');
      const r = acc.getBoundingClientRect();
      if (acc.classList.contains('fb-btn')) {
        violations.push(`fb-accordion-trigger ${acc.id} must not combine with .fb-btn`);
      }
      if (cs.borderTopWidth !== '0px' || cs.borderLeftWidth !== '0px' || cs.borderRightWidth !== '0px') {
        violations.push(`fb-accordion-trigger ${acc.id} must be unboxed flat rail (borders=${cs.borderTopWidth}/${cs.borderLeftWidth}/${cs.borderRightWidth})`);
      }
      if (parseFloat(cs.borderBottomWidth) < 1 || cs.borderBottomStyle !== 'solid') {
        violations.push(`fb-accordion-trigger ${acc.id} missing solid bottom hairline`);
      }
      if (!beforeCs.content || !/[▸▾]/.test(beforeCs.content)) {
        violations.push(`fb-accordion-trigger ${acc.id} missing leading ▸/▾ chevron`);
      }
      if (r.height < minFloor) {
        violations.push(`fb-accordion-trigger ${acc.id} height ${r.height.toFixed(1)} < ${minFloor}`);
      }
    }

    const helpBtns = [...scope.querySelectorAll('.fb-help-btn')].filter(isVis);
    for (const hb of helpBtns) {
      const cs = getComputedStyle(hb);
      const disc = getComputedStyle(hb, '::before');
      const r = hb.getBoundingClientRect();
      if (hb.classList.contains('fb-btn')) {
        violations.push(`fb-help-btn ${hb.id} must not combine with .fb-btn`);
      }
      if (cs.backgroundColor !== 'rgba(0, 0, 0, 0)') {
        violations.push(`fb-help-btn ${hb.id} outer pad must be transparent (got ${cs.backgroundColor})`);
      }
      if (r.width < minFloor || r.height < minFloor) {
        violations.push(`fb-help-btn ${hb.id} hit pad below floor (${r.width.toFixed(1)}x${r.height.toFixed(1)})`);
      }
      const dw = parseFloat(disc.width);
      const dh = parseFloat(disc.height);
      const dr = parseFloat(disc.borderTopLeftRadius);
      if (Math.abs(dw - discPx) > discTol || Math.abs(dh - discPx) > discTol) {
        violations.push(`fb-help-btn ${hb.id} disc size ${dw}x${dh} outside ${discPx}±${discTol}px`);
      }
      if (!(dr >= 99)) {
        violations.push(`fb-help-btn ${hb.id} disc not circular (radius=${dr})`);
      }
      if (parseFloat(disc.borderTopWidth) < 1 || disc.borderTopStyle !== 'solid') {
        violations.push(`fb-help-btn ${hb.id} disc missing solid border`);
      }
    }

    const fields = checkF ? [...scope.querySelectorAll('.fb-field')].filter(isVis) : [];
    for (const f of fields) {
      const cs = getComputedStyle(f);
      const r = f.getBoundingClientRect();
      if (r.height < minFloor) {
        violations.push(`fb-field ${f.id || f.name} height ${r.height.toFixed(1)} < ${minFloor}`);
      }
      if (parseFloat(cs.borderTopWidth) < 1) {
        violations.push(`fb-field ${f.id || f.name} missing border`);
      }
    }

    return {
      counts: {
        buttons: buttons.length,
        accordions: accordions.length,
        helpButtons: helpBtns.length,
        fields: fields.length,
      },
      smallTargets,
      escapedControls,
      violations,
    };
  }, {
    rootSel: rootSelector,
    minFloor: minHitFloor,
    discPx: discSizePx,
    discTol: discTolerancePx,
    checkF: checkFields,
    checkCont: checkContainment,
  });

  const violations = [...data.violations];
  if (data.counts.buttons < requireButtons) violations.push(`expected >= ${requireButtons} visible .fb-btn, found ${data.counts.buttons}`);
  if (data.counts.accordions < requireAccordions) violations.push(`expected >= ${requireAccordions} visible .fb-accordion-trigger, found ${data.counts.accordions}`);
  if (data.counts.helpButtons < requireHelpButtons) violations.push(`expected >= ${requireHelpButtons} visible .fb-help-btn, found ${data.counts.helpButtons}`);
  for (const st of data.smallTargets) violations.push(`target below ${minHitFloor}px floor: ${JSON.stringify(st)}`);
  for (const ec of data.escapedControls) violations.push(`control escaped container: ${JSON.stringify(ec)}`);

  const ok = violations.length === 0;
  const result = {
    ok,
    label,
    counts: data.counts,
    smallTargets: data.smallTargets,
    escapedControls: data.escapedControls,
    violations,
  };
  if (throwOnViolation && !ok) {
    assert.deepEqual(violations, [], `${label}: three-silhouettes violations: ${violations.slice(0, 8).join('; ')}`);
  }
  return result;
}

/**
 * 5. Audit Context <-> Container Gestalt proximity invariants & monotone density token ladder.
 */
export async function auditGestaltProximity(page, options = {}) {
  const {
    rootSelector = 'body',
    extraContainerSelectors = [],
    extraSubgroupPairs = [],
    checkTokenLadder = true,
    label = 'gestalt',
    throwOnViolation = true,
  } = options;

  const res = await page.evaluate(({ rootSel, extraCont, extraPairs }) => {
    const scope = document.querySelector(rootSel) || document.body;
    const px = v => {
      const n = parseFloat(v);
      return Number.isFinite(n) ? n : 0;
    };
    const isVis = el => {
      if (!el || el.classList?.contains('fb-sr-only') || el.closest('[hidden], .fb-select-menu:not(.is-open), .fb-popover-card:not(.is-open)')) return false;
      const r = el.getBoundingClientRect();
      if (r.width <= 0 || r.height <= 0) return false;
      const cs = getComputedStyle(el);
      return cs.display !== 'none' && cs.visibility !== 'hidden';
    };

    const rootCs = getComputedStyle(document.documentElement);
    const ladder = {
      unit: px(rootCs.getPropertyValue('--unit')),
      padY: px(rootCs.getPropertyValue('--feel-pad-y')),
      gap: px(rootCs.getPropertyValue('--feel-gap')),
      padX: px(rootCs.getPropertyValue('--feel-pad-x')),
      panelPad: px(rootCs.getPropertyValue('--feel-panel-pad')),
      outerPad: px(rootCs.getPropertyValue('--feel-outer-pad')),
    };

    const baseContainers = [
      '.fb-topbar', '.fb-container', '.fb-panel', '.fb-panel-inset', '.fb-split-pane',
      '.fb-resident', '.fb-resident-idle', '.fb-resident-alert',
      '.fb-legend', '.fb-popover-card', '.fb-accordion-body', '.fb-selection-card',
      '.fb-readonly', '.fb-carrier', '.fb-kv-list', 'footer',
    ];
    const containerSel = [...baseContainers, ...extraCont].join(', ');
    const containerViolations = [];
    let containersChecked = 0;

    for (const el of scope.querySelectorAll(containerSel)) {
      if (!isVis(el)) continue;
      const cs = getComputedStyle(el);
      const padBlock = Math.min(px(cs.paddingTop), px(cs.paddingBottom));
      const padInline = Math.min(px(cs.paddingLeft), px(cs.paddingRight));
      const isUnboxed =
        cs.backgroundColor === 'rgba(0, 0, 0, 0)' &&
        px(cs.borderTopWidth) === 0 &&
        px(cs.outlineWidth) === 0 &&
        padBlock === 0 &&
        padInline === 0;
      if (isUnboxed) continue;
      const rowGap = px(cs.rowGap);
      const colGap = px(cs.columnGap);
      const disp = cs.display;
      containersChecked++;

      if (disp.includes('grid')) {
        const cols = (cs.gridTemplateColumns || '').trim().split(/\s+/).filter(Boolean).length;
        if (padBlock < rowGap - 0.5) {
          containerViolations.push({ id: el.id || el.className || el.tagName, axis: 'grid-block', padBlock, rowGap });
        }
        if (cols > 1 && padInline < colGap - 0.5) {
          containerViolations.push({ id: el.id || el.className || el.tagName, axis: 'grid-inline', padInline, colGap });
        }
      } else if (disp.includes('flex')) {
        if (cs.flexDirection.startsWith('column')) {
          if (padBlock < rowGap - 0.5) {
            containerViolations.push({ id: el.id || el.className || el.tagName, axis: 'flex-col-block', padBlock, rowGap });
          }
        } else {
          if (padInline < colGap - 0.5) {
            containerViolations.push({ id: el.id || el.className || el.tagName, axis: 'flex-row-inline', padInline, colGap });
          }
          if (cs.flexWrap !== 'nowrap' && padBlock < rowGap - 0.5) {
            containerViolations.push({ id: el.id || el.className || el.tagName, axis: 'flex-wrap-block', padBlock, rowGap });
          }
        }
      }
    }

    const basePairs = [
      ['.fb-field-group', 'form, .fb-stack', 'row'],
      ['.fb-legend-modes', '.fb-legend-header', 'col'],
      ['.fb-kv-row', '.fb-kv-list', 'row'],
      ['.fb-item-list > li', '.fb-item-list', 'row'],
      ['.fb-cluster[role="group"], .fb-field-group .fb-cluster, .fb-action-wrap .fb-cluster', '.fb-stack, form', 'vsStack'],
    ];
    const subgroupViolations = [];
    let subgroupsChecked = 0;

    for (const [subSel, parentSel, mode] of [...basePairs, ...extraPairs]) {
      for (const sub of scope.querySelectorAll(subSel)) {
        if (!isVis(sub)) continue;
        const parent = sub.parentElement?.closest(parentSel);
        if (!parent || !isVis(parent)) continue;
        const scs = getComputedStyle(sub);
        const pcs = getComputedStyle(parent);
        const sRow = px(scs.rowGap);
        const sCol = px(scs.columnGap);
        const pRow = px(pcs.rowGap);
        const pCol = px(pcs.columnGap);
        subgroupsChecked++;
        if (mode === 'row' && !(sRow < pRow - 0.25)) {
          subgroupViolations.push({ sub: sub.id || sub.className, parent: parent.id || parent.className, mode, sRow, pRow });
        } else if (mode === 'col' && !(sCol < pCol - 0.25)) {
          subgroupViolations.push({ sub: sub.id || sub.className, parent: parent.id || parent.className, mode, sCol, pCol });
        } else if (mode === 'both' && !(sRow < pRow - 0.25 && sCol < pCol - 0.25)) {
          subgroupViolations.push({ sub: sub.id || sub.className, parent: parent.id || parent.className, mode, sRow, pRow, sCol, pCol });
        } else if (mode === 'vsStack' && !(sRow < pRow - 0.25 && sCol < pRow - 0.25)) {
          subgroupViolations.push({ sub: sub.id || sub.className, parent: parent.id || parent.className, mode, sRow, sCol, pRow });
        }
      }
    }

    return { ladder, containersChecked, subgroupsChecked, containerViolations, subgroupViolations };
  }, { rootSel: rootSelector, extraCont: extraContainerSelectors, extraPairs: extraSubgroupPairs });

  const violations = [];
  if (checkTokenLadder) {
    const L = res.ladder;
    const validLadder =
      L.unit < 1.5 * L.unit &&
      1.5 * L.unit <= L.padY + 0.01 &&
      L.padY < L.gap &&
      L.gap < L.padX &&
      L.padX < L.panelPad &&
      L.panelPad < L.outerPad;
    if (!validLadder) {
      violations.push(`${label}: non-monotone Gestalt token ladder ${JSON.stringify(L)}`);
    }
  }
  for (const cv of res.containerViolations) {
    violations.push(`${label}: containerPadding < intraGroupGap ${JSON.stringify(cv)}`);
  }
  for (const sv of res.subgroupViolations) {
    violations.push(`${label}: intraGroupGap >= interGroupGap ${JSON.stringify(sv)}`);
  }

  const ok = violations.length === 0;
  const result = {
    ok,
    label,
    ladder: res.ladder,
    containersChecked: res.containersChecked,
    subgroupsChecked: res.subgroupsChecked,
    containerViolations: res.containerViolations,
    subgroupViolations: res.subgroupViolations,
    violations,
  };
  if (throwOnViolation && !ok) {
    assert.deepEqual(violations, [], `${label}: Gestalt proximity violations: ${violations.slice(0, 6).join('; ')}`);
  }
  return result;
}

/**
 * 6. Audit Law E1a zero-jump reserved footprints (.fb-resident / .fb-selection-card) across state transitions.
 */
export async function auditZeroJumpSlot(page, options = {}) {
  const {
    slotSelector,
    siblingSelectors = [],
    triggerSteps = [],
    tolerancePx = 0,
    measureInScrollContainer = null,
    settleFrames = 2,
    label = 'zero-jump-slot',
    throwOnViolation = true,
  } = options;

  assert.ok(slotSelector, 'auditZeroJumpSlot requires slotSelector');

  const snapshot = () => page.evaluate(({ slotSel, sibSels, scrollSel }) => {
    const sc = scrollSel ? document.querySelector(scrollSel) : null;
    const scRect = sc ? sc.getBoundingClientRect() : null;
    const measure = sel => {
      const el = document.querySelector(sel);
      if (!el) return null;
      const r = el.getBoundingClientRect();
      if (sc && scRect) {
        return {
          left: Math.round((r.left - scRect.left + sc.scrollLeft) * 100) / 100,
          top: Math.round((r.top - scRect.top + sc.scrollTop) * 100) / 100,
          height: Math.round(r.height * 100) / 100,
          width: Math.round(r.width * 100) / 100,
        };
      }
      return {
        left: Math.round((r.left + window.scrollX) * 100) / 100,
        top: Math.round((r.top + window.scrollY) * 100) / 100,
        height: Math.round(r.height * 100) / 100,
        width: Math.round(r.width * 100) / 100,
      };
    };
    const siblings = {};
    for (const s of sibSels) siblings[s] = measure(s);
    return { slot: measure(slotSel), siblings };
  }, { slotSel: slotSelector, sibSels: siblingSelectors, scrollSel: measureInScrollContainer });

  const settle = () => page.evaluate(frames => new Promise(resolve => {
    let left = Math.max(1, frames);
    const tick = () => {
      if (--left <= 0) resolve();
      else requestAnimationFrame(tick);
    };
    requestAnimationFrame(tick);
  }), settleFrames);

  await settle();
  const baseline = await snapshot();
  const violations = [];
  if (!baseline.slot) {
    violations.push(`${label}: slotSelector "${slotSelector}" not found`);
  }
  for (const s of siblingSelectors) {
    if (!baseline.siblings[s]) violations.push(`${label}: siblingSelector "${s}" not found`);
  }

  const stepResults = [];
  for (let i = 0; i < triggerSteps.length; i++) {
    const rawStep = triggerSteps[i];
    const stepName = typeof rawStep === 'string' ? rawStep : (rawStep.name || rawStep.click || `step-${i + 1}`);
    if (typeof rawStep === 'string') {
      await page.locator(rawStep).click();
    } else if (typeof rawStep.action === 'function') {
      await rawStep.action(page);
    } else if (typeof rawStep.click === 'string') {
      await page.locator(rawStep.click).click();
    }
    await settle();
    const after = await snapshot();
    const stepDiffs = {
      name: stepName,
      slotDeltaH: baseline.slot && after.slot ? Math.round((after.slot.height - baseline.slot.height) * 100) / 100 : null,
      siblings: {},
    };
    if (stepDiffs.slotDeltaH !== null && Math.abs(stepDiffs.slotDeltaH) > tolerancePx) {
      violations.push(`${label} [${stepName}]: slot height shifted by ${stepDiffs.slotDeltaH}px`);
    }
    for (const s of siblingSelectors) {
      const b = baseline.siblings[s];
      const a = after.siblings[s];
      if (!b || !a) continue;
      const dx = Math.round((a.left - b.left) * 100) / 100;
      const dy = Math.round((a.top - b.top) * 100) / 100;
      stepDiffs.siblings[s] = { dx, dy };
      if (Math.abs(dx) > tolerancePx || Math.abs(dy) > tolerancePx) {
        violations.push(`${label} [${stepName}] sibling "${s}" shifted dx=${dx}px dy=${dy}px`);
      }
    }
    stepResults.push(stepDiffs);
  }

  const ok = violations.length === 0;
  const result = { ok, label, baseline, stepResults, violations };
  if (throwOnViolation && !ok) {
    assert.deepEqual(violations, [], `${label}: zero-jump violations: ${violations.join('; ')}`);
  }
  return result;
}

/**
 * 7. Audit Law E4a single slim top bar (<= maxTopBarHeight) + anchored top-layer popovers
 *    (0.00px workspace shove, compact width, in-viewport, Escape focus restore, mutual exclusion).
 */
export async function auditSingleTopBarAndPopovers(page, options = {}) {
  const {
    topBarSelector = '[data-fb-sticky-top="true"], .fb-topbar',
    workspaceSelector = 'main',
    maxTopBarHeight = 64,
    maxPopoverWidth = 440,
    popovers = [],
    testMutualExclusion = true,
    testEscapeRestoreFocus = true,
    label = 'single-topbar-and-popovers',
    throwOnViolation = true,
  } = options;

  const violations = [];

  const barAudit = await page.evaluate(({ barSel, wsSel }) => {
    const isVis = el => {
      if (!el || el.closest('[hidden]')) return false;
      const r = el.getBoundingClientRect();
      if (r.width <= 0 || r.height <= 0) return false;
      const cs = getComputedStyle(el);
      return cs.display !== 'none' && cs.visibility !== 'hidden';
    };
    const seen = new Set();
    const bars = [];
    for (const el of document.querySelectorAll(barSel)) {
      if (seen.has(el) || !isVis(el)) continue;
      seen.add(el);
      const r = el.getBoundingClientRect();
      bars.push({ id: el.id || el.className || el.tagName, height: Math.round(r.height * 100) / 100, bottom: Math.round(r.bottom * 100) / 100 });
    }
    const ws = document.querySelector(wsSel);
    const wsTop = ws ? Math.round((ws.getBoundingClientRect().top + window.scrollY) * 100) / 100 : null;
    return { bars, wsTop };
  }, { barSel: topBarSelector, wsSel: workspaceSelector });

  const topBarCount = barAudit.bars.length;
  const topBarHeight = topBarCount > 0 ? barAudit.bars[0].height : 0;
  if (topBarCount !== 1) {
    violations.push(`${label}: expected exactly 1 visible top bar matching "${topBarSelector}", found ${topBarCount}`);
  }
  if (topBarCount >= 1 && topBarHeight > maxTopBarHeight) {
    violations.push(`${label}: top bar height ${topBarHeight}px > ${maxTopBarHeight}px`);
  }

  const popoverResults = [];
  for (let i = 0; i < popovers.length; i++) {
    const spec = popovers[i];
    const name = spec.name || spec.popoverSelector;
    const wsBefore = await page.evaluate(wsSel => {
      const ws = document.querySelector(wsSel);
      return ws ? ws.getBoundingClientRect().top + window.scrollY : null;
    }, workspaceSelector);

    await page.locator(spec.triggerSelector).click();
    await waitForUiSettle(page, 120);

    const openMetrics = await page.evaluate(({ trigSel, popSel, wsSel }) => {
      const trig = document.querySelector(trigSel);
      const pop = document.querySelector(popSel);
      const ws = document.querySelector(wsSel);
      const pr = pop ? pop.getBoundingClientRect() : null;
      return {
        visible: Boolean(pop && !pop.hidden && pr && pr.width > 0 && pr.height > 0),
        width: pr ? Math.round(pr.width * 100) / 100 : 0,
        height: pr ? Math.round(pr.height * 100) / 100 : 0,
        inViewport: Boolean(pr && pr.left >= -0.5 && pr.right <= window.innerWidth + 0.5 && pr.top >= -0.5 && pr.bottom <= window.innerHeight + 0.5),
        expanded: trig?.getAttribute('aria-expanded') || '',
        wsTop: ws ? ws.getBoundingClientRect().top + window.scrollY : null,
      };
    }, { trigSel: spec.triggerSelector, popSel: spec.popoverSelector, wsSel: workspaceSelector });

    const wsDelta = (wsBefore !== null && openMetrics.wsTop !== null)
      ? Math.round((openMetrics.wsTop - wsBefore) * 100) / 100
      : 0;

    if (!openMetrics.visible) violations.push(`${label} [${name}]: popover did not open`);
    if (openMetrics.width > maxPopoverWidth) violations.push(`${label} [${name}]: popover width ${openMetrics.width}px > ${maxPopoverWidth}px`);
    if (!openMetrics.inViewport) violations.push(`${label} [${name}]: popover escaped viewport`);
    if (Math.abs(wsDelta) > 0.5) violations.push(`${label} [${name}]: popover shoved workspace by ${wsDelta}px`);

    let escapeClosed = null;
    let focusRestored = null;
    if (testEscapeRestoreFocus) {
      await page.keyboard.press('Escape');
      await waitForUiSettle(page, 60);
      const afterEsc = await page.evaluate(({ trigSel, popSel }) => {
        const trig = document.querySelector(trigSel);
        const pop = document.querySelector(popSel);
        const pr = pop ? pop.getBoundingClientRect() : null;
        return {
          closed: !pop || pop.hidden || !pr || (pr.width === 0 && pr.height === 0),
          focusRestored: Boolean(trig && document.activeElement === trig),
        };
      }, { trigSel: spec.triggerSelector, popSel: spec.popoverSelector });
      escapeClosed = afterEsc.closed;
      focusRestored = afterEsc.focusRestored;
      if (!escapeClosed) violations.push(`${label} [${name}]: Escape did not close popover`);
      if (!focusRestored) violations.push(`${label} [${name}]: Escape did not restore focus to trigger`);
    } else {
      await page.locator(spec.triggerSelector).click();
      await waitForUiSettle(page, 60);
    }

    popoverResults.push({
      name,
      ...openMetrics,
      wsDelta,
      escapeClosed,
      focusRestored,
    });
  }

  let mutualExclusionPassed = null;
  if (testMutualExclusion && popovers.length >= 2) {
    const first = popovers[0];
    const second = popovers[1];
    const wsBefore = await page.evaluate(wsSel => {
      const ws = document.querySelector(wsSel);
      return ws ? ws.getBoundingClientRect().top + window.scrollY : null;
    }, workspaceSelector);

    await page.locator(first.triggerSelector).click();
    await waitForUiSettle(page, 100);
    await page.locator(second.triggerSelector).click();
    await waitForUiSettle(page, 100);

    const mx = await page.evaluate(({ p1Sel, p2Sel, wsSel }) => {
      const isOpen = sel => {
        const el = document.querySelector(sel);
        if (!el || el.hidden) return false;
        const r = el.getBoundingClientRect();
        return r.width > 0 && r.height > 0;
      };
      const ws = document.querySelector(wsSel);
      return {
        firstOpen: isOpen(p1Sel),
        secondOpen: isOpen(p2Sel),
        wsTop: ws ? ws.getBoundingClientRect().top + window.scrollY : null,
      };
    }, { p1Sel: first.popoverSelector, p2Sel: second.popoverSelector, wsSel: workspaceSelector });

    const wsDelta = (wsBefore !== null && mx.wsTop !== null) ? Math.round((mx.wsTop - wsBefore) * 100) / 100 : 0;
    mutualExclusionPassed = !mx.firstOpen && mx.secondOpen && Math.abs(wsDelta) <= 0.5;
    if (!mutualExclusionPassed) {
      violations.push(`${label}: mutual exclusion failed (firstOpen=${mx.firstOpen}, secondOpen=${mx.secondOpen}, wsDelta=${wsDelta}px)`);
    }
    await page.keyboard.press('Escape');
    await waitForUiSettle(page, 60);
  }

  const ok = violations.length === 0;
  const result = {
    ok,
    label,
    topBarCount,
    topBarHeight,
    popoverResults,
    mutualExclusionPassed,
    violations,
  };
  if (throwOnViolation && !ok) {
    assert.deepEqual(violations, [], `${label}: single top-bar / popover violations: ${violations.join('; ')}`);
  }
  return result;
}
