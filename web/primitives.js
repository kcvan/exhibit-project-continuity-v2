'use strict';
// Unified Accessibility Primitive Kit — Single Source of Truth (CSP-safe, zero inline styles, zero HTML-string injection).
// Guards browser-only globals so Node vm simulated-DOM tests can safely load/exercise shared helpers.
(function (globalScope) {
  const hasDoc = typeof document !== 'undefined' && typeof document.createElement === 'function';
  const hasWin = typeof window !== 'undefined';
  const hasCssom = hasDoc && typeof CSSStyleSheet === 'function' && 'adoptedStyleSheets' in document;

  const DEFAULT_STICKY_TOP_SELECTOR = '[data-fb-sticky-top="true"], [data-witness-strip="true"], #board-strip';
  let stickyTopSelector = DEFAULT_STICKY_TOP_SELECTOR;
  const observedStickyTops = typeof WeakSet === 'function' ? new WeakSet() : null;
  let stickyTopResizeBound = false;

  const POSTURE_META = {
    admitted: { word: 'Admitted', glyph: '✓', dash: 'none' },
    projection: { word: 'Projection', glyph: '◇', dash: '10 4' },
    held: { word: 'Held', glyph: '?', dash: '1 4' },
    refused: { word: 'Refused', glyph: '×', dash: '6 3', hatch: true },
    neutral: { word: 'Neutral', glyph: '—', dash: 'solid-neutral' },
  };

  function cssEscape(str) {
    if (typeof CSS !== 'undefined' && typeof CSS.escape === 'function') return CSS.escape(String(str));
    return String(str).replace(/[^a-zA-Z0-9_-]/g, ch => '\\' + ch);
  }

  // --- CSP-safe CSSOM dynamic rule manager (adoptedStyleSheets, 0 style="..." violations) ---
  let dynamicSheet = null;
  const dynamicRules = new Map();

  function ensureSheet() {
    if (!hasCssom) return null;
    if (!dynamicSheet) {
      dynamicSheet = new CSSStyleSheet();
      document.adoptedStyleSheets = [...document.adoptedStyleSheets, dynamicSheet];
    }
    return dynamicSheet;
  }

  function flushDynamicRules() {
    const sheet = ensureSheet();
    if (!sheet) return;
    const text = [...dynamicRules.values()].map(r => `${r.selector} {\n  ${r.declarations}\n}`).join('\n');
    sheet.replaceSync(text);
  }

  function setDynamicRule(key, selector, declarations) {
    if (!hasCssom) return;
    dynamicRules.set(key, { selector, declarations });
    flushDynamicRules();
  }

  function removeDynamicRule(key) {
    if (!hasCssom) return;
    if (dynamicRules.delete(key)) flushDynamicRules();
  }

  // --- Feel & Conformance state on :root ---
  function applyFeel(opts = {}) {
    if (!hasDoc || !document.documentElement) return;
    const root = document.documentElement;
    if (opts.theme !== undefined) {
      if (opts.theme === 'linen') root.dataset.theme = 'linen';
      else delete root.dataset.theme;
    }
    if (opts.density !== undefined) {
      if (opts.density === 'compact' || opts.density === 'comfortable' || opts.density === 'standard') {
        root.dataset.density = opts.density;
      } else {
        delete root.dataset.density;
      }
    }
    if (opts.grip !== undefined) {
      const g = String(opts.grip);
      if (g === '24' || g === '28' || g === '32') root.dataset.grip = g;
      else delete root.dataset.grip;
    }
    if (opts.inkOnly !== undefined) {
      if (opts.inkOnly) root.dataset.inkOnly = 'true';
      else delete root.dataset.inkOnly;
    }
    if (opts.contrastBoost !== undefined) {
      if (opts.contrastBoost === true) root.dataset.contrastBoost = 'true';
      else if (opts.contrastBoost === false) root.dataset.contrastBoost = 'false';
      else delete root.dataset.contrastBoost;
    }
  }

  function readFeel() {
    if (!hasDoc || !document.documentElement) {
      return { theme: 'dark', density: 'standard', grip: '24', inkOnly: false, contrastBoost: false };
    }
    const d = document.documentElement.dataset;
    return {
      theme: d.theme === 'linen' ? 'linen' : 'dark',
      density: d.density || 'standard',
      grip: d.grip || '24',
      inkOnly: d.inkOnly === 'true',
      contrastBoost: d.contrastBoost === 'true',
    };
  }

  // --- Persistent ARIA live announcer (WCAG 4.1.3) ---
  let politeNode = null;
  let assertiveNode = null;

  function ensureAnnouncers() {
    if (!hasDoc || !document.body || typeof document.body.append !== 'function') return;
    if (!politeNode || !politeNode.isConnected) {
      politeNode = document.createElement('div');
      politeNode.id = 'fb-live-polite';
      politeNode.className = 'fb-sr-only';
      politeNode.setAttribute('role', 'status');
      politeNode.setAttribute('aria-live', 'polite');
      politeNode.setAttribute('aria-atomic', 'true');
      document.body.append(politeNode);
    }
    if (!assertiveNode || !assertiveNode.isConnected) {
      assertiveNode = document.createElement('div');
      assertiveNode.id = 'fb-live-assertive';
      assertiveNode.className = 'fb-sr-only';
      assertiveNode.setAttribute('role', 'alert');
      assertiveNode.setAttribute('aria-live', 'assertive');
      assertiveNode.setAttribute('aria-atomic', 'true');
      document.body.append(assertiveNode);
    }
  }

  function announce(message, priority = 'polite') {
    if (!hasDoc || !message) return;
    ensureAnnouncers();
    const target = priority === 'assertive' ? assertiveNode : politeNode;
    if (!target) return;
    target.textContent = '';
    const fire = () => { target.textContent = String(message); };
    if (typeof requestAnimationFrame === 'function') requestAnimationFrame(fire);
    else fire();
  }

  // --- SVG & StateCarrier (fb-carrier) ---
  function svgEl(tag, attrs = {}) {
    const node = document.createElementNS('http://www.w3.org/2000/svg', tag);
    for (const [k, v] of Object.entries(attrs)) node.setAttribute(k, String(v));
    return node;
  }

  function postureSvg(posture) {
    const icon = svgEl('svg', {
      class: 'fb-carrier-icon',
      width: 14,
      height: 14,
      viewBox: '0 0 20 20',
      'aria-hidden': 'true',
    });
    if (posture === 'admitted') {
      icon.append(
        svgEl('circle', { cx: 10, cy: 10, r: 7.5 }),
        svgEl('path', { d: 'M 6.5 10.3 L 9 12.9 L 14 7.4' })
      );
    } else if (posture === 'refused') {
      icon.append(
        svgEl('path', { d: 'M 5.2 2 L 14.8 2 L 18 5.2 L 18 14.8 L 14.8 18 L 5.2 18 L 2 14.8 L 2 5.2 Z' }),
        svgEl('path', { d: 'M 6.8 6.8 L 13.2 13.2 M 13.2 6.8 L 6.8 13.2' })
      );
    } else if (posture === 'held') {
      icon.append(
        svgEl('rect', { x: 2, y: 2, width: 16, height: 16, rx: 2 }),
        svgEl('path', { d: 'M 7.6 7.6 a 2.4 2.4 0 1 1 3.7 2 c -0.7 0.5 -1.3 1 -1.3 2' }),
        svgEl('circle', { cx: 10, cy: 14.7, r: 0.85 })
      );
    } else if (posture === 'neutral') {
      icon.append(svgEl('path', { d: 'M 4 10 L 16 10' }));
    } else {
      icon.append(
        svgEl('path', { d: 'M 10 2 L 18 10 L 10 18 L 2 10 Z' }),
        svgEl('circle', { cx: 10, cy: 10, r: 2 })
      );
    }
    return icon;
  }

  function createCarrier(posture, qualifier = '', opts = {}) {
    const key = POSTURE_META[posture] ? posture : 'projection';
    const meta = POSTURE_META[key];
    const el = document.createElement(opts.tag || 'span');
    el.className = opts.className ? `fb-carrier ${opts.className}` : 'fb-carrier';
    el.dataset.posture = key;
    if (key === 'refused') {
      const hatch = document.createElement('span');
      hatch.className = 'fb-refused-hatch';
      hatch.setAttribute('aria-hidden', 'true');
      el.append(hatch);
    }
    const word = document.createElement('span');
    word.className = 'fb-carrier-word';
    word.textContent = opts.word || meta.word;
    el.append(postureSvg(key), word);
    if (qualifier) {
      const sep = document.createElement('span');
      sep.className = 'fb-carrier-sep';
      sep.setAttribute('aria-hidden', 'true');
      sep.textContent = '·';
      const qual = document.createElement('span');
      qual.className = 'fb-carrier-qual';
      qual.textContent = qualifier;
      el.append(sep, qual);
    }
    return el;
  }

  // --- Button guard & disclosure helpers ---
  let delegatedGuardsBound = false;
  function bindDelegatedGuards() {
    if (delegatedGuardsBound || !hasDoc || typeof document.addEventListener !== 'function') return;
    delegatedGuardsBound = true;
    document.addEventListener('click', event => {
      const target = event.target?.closest?.('.fb-btn[aria-disabled="true"], button[aria-disabled="true"]');
      if (target) {
        event.preventDefault();
        event.stopImmediatePropagation();
      }
    }, true);
    document.addEventListener('keydown', event => {
      if (event.key !== 'Enter' && event.key !== ' ') return;
      const target = event.target?.closest?.('.fb-btn[aria-disabled="true"], button[aria-disabled="true"]');
      if (target) {
        event.preventDefault();
        event.stopImmediatePropagation();
      }
    }, true);
  }

  function setDisabled(button, reasonOrDisabled, reasonEl = null) {
    if (!button) return;
    const isDisabled = Boolean(reasonOrDisabled);
    if (isDisabled) {
      button.setAttribute('aria-disabled', 'true');
      if (typeof reasonOrDisabled === 'string' && reasonEl) reasonEl.textContent = reasonOrDisabled;
    } else {
      button.removeAttribute('aria-disabled');
      if (reasonEl && typeof reasonOrDisabled === 'string') reasonEl.textContent = reasonOrDisabled;
    }
  }

  function setDisclosureOpen(trigger, panel, open) {
    if (!trigger || !panel) return;
    const next = Boolean(open);
    const wasInside = !next && hasDoc && document.activeElement && typeof panel.contains === 'function' && panel.contains(document.activeElement);
    panel.hidden = !next;
    trigger.setAttribute('aria-expanded', String(next));
    if (wasInside && typeof trigger.focus === 'function') trigger.focus();
  }

  // --- SelectMenu (fb-select): WAI-ARIA Select-Only Combobox + Top-Layer Popover ---
  const selectControllers = new WeakMap();
  const openControllers = new Set();
  let selectAutoId = 1;

  function closeAllSelects(exceptCtrl = null) {
    for (const ctrl of [...openControllers]) {
      if (ctrl !== exceptCtrl) ctrl.close(false);
    }
  }

  function enhanceSelect(selectEl, opts = {}) {
    if (!selectEl || !hasDoc) return null;
    if (selectControllers.has(selectEl)) {
      const existing = selectControllers.get(selectEl);
      existing.sync();
      return existing;
    }
    if (!selectEl.id) selectEl.id = `fb-select-${selectAutoId++}`;
    const id = selectEl.id;
    const triggerId = `${id}-trigger`;
    const menuId = `${id}-menu`;
    const valueId = `${id}-value`;

    let labelEl = opts.labelEl || (typeof document.querySelector === 'function'
      ? document.querySelector(`label[for="${cssEscape(id)}"]`)
      : null);
    if (!labelEl && selectEl.parentNode && typeof selectEl.parentNode.querySelector === 'function') {
      labelEl = selectEl.parentNode.querySelector('label');
    }
    if (labelEl) {
      if (!labelEl.id) labelEl.id = `${id}-label`;
      labelEl.setAttribute('for', triggerId);
    }

    const wrap = document.createElement('div');
    wrap.className = opts.wrapClass ? `fb-select ${opts.wrapClass}` : 'fb-select';
    wrap.dataset.selectFor = id;

    if (selectEl.parentNode) {
      selectEl.parentNode.insertBefore(wrap, selectEl);
      wrap.append(selectEl);
    } else {
      wrap.append(selectEl);
    }

    selectEl.classList.add('fb-select-native', 'fb-sr-only');
    selectEl.setAttribute('tabindex', '-1');
    selectEl.setAttribute('aria-hidden', 'true');

    const trigger = document.createElement('button');
    trigger.type = 'button';
    trigger.id = triggerId;
    trigger.className = 'fb-btn fb-select-trigger';
    trigger.dataset.selectFor = id;
    if (selectEl.dataset?.focus) trigger.dataset.focus = selectEl.dataset.focus;
    if (selectEl.dataset?.fbHint) {
      trigger.dataset.fbHint = selectEl.dataset.fbHint;
      delete selectEl.dataset.fbHint;
    }
    trigger.setAttribute('role', 'combobox');
    trigger.setAttribute('aria-haspopup', 'listbox');
    trigger.setAttribute('aria-expanded', 'false');
    trigger.setAttribute('aria-controls', menuId);
    if (labelEl) trigger.setAttribute('aria-labelledby', `${labelEl.id} ${valueId}`);
    else trigger.setAttribute('aria-label', opts.label || selectEl.getAttribute('aria-label') || selectEl.name || id);

    const valueSpan = document.createElement('span');
    valueSpan.id = valueId;
    valueSpan.className = 'fb-select-value';

    const caret = svgEl('svg', {
      class: 'fb-select-caret',
      width: 14,
      height: 14,
      viewBox: '0 0 20 20',
      'aria-hidden': 'true',
    });
    caret.append(svgEl('path', { d: 'M 5 7.5 L 10 12.5 L 15 7.5' }));
    trigger.append(valueSpan, caret);

    const menu = document.createElement('ul');
    menu.id = menuId;
    menu.className = 'fb-select-menu';
    menu.dataset.selectFor = id;
    menu.setAttribute('role', 'listbox');
    if (labelEl) menu.setAttribute('aria-labelledby', labelEl.id);
    else menu.setAttribute('aria-label', opts.label || selectEl.name || id);
    menu.setAttribute('popover', 'manual');
    menu.hidden = true;

    wrap.append(trigger, menu);

    let isOpen = false;
    let activeIndex = -1;
    let optionMeta = [];
    let typeBuffer = '';
    let typeTimer = null;
    let internalMutating = false;

    function currentSelectedIndex() {
      const idx = optionMeta.findIndex(o => o.value === selectEl.value);
      return idx >= 0 ? idx : (optionMeta.length ? 0 : -1);
    }

    function setActiveIndex(nextIdx) {
      if (!optionMeta.length) {
        activeIndex = -1;
        trigger.removeAttribute('aria-activedescendant');
        return;
      }
      const clamped = Math.max(0, Math.min(optionMeta.length - 1, nextIdx));
      activeIndex = clamped;
      optionMeta.forEach((item, i) => {
        item.li.classList.toggle('is-active', i === clamped);
      });
      const activeEl = optionMeta[clamped].li;
      trigger.setAttribute('aria-activedescendant', activeEl.id);
      if (isOpen && typeof activeEl.scrollIntoView === 'function') {
        activeEl.scrollIntoView({ block: 'nearest' });
      }
    }

    function sync() {
      const nativeOptions = [...(selectEl.options || [])];
      const nodes = [];
      optionMeta = [];
      let selectedText = '';
      const selIdx = typeof selectEl.selectedIndex === 'number' ? selectEl.selectedIndex : -1;
      nativeOptions.forEach((opt, i) => {
        const li = document.createElement('li');
        li.id = `${id}-opt-${i}`;
        li.className = 'fb-select-option';
        li.setAttribute('role', 'option');
        const isSelected = selIdx >= 0 ? (i === selIdx) : (opt.value === selectEl.value);
        const isOptDisabled = Boolean(opt.disabled);
        li.setAttribute('aria-selected', String(isSelected));
        if (isOptDisabled) li.setAttribute('aria-disabled', 'true');
        else li.removeAttribute('aria-disabled');

        const lbl = document.createElement('span');
        lbl.className = 'fb-select-option-label';
        lbl.textContent = opt.textContent;
        li.append(lbl);

        if (isSelected) {
          selectedText = opt.textContent;
          const mark = document.createElement('span');
          mark.className = 'fb-select-option-mark';
          mark.setAttribute('aria-hidden', 'true');
          mark.textContent = '✓';
          li.append(mark);
        }
        li.addEventListener('pointerdown', event => {
          event.preventDefault();
        });
        li.addEventListener('click', () => {
          if (isOptDisabled) return;
          commitIndex(i);
        });
        nodes.push(li);
        optionMeta.push({ value: opt.value, text: opt.textContent, disabled: isOptDisabled, li });
      });
      menu.replaceChildren(...nodes);
      if (!selectedText && nativeOptions[0]) selectedText = nativeOptions[0].textContent;
      valueSpan.textContent = selectedText || opts.emptyText || 'No options';
      trigger.disabled = Boolean(selectEl.disabled) || nativeOptions.length === 0;
      if (isOpen) {
        setActiveIndex(activeIndex >= 0 ? Math.min(activeIndex, optionMeta.length - 1) : currentSelectedIndex());
        positionMenu();
      }
    }

    function commitIndex(idx) {
      const item = optionMeta[idx];
      if (!item || item.disabled) return;
      const changed = selectEl.value !== item.value;
      internalMutating = true;
      try {
        selectEl.value = item.value;
      } finally {
        internalMutating = false;
      }
      sync();
      close(true);
      if (changed) {
        selectEl.dispatchEvent(new Event('input', { bubbles: true }));
        selectEl.dispatchEvent(new Event('change', { bubbles: true }));
      }
    }

    function positionMenu() {
      if (!isOpen || !hasWin || typeof trigger.getBoundingClientRect !== 'function') return;
      const trigRect = trigger.getBoundingClientRect();
      const lblRect = labelEl && typeof labelEl.getBoundingClientRect === 'function' ? labelEl.getBoundingClientRect() : null;
      const vw = window.innerWidth || 1024;
      const vh = window.innerHeight || 768;
      const rootStyle = typeof getComputedStyle === 'function' ? getComputedStyle(document.documentElement) : null;
      const gap = parseFloat(rootStyle?.getPropertyValue('--feel-menu-gap')) || 4;
      const maxAllowedH = parseFloat(rootStyle?.getPropertyValue('--feel-menu-max-h')) || 260;

      const maxW = Math.max(120, Math.floor(vw - 16));
      const minW = Math.min(Math.max(120, Math.ceil(trigRect.width)), maxW);
      const sel = `#${cssEscape(menuId)}.is-open`;

      // Initial pass so menu width/scrollHeight reflect real wrapped option lines
      setDynamicRule(`select-${id}`, sel, [
        'position: fixed;',
        'inset: auto;',
        'margin: 0;',
        `min-width: ${minW}px;`,
        `max-width: ${maxW}px;`,
        `left: ${Math.max(8, Math.round(trigRect.left))}px;`,
        `top: ${Math.round(trigRect.bottom + gap)}px;`,
        `max-height: ${maxAllowedH}px;`,
      ].join(' '));

      const menuRect = menu.getBoundingClientRect();
      const naturalW = Math.max(minW, Math.min(Math.ceil(menuRect.width), maxW));
      const left = Math.max(8, Math.min(Math.round(trigRect.left), Math.round(vw - naturalW - 8)));

      const availBelow = Math.max(0, vh - trigRect.bottom - gap - 8);
      const labelAboveTrigger = lblRect && lblRect.height > 0 && lblRect.bottom <= trigRect.top + 4 && lblRect.top >= 0;
      const guardTop = labelAboveTrigger ? Math.min(trigRect.top, lblRect.top) : trigRect.top;
      const availAbove = Math.max(0, guardTop - gap - 8);
      const naturalH = Math.min(Math.ceil((menu.scrollHeight || menuRect.height || 48) + 2), maxAllowedH);

      const flipUp = availBelow < Math.min(naturalH, 120) && availAbove > availBelow;
      let top, maxH;
      if (flipUp) {
        maxH = Math.max(44, Math.floor(Math.min(maxAllowedH, availAbove)));
        const actualH = Math.min(naturalH, maxH);
        top = Math.max(8, Math.round(guardTop - gap - actualH));
        menu.dataset.placement = 'top';
      } else {
        top = Math.round(trigRect.bottom + gap);
        maxH = Math.max(44, Math.floor(Math.min(maxAllowedH, availBelow)));
        menu.dataset.placement = 'bottom';
      }

      setDynamicRule(`select-${id}`, sel, [
        'position: fixed;',
        'inset: auto;',
        'margin: 0;',
        `min-width: ${minW}px;`,
        `max-width: ${maxW}px;`,
        `left: ${left}px;`,
        `top: ${top}px;`,
        `max-height: ${maxH}px;`,
      ].join(' '));
    }

    function onViewportChange() {
      if (!isOpen) return;
      const r = trigger.getBoundingClientRect();
      const vh = window.innerHeight || 768;
      if (r.bottom < 0 || r.top > vh) {
        close(false);
        return;
      }
      positionMenu();
    }

    function onOutsidePointerDown(event) {
      if (!isOpen) return;
      if (wrap.contains(event.target) || menu.contains(event.target)) return;
      close(false);
    }

    function open(initialIndex = null) {
      if (trigger.disabled || !optionMeta.length) return;
      closeAllSelects(ctrl);
      isOpen = true;
      openControllers.add(ctrl);
      menu.hidden = false;
      menu.classList.add('is-open');
      if (typeof menu.showPopover === 'function') {
        try { menu.showPopover(); } catch {}
      }
      trigger.setAttribute('aria-expanded', 'true');
      setActiveIndex(initialIndex !== null ? initialIndex : currentSelectedIndex());
      positionMenu();
      if (hasWin) {
        window.addEventListener('resize', onViewportChange);
        window.addEventListener('scroll', onViewportChange, true);
      }
      document.addEventListener('pointerdown', onOutsidePointerDown, true);
    }

    function close(restoreFocus = false) {
      if (!isOpen) return;
      isOpen = false;
      openControllers.delete(ctrl);
      if (typeof menu.hidePopover === 'function') {
        try { menu.hidePopover(); } catch {}
      }
      menu.classList.remove('is-open');
      menu.hidden = true;
      trigger.setAttribute('aria-expanded', 'false');
      trigger.removeAttribute('aria-activedescendant');
      optionMeta.forEach(item => item.li.classList.remove('is-active'));
      removeDynamicRule(`select-${id}`);
      if (hasWin) {
        window.removeEventListener('resize', onViewportChange);
        window.removeEventListener('scroll', onViewportChange, true);
      }
      document.removeEventListener('pointerdown', onOutsidePointerDown, true);
      if (restoreFocus && typeof trigger.focus === 'function') trigger.focus();
    }

    function handleTypeAhead(ch) {
      if (!optionMeta.length) return;
      const lower = ch.toLowerCase();
      if (typeTimer) clearTimeout(typeTimer);
      const repeatedSingle = typeBuffer.length === 1 && typeBuffer === lower;
      typeBuffer = repeatedSingle ? lower : (typeBuffer + lower);
      typeTimer = setTimeout(() => { typeBuffer = ''; }, 500);

      const query = typeBuffer;
      const start = repeatedSingle ? (activeIndex + 1) % optionMeta.length : Math.max(0, activeIndex);
      for (let offset = 0; offset < optionMeta.length; offset++) {
        const idx = (start + offset) % optionMeta.length;
        if (optionMeta[idx].text.trim().toLowerCase().startsWith(query)) {
          setActiveIndex(idx);
          return;
        }
      }
      // Fallback to first letter if multi-char buffer missed
      if (query.length > 1) {
        for (let offset = 1; offset <= optionMeta.length; offset++) {
          const idx = (Math.max(0, activeIndex) + offset) % optionMeta.length;
          if (optionMeta[idx].text.trim().toLowerCase().startsWith(lower)) {
            typeBuffer = lower;
            setActiveIndex(idx);
            return;
          }
        }
      }
    }

    let ignoreNextClick = false;
    trigger.addEventListener('click', () => {
      if (ignoreNextClick) {
        ignoreNextClick = false;
        return;
      }
      if (isOpen) close(true);
      else open();
    });

    trigger.addEventListener('keydown', event => {
      const { key, altKey, ctrlKey, metaKey } = event;
      if (ctrlKey || metaKey) return;
      if (!isOpen) {
        if (key === 'Enter' || key === ' ') {
          event.preventDefault();
          ignoreNextClick = true;
          open();
        } else if (key === 'ArrowDown') {
          event.preventDefault();
          open(currentSelectedIndex());
        } else if (key === 'ArrowUp') {
          event.preventDefault();
          open(altKey ? currentSelectedIndex() : Math.max(0, optionMeta.length - 1));
        } else if (key.length === 1 && key !== ' ') {
          open();
          handleTypeAhead(key);
        }
        return;
      }
      if (key === 'Escape' || (altKey && key === 'ArrowUp')) {
        event.preventDefault();
        event.stopPropagation();
        close(true);
      } else if (key === 'Tab') {
        close(false);
      } else if (key === 'ArrowDown') {
        event.preventDefault();
        setActiveIndex(activeIndex + 1);
      } else if (key === 'ArrowUp') {
        event.preventDefault();
        setActiveIndex(activeIndex - 1);
      } else if (key === 'Home') {
        event.preventDefault();
        setActiveIndex(0);
      } else if (key === 'End') {
        event.preventDefault();
        setActiveIndex(optionMeta.length - 1);
      } else if (key === 'PageUp') {
        event.preventDefault();
        setActiveIndex(activeIndex - 5);
      } else if (key === 'PageDown') {
        event.preventDefault();
        setActiveIndex(activeIndex + 5);
      } else if (key === 'Enter' || key === ' ') {
        event.preventDefault();
        if (key === ' ') ignoreNextClick = true;
        commitIndex(activeIndex >= 0 ? activeIndex : currentSelectedIndex());
      } else if (key.length === 1 && !altKey) {
        event.preventDefault();
        handleTypeAhead(key);
      }
    });

    // Bidirectional sync for native <select> mutations (.value, .selectedIndex, replaceChildren, .selectOption)
    if (typeof HTMLSelectElement === 'function') {
      const valDesc = Object.getOwnPropertyDescriptor(HTMLSelectElement.prototype, 'value');
      const idxDesc = Object.getOwnPropertyDescriptor(HTMLSelectElement.prototype, 'selectedIndex');
      if (valDesc && valDesc.get && valDesc.set) {
        Object.defineProperty(selectEl, 'value', {
          configurable: true,
          get() { return valDesc.get.call(this); },
          set(v) {
            valDesc.set.call(this, v);
            if (!internalMutating) sync();
          },
        });
      }
      if (idxDesc && idxDesc.get && idxDesc.set) {
        Object.defineProperty(selectEl, 'selectedIndex', {
          configurable: true,
          get() { return idxDesc.get.call(this); },
          set(v) {
            idxDesc.set.call(this, v);
            if (!internalMutating) sync();
          },
        });
      }
    }

    selectEl.addEventListener('change', () => {
      if (!internalMutating) sync();
    });

    if (typeof MutationObserver === 'function') {
      const mo = new MutationObserver(() => sync());
      mo.observe(selectEl, { childList: true, subtree: true, attributes: true, characterData: true });
    }

    const ctrl = { select: selectEl, trigger, menu, wrap, sync, open, close };
    selectControllers.set(selectEl, ctrl);
    sync();
    return ctrl;
  }

  function enhanceAllSelects(root = document) {
    if (!hasDoc || typeof root.querySelectorAll !== 'function') return [];
    return [...root.querySelectorAll('select')].map(el => enhanceSelect(el));
  }

  function syncSelect(idOrEl) {
    if (!hasDoc) return;
    const el = typeof idOrEl === 'string' ? document.getElementById(idOrEl) : idOrEl;
    const ctrl = el ? selectControllers.get(el) : null;
    if (ctrl) ctrl.sync();
  }

  // --- SplitterGrip (fb-splitter): APG Window Splitter + Pointer/Keyboard 16px parity ---
  const splitterControllers = new WeakMap();

  function createSplitter(el, opts = {}) {
    if (!el || !hasDoc) return null;
    if (splitterControllers.has(el)) return splitterControllers.get(el);

    let state = {
      orientation: opts.orientation || el.getAttribute('aria-orientation') || 'vertical',
      min: Number(opts.min ?? 240),
      max: Number(opts.max ?? 760),
      value: Number(opts.value ?? 320),
      defaultValue: Number(opts.defaultValue ?? opts.value ?? 320),
      step: Number(opts.step ?? 16),
      snapThreshold: Number(opts.snapThreshold ?? 8),
      direction: Number(opts.direction ?? 1), // 1: drag right/down increases value; -1: inverted (right-docked inspector)
      onChange: typeof opts.onChange === 'function' ? opts.onChange : null,
      onReset: typeof opts.onReset === 'function' ? opts.onReset : null,
    };

    el.classList.add('fb-splitter');
    el.setAttribute('role', 'separator');
    if (!el.hasAttribute('tabindex')) el.setAttribute('tabindex', '0');
    el.setAttribute('aria-orientation', state.orientation);
    if (opts.label) el.setAttribute('aria-label', opts.label);
    if (opts.controls) el.setAttribute('aria-controls', opts.controls);

    if (!el.querySelector('.fb-splitter-pill')) {
      const pill = document.createElement('span');
      pill.className = 'fb-splitter-pill';
      pill.setAttribute('aria-hidden', 'true');
      for (let i = 0; i < 6; i++) {
        const dot = document.createElement('span');
        dot.className = 'fb-splitter-dot';
        pill.append(dot);
      }
      el.replaceChildren(pill);
    }

    function clampValue(v) {
      const lo = Math.min(state.min, state.max);
      const hi = Math.max(state.min, state.max);
      return Math.round(Math.max(lo, Math.min(hi, v)));
    }

    function syncAria() {
      state.value = clampValue(state.value);
      el.setAttribute('aria-orientation', state.orientation);
      el.setAttribute('aria-valuemin', String(Math.round(Math.min(state.min, state.max))));
      el.setAttribute('aria-valuemax', String(Math.round(Math.max(state.min, state.max))));
      el.setAttribute('aria-valuenow', String(Math.round(state.value)));
    }

    function emit(next, source, snap = false) {
      let val = clampValue(next);
      if (snap && state.snapThreshold > 0 && Math.abs(val - state.defaultValue) <= state.snapThreshold) {
        val = clampValue(state.defaultValue);
      }
      state.value = val;
      syncAria();
      if (state.onChange) state.onChange(val, { source });
    }

    function reset(source = 'reset') {
      state.value = clampValue(state.defaultValue);
      syncAria();
      if (state.onReset) state.onReset(state.value, { source });
      else if (state.onChange) state.onChange(state.value, { source });
    }

    let dragging = false;
    let pointerId = null;
    let startCoord = 0;
    let startValue = state.value;

    el.addEventListener('pointerdown', event => {
      if (event.button !== undefined && event.button !== 0) return;
      event.preventDefault();
      if (typeof el.focus === 'function') el.focus();
      dragging = true;
      pointerId = event.pointerId;
      startCoord = state.orientation === 'horizontal' ? event.clientY : event.clientX;
      startValue = state.value;
      el.dataset.dragging = 'true';
      if (typeof el.setPointerCapture === 'function' && pointerId !== undefined) {
        try { el.setPointerCapture(pointerId); } catch {}
      }
    });

    el.addEventListener('pointermove', event => {
      if (!dragging) return;
      const cur = state.orientation === 'horizontal' ? event.clientY : event.clientX;
      const delta = (cur - startCoord) * state.direction;
      emit(startValue + delta, 'pointer', true);
    });

    function endDrag(event) {
      if (!dragging) return;
      dragging = false;
      delete el.dataset.dragging;
      if (typeof el.releasePointerCapture === 'function' && pointerId !== null) {
        try { el.releasePointerCapture(pointerId); } catch {}
      }
      pointerId = null;
    }

    el.addEventListener('pointerup', endDrag);
    el.addEventListener('pointercancel', endDrag);
    el.addEventListener('dblclick', () => reset('dblclick'));

    el.addEventListener('keydown', event => {
      const { key } = event;
      const isHoriz = state.orientation === 'horizontal';
      if (!isHoriz && key === 'ArrowRight') {
        event.preventDefault();
        emit(state.value + state.step * state.direction, 'keyboard');
      } else if (!isHoriz && key === 'ArrowLeft') {
        event.preventDefault();
        emit(state.value - state.step * state.direction, 'keyboard');
      } else if (isHoriz && key === 'ArrowDown') {
        event.preventDefault();
        emit(state.value + state.step * state.direction, 'keyboard');
      } else if (isHoriz && key === 'ArrowUp') {
        event.preventDefault();
        emit(state.value - state.step * state.direction, 'keyboard');
      } else if (key === 'Home') {
        event.preventDefault();
        emit(state.min, 'keyboard');
      } else if (key === 'End') {
        event.preventDefault();
        emit(state.max, 'keyboard');
      } else if (key === 'Enter') {
        event.preventDefault();
        reset('keyboard');
      }
    });

    const ctrl = {
      el,
      getValue: () => state.value,
      setValue(v) { state.value = clampValue(v); syncAria(); },
      configure(next = {}) {
        state = { ...state, ...next };
        syncAria();
      },
      reset,
    };
    splitterControllers.set(el, ctrl);
    syncAria();
    return ctrl;
  }

  // --- Read-only Copy Buttons & Opt-in Legend ---
  function initCopyButtons(root = document) {
    if (!hasDoc || typeof root.querySelectorAll !== 'function') return;
    for (const btn of root.querySelectorAll('[data-copy-target]')) {
      if (btn.dataset.fbCopyBound === 'true') continue;
      btn.dataset.fbCopyBound = 'true';
      btn.addEventListener('click', async () => {
        const targetId = btn.dataset.copyTarget;
        const target = targetId ? document.getElementById(targetId) : null;
        const text = target ? target.textContent : '';
        if (!text) return;
        const originalLabel = btn.dataset.copyLabel || btn.textContent;
        btn.dataset.copyLabel = originalLabel;
        let copied = false;
        if (typeof navigator !== 'undefined' && navigator.clipboard?.writeText) {
          try { await navigator.clipboard.writeText(text); copied = true; } catch {}
        }
        const statusTarget = btn.dataset.copyStatus ? document.getElementById(btn.dataset.copyStatus) : null;
        const msg = copied ? 'Copied' : 'Selected for copy';
        if (statusTarget) statusTarget.textContent = msg;
        announce(`${msg}: ${text}`, 'polite');
        if (copied) {
          btn.textContent = 'Copied';
          setTimeout(() => { btn.textContent = originalLabel; }, 1400);
        }
      });
    }
  }

  function setLegendMode(legendEl, mode) {
    if (!legendEl) return;
    const valid = mode === 'sticky' || mode === 'hidden' ? mode : 'in-flow';
    legendEl.dataset.legendMode = valid;
    legendEl.hidden = valid === 'hidden';
    for (const btn of legendEl.querySelectorAll('[data-legend-choice]')) {
      btn.setAttribute('aria-pressed', String(btn.dataset.legendChoice === valid));
    }
    if (hasDoc && valid === 'sticky') {
      const h = typeof legendEl.getBoundingClientRect === 'function' ? Math.ceil(legendEl.getBoundingClientRect().height) : 0;
      setDynamicRule('legend-scroll-pad', 'html', `scroll-padding-top: calc(var(--fb-sticky-top-height, var(--board-strip-height, 0px)) + ${h}px + var(--feel-gap, 12px));`);
    } else {
      removeDynamicRule('legend-scroll-pad');
    }
  }

  function initLegends(root = document) {
    if (!hasDoc || typeof root.querySelectorAll !== 'function') return;
    for (const legendEl of root.querySelectorAll('.fb-legend')) {
      if (legendEl.dataset.fbLegendBound === 'true') continue;
      legendEl.dataset.fbLegendBound = 'true';
      for (const btn of legendEl.querySelectorAll('[data-legend-choice]')) {
        btn.addEventListener('click', () => setLegendMode(legendEl, btn.dataset.legendChoice));
      }
      if (typeof ResizeObserver === 'function') {
        new ResizeObserver(() => {
          if (legendEl.dataset.legendMode === 'sticky') setLegendMode(legendEl, 'sticky');
        }).observe(legendEl);
      }
      setLegendMode(legendEl, legendEl.dataset.legendMode || 'in-flow');
    }
  }

  // --- Non-occluding Top-Layer Help Tooltips (WCAG 1.4.13, strict CSP) ---
  let helpTipEl = null;
  let helpActiveAnchor = null;
  let helpClickPinned = false;
  let helpPrevDescribedBy = '';
  let helpShowTimer = null;
  let helpHideTimer = null;
  let helpDocBound = false;

  function clearHelpTimers() {
    if (helpShowTimer) {
      clearTimeout(helpShowTimer);
      helpShowTimer = null;
    }
    if (helpHideTimer) {
      clearTimeout(helpHideTimer);
      helpHideTimer = null;
    }
  }

  function readTipDelay() {
    if (!hasWin || typeof getComputedStyle !== 'function' || !document.documentElement) return 350;
    const raw = getComputedStyle(document.documentElement).getPropertyValue('--feel-tooltip-delay').trim();
    if (!raw) return 350;
    const n = parseFloat(raw);
    if (!Number.isFinite(n) || n < 0) return 350;
    return raw.endsWith('ms') ? n : (raw.endsWith('s') ? n * 1000 : n);
  }

  function hideHelpTip() {
    clearHelpTimers();
    if (helpActiveAnchor) {
      if (helpActiveAnchor.classList?.contains?.('fb-help-btn')) {
        helpActiveAnchor.setAttribute('aria-expanded', 'false');
      }
      if (helpPrevDescribedBy) helpActiveAnchor.setAttribute('aria-describedby', helpPrevDescribedBy);
      else helpActiveAnchor.removeAttribute?.('aria-describedby');
    }
    helpActiveAnchor = null;
    helpClickPinned = false;
    helpPrevDescribedBy = '';
    if (helpTipEl) {
      if (typeof helpTipEl.hidePopover === 'function') {
        try { helpTipEl.hidePopover(); } catch {}
      }
      helpTipEl.classList.remove('is-open');
      helpTipEl.hidden = true;
      removeDynamicRule('help-tip-pos');
    }
  }

  function scheduleHelpHide() {
    if (helpHideTimer) clearTimeout(helpHideTimer);
    helpHideTimer = setTimeout(() => {
      if (!helpClickPinned) hideHelpTip();
    }, 120);
  }

  function ensureHelpTip() {
    if (!hasDoc) return null;
    if (!helpTipEl || !helpTipEl.isConnected) {
      helpTipEl = document.getElementById('fb-help-tip');
      if (!helpTipEl) {
        helpTipEl = document.createElement('div');
        helpTipEl.id = 'fb-help-tip';
        helpTipEl.className = 'fb-help-tip';
        helpTipEl.setAttribute('role', 'tooltip');
        helpTipEl.setAttribute('popover', 'manual');
        helpTipEl.hidden = true;
        if (document.body && typeof document.body.append === 'function') {
          document.body.append(helpTipEl);
        }
      }
    }
    if (helpTipEl && helpTipEl.dataset.fbTipBound !== 'true') {
      helpTipEl.dataset.fbTipBound = 'true';
      helpTipEl.addEventListener('pointerenter', () => {
        if (helpHideTimer) {
          clearTimeout(helpHideTimer);
          helpHideTimer = null;
        }
      });
      helpTipEl.addEventListener('pointerleave', () => {
        if (!helpClickPinned) scheduleHelpHide();
      });
    }
    return helpTipEl;
  }

  function rectOverlapArea(a, b) {
    const w = Math.max(0, Math.min(a.right, b.right) - Math.max(a.left, b.left));
    const h = Math.max(0, Math.min(a.bottom, b.bottom) - Math.max(a.top, b.top));
    return w * h;
  }

  function expandRect(r, pad) {
    return {
      left: r.left - pad,
      right: r.right + pad,
      top: r.top - pad,
      bottom: r.bottom + pad,
    };
  }

  function clippedVisibleRect(el) {
    if (!el || typeof el.getBoundingClientRect !== 'function') return null;
    const base = el.getBoundingClientRect();
    let left = base.left;
    let right = base.right;
    let top = base.top;
    let bottom = base.bottom;
    if (right <= left || bottom <= top) return null;
    if (typeof getComputedStyle === 'function') {
      let cur = el.parentElement;
      const docEl = hasDoc ? document.documentElement : null;
      while (cur && cur !== docEl) {
        const cs = getComputedStyle(cur);
        const clipX = cs.overflowX === 'hidden' || cs.overflowX === 'auto' || cs.overflowX === 'scroll' || cs.overflowX === 'clip';
        const clipY = cs.overflowY === 'hidden' || cs.overflowY === 'auto' || cs.overflowY === 'scroll' || cs.overflowY === 'clip';
        if ((clipX || clipY) && typeof cur.getBoundingClientRect === 'function') {
          const cr = cur.getBoundingClientRect();
          if (clipX) {
            left = Math.max(left, cr.left);
            right = Math.min(right, cr.right);
          }
          if (clipY) {
            top = Math.max(top, cr.top);
            bottom = Math.min(bottom, cr.bottom);
          }
          if (right <= left || bottom <= top) return null;
        }
        cur = cur.parentElement;
      }
    }
    return { left, right, top, bottom, width: right - left, height: bottom - top };
  }

  function resolveStickyTopElements(root = document) {
    if (!hasDoc || !root) return [];
    const sel = stickyTopSelector || DEFAULT_STICKY_TOP_SELECTOR;
    const out = [];
    const seen = new Set();
    if (typeof root.querySelectorAll === 'function') {
      try {
        for (const el of root.querySelectorAll(sel)) {
          if (el && !seen.has(el)) {
            seen.add(el);
            out.push(el);
          }
        }
      } catch {}
    }
    if (out.length === 0 && typeof document.getElementById === 'function') {
      for (const part of sel.split(',')) {
        const m = part.trim().match(/^#([a-zA-Z0-9_-]+)$/);
        if (m) {
          const byId = document.getElementById(m[1]);
          if (byId && !seen.has(byId)) {
            seen.add(byId);
            out.push(byId);
          }
        }
      }
    }
    return out;
  }

  function syncStickyTopHeight(root = document) {
    if (!hasDoc) return 0;
    let maxH = 0;
    for (const el of resolveStickyTopElements(root)) {
      if (!el || el.hidden || typeof el.getBoundingClientRect !== 'function') continue;
      const cs = typeof getComputedStyle === 'function' ? getComputedStyle(el) : null;
      if (cs && cs.display === 'none') continue;
      if (cs && cs.position !== 'sticky' && cs.position !== 'fixed') continue;
      const r = el.getBoundingClientRect();
      if (r.height > maxH) maxH = Math.ceil(r.height);
    }
    if (maxH > 0) {
      setDynamicRule('fb-sticky-top-height', ':root', `--fb-sticky-top-height: ${maxH}px;`);
    } else {
      removeDynamicRule('fb-sticky-top-height');
    }
    return maxH;
  }

  function initStickyTopTracking(root = document) {
    if (!hasDoc) return;
    const els = resolveStickyTopElements(root);
    if (typeof ResizeObserver === 'function') {
      for (const el of els) {
        if (!el || (observedStickyTops && observedStickyTops.has(el))) continue;
        if (observedStickyTops) observedStickyTops.add(el);
        try {
          new ResizeObserver(() => syncStickyTopHeight(document)).observe(el);
        } catch {}
      }
    }
    if (!stickyTopResizeBound && hasWin && typeof window.addEventListener === 'function') {
      stickyTopResizeBound = true;
      window.addEventListener('resize', () => syncStickyTopHeight(document));
    }
    syncStickyTopHeight(root);
  }

  function setStickyTopSelector(selector) {
    stickyTopSelector = (typeof selector === 'string' && selector.trim())
      ? selector.trim()
      : DEFAULT_STICKY_TOP_SELECTOR;
    initStickyTopTracking(document);
    return stickyTopSelector;
  }

  function getStickyTopSelector() {
    return stickyTopSelector;
  }

  function collectHelpObstacles(anchor, vw, vh) {
    if (!hasDoc || typeof document.querySelectorAll !== 'function') return [];
    const out = [];
    for (const strip of resolveStickyTopElements(document)) {
      if (strip && !(typeof strip.contains === 'function' && strip.contains(anchor)) && typeof strip.getBoundingClientRect === 'function') {
        const cs = typeof getComputedStyle === 'function' ? getComputedStyle(strip) : null;
        if (!cs || cs.position === 'sticky' || cs.position === 'fixed') {
          const sr = strip.getBoundingClientRect();
          if (sr.width > 0 && sr.height > 0 && sr.bottom > 0 && sr.top < vh) {
            out.push({ left: sr.left, right: sr.right, top: sr.top, bottom: sr.bottom, weight: 500 });
          }
        }
      }
    }
    const sel = stickyTopSelector || DEFAULT_STICKY_TOP_SELECTOR;
    let localScope = null;
    if (typeof anchor.closest === 'function') {
      try {
        localScope = anchor.closest(`.fb-section-heading, .section-heading, .fb-popover-card, .fb-panel-inset, .fb-panel, ${sel}, header, nav`);
      } catch {
        localScope = anchor.closest('.fb-section-heading, .fb-popover-card, .fb-panel-inset, .fb-panel, header, nav');
      }
    }
    const nodes = document.querySelectorAll('button, [role="combobox"], input, textarea, summary, a, .fb-splitter-pill');
    for (const el of nodes) {
      if (el === anchor) continue;
      if (el.classList?.contains?.('fb-sr-only')) continue;
      if (typeof el.closest === 'function' && el.closest('[hidden], .fb-select-menu:not(.is-open)')) continue;
      const r = clippedVisibleRect(el);
      if (!r || r.width <= 0 || r.height <= 0) continue;
      if (r.right <= 0 || r.left >= vw || r.bottom <= 0 || r.top >= vh) continue;
      const sameScope = Boolean(localScope && typeof localScope.contains === 'function' && localScope.contains(el));
      out.push({
        left: r.left,
        right: r.right,
        top: r.top,
        bottom: r.bottom,
        weight: sameScope ? 1000 : 120,
      });
    }
    return out;
  }

  function positionHelpTip(anchor, tip) {
    if (!hasWin || typeof anchor.getBoundingClientRect !== 'function' || typeof tip.getBoundingClientRect !== 'function') return;
    const ar = anchor.getBoundingClientRect();
    const lbl = anchor.id && typeof document.querySelector === 'function'
      ? document.querySelector(`label[for="${cssEscape(anchor.id)}"]`)
      : null;
    const rawLr = lbl && typeof lbl.getBoundingClientRect === 'function' ? lbl.getBoundingClientRect() : null;
    const lr = rawLr && rawLr.width > 0 && rawLr.height > 0 ? rawLr : null;
    const vw = window.innerWidth || 1024;
    const vh = window.innerHeight || 768;
    const rootStyle = typeof getComputedStyle === 'function' ? getComputedStyle(document.documentElement) : null;
    const rawGap = parseFloat(rootStyle?.getPropertyValue('--feel-menu-gap')) || 4;
    const gap = Math.max(6, rawGap);

    const sel = stickyTopSelector || DEFAULT_STICKY_TOP_SELECTOR;
    let panelEl = null;
    if (typeof anchor.closest === 'function') {
      try {
        panelEl = anchor.closest(`.fb-popover-card, .fb-panel-inset, .fb-panel, ${sel}, header, nav`);
      } catch {
        panelEl = anchor.closest('.fb-popover-card, .fb-panel-inset, .fb-panel, header, nav');
      }
    }
    const panelRect = panelEl && typeof panelEl.getBoundingClientRect === 'function'
      ? panelEl.getBoundingClientRect()
      : null;
    const obstacles = collectHelpObstacles(anchor, vw, vh);
    const anchorPad = expandRect(ar, 1);
    const labelPad = lr ? expandRect(lr, 1) : null;
    const anchorCx = ar.left + ar.width / 2;
    const anchorCy = ar.top + ar.height / 2;

    function solveForMaxWidth(maxW) {
      const measureDecls = [
        'position: fixed;',
        'inset: auto;',
        'margin: 0;',
        'left: 8px;',
        'top: 8px;',
      ];
      if (maxW) measureDecls.push(`max-width: ${maxW};`);
      setDynamicRule('help-tip-pos', '#fb-help-tip.is-open', measureDecls.join(' '));
      const tipRect = tip.getBoundingClientRect();
      const tipW = tipRect.width || 240;
      const tipH = tipRect.height || 48;

      const rawCands = [];
      const seen = new Set();
      function pushCand(dir, x, y, dirBias) {
        const rx = Math.round(x);
        const ry = Math.round(y);
        const key = `${dir}:${rx}:${ry}`;
        if (seen.has(key)) return;
        seen.add(key);
        rawCands.push({ dir, left: rx, top: ry, dirBias });
      }

      const clampX = x => Math.max(8, Math.min(x, vw - tipW - 8));
      const clampY = y => Math.max(8, Math.min(y, vh - tipH - 8));

      const baseXs = [
        anchorCx - tipW / 2,
        ar.left,
        ar.right - tipW,
        clampX(anchorCx - tipW / 2),
        clampX(ar.left),
        clampX(ar.right - tipW),
      ];
      if (panelRect && panelRect.width > 0) {
        baseXs.push(panelRect.left + 8, panelRect.right - tipW - 8);
      }

      const belowYs = [Math.ceil(ar.bottom + gap), Math.ceil(ar.bottom + 2)];
      if (lr && lr.bottom > ar.bottom) belowYs.push(Math.ceil(lr.bottom + gap), Math.ceil(lr.bottom + 2));
      for (const obs of obstacles) {
        if (obs.top > ar.bottom + 2 && obs.top - 1 - tipH >= ar.bottom + 1.5 && obs.top - 1 - tipH <= ar.bottom + 28) {
          belowYs.push(Math.floor(obs.top - 1 - tipH));
        }
        if (obs.bottom >= ar.bottom - 2 && obs.bottom + 1 <= ar.bottom + 28) {
          belowYs.push(Math.ceil(obs.bottom + 1));
        }
      }
      for (const y of belowYs) {
        for (const x of baseXs) pushCand('below', x, y, 0);
        for (const obs of obstacles) {
          if (obs.bottom < y - 2 || obs.top > y + tipH + 2) continue;
          pushCand('below', Math.floor(obs.left - gap - tipW), y, 0);
          pushCand('below', Math.ceil(obs.right + gap), y, 0);
        }
      }

      const aboveYs = [Math.floor(ar.top - gap - tipH), Math.floor(ar.top - 2 - tipH)];
      if (lr && lr.top < ar.top) {
        aboveYs.push(Math.floor(lr.top - gap - tipH));
        aboveYs.push(Math.floor(lr.top - 4 - tipH));
        aboveYs.push(Math.floor(lr.top - 2 - tipH));
      }
      for (const obs of obstacles) {
        if (obs.bottom < ar.top - 2 && obs.bottom + 1 + tipH <= ar.top - 1.5 && ar.top - (obs.bottom + 1 + tipH) <= 28) {
          aboveYs.push(Math.ceil(obs.bottom + 1));
        }
        if (obs.top <= ar.top + 2 && ar.top - (obs.top - 1) <= 28) {
          aboveYs.push(Math.floor(obs.top - 1 - tipH));
        }
      }
      for (const y of aboveYs) {
        for (const x of baseXs) pushCand('above', x, y, 3);
        for (const obs of obstacles) {
          if (obs.bottom < y - 2 || obs.top > y + tipH + 2) continue;
          pushCand('above', Math.floor(obs.left - gap - tipW), y, 3);
          pushCand('above', Math.ceil(obs.right + gap), y, 3);
        }
      }

      const baseYs = [
        anchorCy - tipH / 2,
        ar.top,
        ar.bottom - tipH,
        clampY(anchorCy - tipH / 2),
        clampY(ar.top),
        clampY(ar.bottom - tipH),
      ];

      const rightXs = [Math.ceil(ar.right + gap)];
      if (lr && lr.right > ar.right) rightXs.push(Math.ceil(lr.right + gap));
      for (const x of rightXs) {
        for (const y of baseYs) pushCand('right', x, y, 12);
        for (const obs of obstacles) {
          if (obs.right < x - 2 || obs.left > x + tipW + 2) continue;
          pushCand('right', x, Math.floor(obs.top - gap - tipH), 12);
          pushCand('right', x, Math.ceil(obs.bottom + gap), 12);
        }
      }

      const leftXs = [Math.floor(ar.left - gap - tipW)];
      if (lr && lr.left < ar.left) leftXs.push(Math.floor(lr.left - gap - tipW));
      for (const x of leftXs) {
        for (const y of baseYs) pushCand('left', x, y, 12);
        for (const obs of obstacles) {
          if (obs.right < x - 2 || obs.left > x + tipW + 2) continue;
          pushCand('left', x, Math.floor(obs.top - gap - tipH), 12);
          pushCand('left', x, Math.ceil(obs.bottom + gap), 12);
        }
      }

      let best = null;
      for (const cand of rawCands) {
        const box = {
          left: cand.left,
          top: cand.top,
          right: cand.left + tipW,
          bottom: cand.top + tipH,
        };
        if (box.left < 2 || box.top < 2 || box.right > vw - 2 || box.bottom > vh - 2) continue;
        if (rectOverlapArea(box, anchorPad) > 0) continue;
        if (labelPad && rectOverlapArea(box, labelPad) > 0) continue;

        const dx = box.right < ar.left ? (ar.left - box.right) : (box.left > ar.right ? (box.left - ar.right) : 0);
        const dy = box.bottom < ar.top ? (ar.top - box.bottom) : (box.top > ar.bottom ? (box.top - ar.bottom) : 0);
        if (dx > 28 || dy > 28) continue;

        let penalty = 0;
        for (const obs of obstacles) {
          const area = rectOverlapArea(box, expandRect(obs, 0.5));
          if (area > 0) penalty += area * obs.weight;
        }
        const boxCx = box.left + tipW / 2;
        const boxCy = box.top + tipH / 2;
        const centerDrift = (cand.dir === 'below' || cand.dir === 'above')
          ? Math.abs(boxCx - anchorCx)
          : Math.abs(boxCy - anchorCy);
        const panelSpill = panelRect && panelRect.width > 0
          ? Math.max(0, panelRect.left - box.left) + Math.max(0, box.right - panelRect.right)
          : 0;
        const distScore = Math.hypot(dx, dy) + centerDrift * 0.12 + panelSpill * 0.25 + cand.dirBias;
        const scored = { ...cand, maxW, penalty, distScore };
        if (
          !best ||
          scored.penalty < best.penalty - 1e-6 ||
          (Math.abs(scored.penalty - best.penalty) <= 1e-6 && scored.distScore < best.distScore)
        ) {
          best = scored;
        }
      }
      return best;
    }

    const widthCandidates = [
      'min(22rem, calc(100vw - 16px))',
      'min(18.5rem, calc(100vw - 16px))',
      'min(15.5rem, calc(100vw - 16px))',
      'min(13rem, calc(100vw - 16px))',
      'min(10.5rem, calc(100vw - 16px))',
    ];
    let chosen = null;
    for (const maxW of widthCandidates) {
      const candidate = solveForMaxWidth(maxW);
      if (candidate) {
        if (
          !chosen ||
          candidate.penalty < chosen.penalty - 1e-6 ||
          (Math.abs(candidate.penalty - chosen.penalty) <= 1e-6 && candidate.distScore < chosen.distScore)
        ) {
          chosen = candidate;
        }
        if (chosen.penalty === 0) break;
      }
    }

    if (!chosen) {
      setDynamicRule('help-tip-pos', '#fb-help-tip.is-open', 'position: fixed; inset: auto; margin: 0; left: 8px; top: 8px;');
      const tr = tip.getBoundingClientRect();
      const tw = tr.width || 220;
      const th = tr.height || 48;
      const fallbackLeft = Math.max(8, Math.min(Math.round(anchorCx - tw / 2), Math.round(vw - tw - 8)));
      const guardB = lr ? Math.max(ar.bottom, lr.bottom) : ar.bottom;
      const guardT = lr ? Math.min(ar.top, lr.top) : ar.top;
      const fallbackTop = (vh - guardB - gap - 8 >= th || vh - guardB >= guardT)
        ? Math.round(guardB + gap)
        : Math.max(8, Math.round(guardT - gap - th));
      chosen = { dir: 'below', left: fallbackLeft, top: fallbackTop, maxW: '' };
    }

    tip.dataset.placement = chosen.dir;
    const finalDecls = [
      'position: fixed;',
      'inset: auto;',
      'margin: 0;',
      `left: ${chosen.left}px;`,
      `top: ${chosen.top}px;`,
    ];
    if (chosen.maxW) finalDecls.push(`max-width: ${chosen.maxW};`);
    setDynamicRule('help-tip-pos', '#fb-help-tip.is-open', finalDecls.join(' '));
  }

  function showHelpTip(anchor, { pinned = false } = {}) {
    if (!anchor || !hasDoc) return;
    const text = anchor.dataset?.fbHint || '';
    if (!text) {
      hideHelpTip();
      return;
    }
    clearHelpTimers();
    const tip = ensureHelpTip();
    if (!tip) return;
    if (helpActiveAnchor && helpActiveAnchor !== anchor) {
      if (helpActiveAnchor.classList?.contains?.('fb-help-btn')) {
        helpActiveAnchor.setAttribute('aria-expanded', 'false');
      }
      if (helpPrevDescribedBy) helpActiveAnchor.setAttribute('aria-describedby', helpPrevDescribedBy);
      else helpActiveAnchor.removeAttribute?.('aria-describedby');
    }
    if (helpActiveAnchor !== anchor) {
      helpPrevDescribedBy = anchor.getAttribute?.('aria-describedby') || '';
    }
    helpActiveAnchor = anchor;
    helpClickPinned = Boolean(pinned);
    if (anchor.classList?.contains?.('fb-help-btn')) {
      anchor.setAttribute('aria-expanded', 'true');
    }
    const nextDesc = helpPrevDescribedBy
      ? (helpPrevDescribedBy.split(/\s+/).includes('fb-help-tip') ? helpPrevDescribedBy : `${helpPrevDescribedBy} fb-help-tip`)
      : 'fb-help-tip';
    anchor.setAttribute?.('aria-describedby', nextDesc);

    tip.textContent = text;
    tip.hidden = false;
    tip.classList.add('is-open');
    if (typeof tip.showPopover === 'function') {
      try { tip.showPopover(); } catch {}
    }
    positionHelpTip(anchor, tip);
  }

  let suppressHelpFocusShow = false;

  function bindGlobalHelpListeners() {
    if (helpDocBound || !hasDoc || typeof document.addEventListener !== 'function') return;
    helpDocBound = true;
    document.addEventListener('keydown', event => {
      if (event.key !== 'Escape' || !helpActiveAnchor) return;
      event.preventDefault();
      event.stopPropagation();
      const target = helpActiveAnchor;
      const focusWasInsideTip = Boolean(
        helpTipEl &&
        document.activeElement &&
        typeof helpTipEl.contains === 'function' &&
        helpTipEl.contains(document.activeElement)
      );
      hideHelpTip();
      if (focusWasInsideTip && typeof target.focus === 'function') {
        suppressHelpFocusShow = true;
        try {
          target.focus({ preventScroll: true });
        } finally {
          suppressHelpFocusShow = false;
        }
      }
    }, true);
    document.addEventListener('pointerdown', event => {
      if (!helpActiveAnchor) return;
      if (helpActiveAnchor.contains?.(event.target) || helpTipEl?.contains?.(event.target)) return;
      hideHelpTip();
    }, true);
    if (hasWin && typeof window.addEventListener === 'function') {
      const onMove = () => {
        if (!helpActiveAnchor || !helpTipEl || typeof helpActiveAnchor.getBoundingClientRect !== 'function') return;
        const r = helpActiveAnchor.getBoundingClientRect();
        const vh = window.innerHeight || 768;
        if (r.bottom < 0 || r.top > vh) {
          hideHelpTip();
          return;
        }
        positionHelpTip(helpActiveAnchor, helpTipEl);
      };
      window.addEventListener('resize', onMove);
      window.addEventListener('scroll', onMove, true);
    }
  }

  function initHelpTips(root = document) {
    if (!hasDoc || typeof root.querySelectorAll !== 'function') return;
    bindGlobalHelpListeners();
    for (const el of root.querySelectorAll('[data-fb-hint]')) {
      if (el.dataset.fbHintBound === 'true') continue;
      el.dataset.fbHintBound = 'true';
      const isHelpBtn = Boolean(el.classList?.contains?.('fb-help-btn'));
      if (isHelpBtn) {
        el.setAttribute('aria-expanded', 'false');
        el.setAttribute('aria-controls', 'fb-help-tip');
      }
      el.addEventListener('pointerenter', () => {
        if (helpHideTimer) {
          clearTimeout(helpHideTimer);
          helpHideTimer = null;
        }
        if (helpActiveAnchor === el) return;
        if (helpShowTimer) clearTimeout(helpShowTimer);
        helpShowTimer = setTimeout(() => showHelpTip(el, { pinned: false }), readTipDelay());
      });
      el.addEventListener('pointerleave', () => {
        if (helpShowTimer) {
          clearTimeout(helpShowTimer);
          helpShowTimer = null;
        }
        if (helpActiveAnchor === el && !helpClickPinned) scheduleHelpHide();
      });
      el.addEventListener('focusin', () => {
        if (suppressHelpFocusShow) return;
        let visibleFocus = true;
        if (typeof el.matches === 'function') {
          try { visibleFocus = el.matches(':focus-visible'); } catch { visibleFocus = true; }
        }
        if (visibleFocus && !(helpActiveAnchor === el && helpClickPinned)) {
          showHelpTip(el, { pinned: false });
        }
      });
      el.addEventListener('focusout', () => {
        if (helpActiveAnchor === el) hideHelpTip();
      });
      if (isHelpBtn) {
        el.addEventListener('click', () => {
          if (helpActiveAnchor === el && helpClickPinned) hideHelpTip();
          else showHelpTip(el, { pinned: true });
        });
      } else {
        el.addEventListener('click', () => {
          if (helpActiveAnchor === el) hideHelpTip();
        });
        el.addEventListener('keydown', event => {
          if (event.key === 'Enter' || event.key === ' ' || event.key === 'ArrowDown' || event.key === 'ArrowUp') {
            if (helpActiveAnchor === el) hideHelpTip();
          }
        });
      }
    }
  }

  // --- ScrollPane (fb-scroll-pane: conditional scrim & stack overflow cues) ---
  const scrollPaneControllers = new WeakMap();

  function resolveScroller(pane) {
    if (!pane) return null;
    if (typeof pane.querySelector === 'function') {
      const explicit = pane.querySelector('[data-scroll-target]');
      if (explicit) return explicit;
    }
    if (pane.children && pane.children.length > 0) return pane.children[0];
    return null;
  }

  function computeScrollPaneFlags(pane) {
    if (!pane || !pane.dataset) return;
    const scroller = resolveScroller(pane);
    if (!scroller) {
      pane.dataset.moreAbove = 'false';
      pane.dataset.moreBelow = 'false';
      return;
    }
    const ch = Number(scroller.clientHeight || 0);
    const sh = Number(scroller.scrollHeight || 0);
    const st = Number(scroller.scrollTop || 0);
    if (ch <= 0 || sh <= ch + 1) {
      pane.dataset.moreAbove = 'false';
      pane.dataset.moreBelow = 'false';
    } else {
      pane.dataset.moreAbove = String(st > 1);
      pane.dataset.moreBelow = String(st + ch < sh - 1);
    }
  }

  function syncScrollPanes(root = document) {
    if (!hasDoc) return;
    if (root && root.dataset?.overflowCue !== undefined) {
      computeScrollPaneFlags(root);
      return;
    }
    if (!root || typeof root.querySelectorAll !== 'function') return;
    for (const pane of root.querySelectorAll('[data-overflow-cue]')) {
      computeScrollPaneFlags(pane);
    }
  }

  function initScrollPanes(root = document) {
    if (!hasDoc || !root || typeof root.querySelectorAll !== 'function') return [];
    const ctrls = [];
    for (const pane of root.querySelectorAll('[data-overflow-cue]')) {
      if (scrollPaneControllers.has(pane)) {
        const existing = scrollPaneControllers.get(pane);
        existing.sync();
        ctrls.push(existing);
        continue;
      }
      const sync = () => computeScrollPaneFlags(pane);
      const syncDeferred = () => {
        sync();
        if (typeof requestAnimationFrame === 'function') requestAnimationFrame(sync);
      };
      const scroller = resolveScroller(pane);
      if (scroller && typeof scroller.addEventListener === 'function') {
        scroller.addEventListener('scroll', sync, { passive: true });
      }
      if (typeof ResizeObserver === 'function') {
        const ro = new ResizeObserver(sync);
        ro.observe(pane);
        if (scroller) ro.observe(scroller);
      }
      if (typeof MutationObserver === 'function') {
        const mo = new MutationObserver(syncDeferred);
        mo.observe(scroller || pane, { childList: true, subtree: true, attributes: true, characterData: true });
      }
      syncDeferred();
      const ctrl = { pane, scroller, sync };
      scrollPaneControllers.set(pane, ctrl);
      ctrls.push(ctrl);
    }
    return ctrls;
  }

  // --- Geometric Arrival Cue & Off-Screen Reveal Honesty (Laws E2a & E2b, D-22 pure) ---
  const arrivalTimers = new WeakMap();
  let revealPillEl = null;
  let revealActiveTarget = null;
  let revealActiveOpts = null;
  let revealObserver = null;
  let revealScrollBound = false;
  let revealDocEscBound = false;

  function prefersReducedMotion() {
    if (!hasWin || typeof window.matchMedia !== 'function') return false;
    try { return Boolean(window.matchMedia('(prefers-reduced-motion: reduce)').matches); } catch { return false; }
  }

  function triggerArrival(el) {
    if (!el || !el.classList) return;
    const prevTimer = arrivalTimers.get(el);
    if (prevTimer) {
      clearTimeout(prevTimer);
      arrivalTimers.delete(el);
    }
    el.classList.remove('fb-arriving');
    if (prefersReducedMotion()) return;
    // Force layout flush so consecutive arrivals replay cleanly
    if (typeof el.offsetWidth === 'number') void el.offsetWidth;
    el.classList.add('fb-arriving');
    const cleanup = () => {
      el.classList.remove('fb-arriving');
      const t = arrivalTimers.get(el);
      if (t) {
        clearTimeout(t);
        arrivalTimers.delete(el);
      }
    };
    if (typeof el.addEventListener === 'function') {
      el.addEventListener('animationend', cleanup, { once: true });
    }
    arrivalTimers.set(el, setTimeout(cleanup, 260));
  }

  function assessTargetVisibility(el) {
    if (!el || typeof el.getBoundingClientRect !== 'function') {
      return { visible: true, direction: 'in-view', rect: null };
    }
    const r = el.getBoundingClientRect();
    if (r.width <= 0 && r.height <= 0) {
      return { visible: false, direction: 'down', rect: r };
    }
    const vw = hasWin ? (window.innerWidth || 1024) : 1024;
    const vh = hasWin ? (window.innerHeight || 768) : 768;
    let topInset = 0;
    if (hasDoc) {
      for (const strip of resolveStickyTopElements(document)) {
        if (strip && !(typeof strip.contains === 'function' && strip.contains(el)) && typeof strip.getBoundingClientRect === 'function') {
          const cs = typeof getComputedStyle === 'function' ? getComputedStyle(strip) : null;
          if (!cs || cs.position === 'sticky' || cs.position === 'fixed') {
            const sr = strip.getBoundingClientRect();
            if (sr.bottom > 0 && sr.bottom < vh * 0.4) topInset = Math.max(topInset, sr.bottom);
          }
        }
      }
    }
    const clipped = clippedVisibleRect(el);
    if (!clipped) {
      return { visible: false, direction: r.bottom <= topInset + 4 ? 'up' : 'down', rect: r };
    }
    const visTop = Math.max(clipped.top, topInset);
    const visBottom = Math.min(clipped.bottom, vh);
    const visLeft = Math.max(clipped.left, 0);
    const visRight = Math.min(clipped.right, vw);
    const visH = Math.max(0, visBottom - visTop);
    const visW = Math.max(0, visRight - visLeft);
    const minNeededH = Math.min(Math.max(24, r.height * 0.5), 56);
    const comfortable = visW >= Math.min(24, r.width * 0.5) && visH >= minNeededH;
    if (comfortable) return { visible: true, direction: 'in-view', rect: r };
    const direction = (r.top < topInset + 4 || clipped.top < topInset + 4) ? 'up' : 'down';
    return { visible: false, direction, rect: r };
  }

  function hideRevealPill() {
    if (revealObserver) {
      try { revealObserver.disconnect(); } catch {}
      revealObserver = null;
    }
    revealActiveTarget = null;
    revealActiveOpts = null;
    if (revealPillEl) {
      if (typeof revealPillEl.hidePopover === 'function') {
        try { revealPillEl.hidePopover(); } catch {}
      }
      revealPillEl.classList.remove('is-open', 'fb-arriving');
      revealPillEl.hidden = true;
    }
  }

  function onRevealScrollCheck() {
    if (!revealActiveTarget || !revealPillEl || revealPillEl.hidden) return;
    const vis = assessTargetVisibility(revealActiveTarget);
    if (vis.visible) hideRevealPill();
    else if (revealPillEl.dataset.direction !== vis.direction) {
      revealPillEl.dataset.direction = vis.direction;
      const lbl = revealActiveOpts?.label || revealActiveTarget.getAttribute?.('aria-label') || 'Section';
      revealPillEl.textContent = `${vis.direction === 'up' ? '↑' : '↓'} Opened: ${lbl}`;
    }
  }

  function ensureRevealPill() {
    if (!hasDoc) return null;
    if (!revealPillEl || !revealPillEl.isConnected) {
      revealPillEl = typeof document.getElementById === 'function' ? document.getElementById('fb-reveal-pill') : null;
      if (!revealPillEl) {
        revealPillEl = document.createElement('button');
        revealPillEl.id = 'fb-reveal-pill';
        revealPillEl.type = 'button';
        revealPillEl.className = 'fb-reveal-pill';
        revealPillEl.setAttribute('popover', 'manual');
        revealPillEl.hidden = true;
        if (document.body && typeof document.body.append === 'function') {
          document.body.append(revealPillEl);
        }
      }
    }
    if (revealPillEl && revealPillEl.dataset.fbRevealBound !== 'true') {
      revealPillEl.dataset.fbRevealBound = 'true';
      revealPillEl.addEventListener('click', () => {
        const target = revealActiveTarget;
        const savedOpts = revealActiveOpts || {};
        hideRevealPill();
        if (target) revealTarget(target, { ...savedOpts, mode: 'scroll' });
      });
    }
    if (!revealScrollBound && hasWin && typeof window.addEventListener === 'function') {
      revealScrollBound = true;
      window.addEventListener('scroll', onRevealScrollCheck, true);
      window.addEventListener('resize', onRevealScrollCheck);
    }
    if (!revealDocEscBound && hasDoc && typeof document.addEventListener === 'function') {
      revealDocEscBound = true;
      document.addEventListener('keydown', event => {
        if (event.key === 'Escape' && revealPillEl && !revealPillEl.hidden) {
          hideRevealPill();
        }
      });
    }
    return revealPillEl;
  }

  function revealTarget(targetOrId, opts = {}) {
    if (!hasDoc) return { visible: false, mode: opts.mode || 'scroll', direction: 'in-view' };
    const el = typeof targetOrId === 'string'
      ? (typeof document.getElementById === 'function' ? document.getElementById(targetOrId) : null)
      : targetOrId;
    if (!el) return { visible: false, mode: opts.mode || 'scroll', direction: 'in-view' };

    const mode = opts.mode === 'indicator' ? 'indicator' : 'scroll';
    const label = opts.label || el.getAttribute?.('aria-label') || 'Section';
    const vis = assessTargetVisibility(el);

    if (mode === 'indicator' && !vis.visible) {
      const pill = ensureRevealPill();
      if (pill) {
        if (revealObserver) {
          try { revealObserver.disconnect(); } catch {}
          revealObserver = null;
        }
        revealActiveTarget = el;
        revealActiveOpts = { ...opts, label };
        const arrow = vis.direction === 'up' ? '↑' : '↓';
        pill.dataset.direction = vis.direction;
        pill.textContent = `${arrow} Opened: ${label}`;
        pill.setAttribute('aria-label', `Scroll to ${label}`);
        pill.hidden = false;
        pill.classList.add('is-open');
        if (typeof pill.showPopover === 'function') {
          try { pill.showPopover(); } catch {}
        }
        triggerArrival(pill);
        if (typeof IntersectionObserver === 'function') {
          try {
            revealObserver = new IntersectionObserver(entries => {
              for (const entry of entries) {
                if (entry.target === el && entry.isIntersecting && entry.intersectionRatio >= 0.25) {
                  hideRevealPill();
                  break;
                }
              }
            }, { threshold: [0.25] });
            revealObserver.observe(el);
          } catch {}
        }
      }
      if (opts.announceText) announce(opts.announceText, 'polite');
      return { visible: false, mode: 'indicator', direction: vis.direction, pill };
    }

    if (revealActiveTarget === el) hideRevealPill();
    if (!vis.visible && typeof el.scrollIntoView === 'function') {
      try {
        el.scrollIntoView({
          behavior: prefersReducedMotion() ? 'auto' : 'smooth',
          block: opts.block || 'nearest',
          inline: 'nearest',
        });
      } catch {
        el.scrollIntoView();
      }
    }
    triggerArrival(el);
    if (opts.focus && typeof el.focus === 'function') {
      try { el.focus({ preventScroll: true }); } catch { el.focus(); }
    }
    if (opts.announceText) announce(opts.announceText, 'polite');
    return { visible: true, mode, direction: vis.direction };
  }

  // --- Viewport-Fitted Exclusive Accordion (Laws E3a & E5a) ---
  function accordionItems(accordionEl) {
    if (!accordionEl || typeof accordionEl.querySelectorAll !== 'function') return [];
    const items = [];
    const triggers = accordionEl.querySelectorAll('.fb-accordion-trigger');
    for (const trigger of triggers) {
      if (typeof trigger.closest === 'function') {
        const owner = trigger.closest('[data-fb-accordion], .fb-accordion');
        if (owner && owner !== accordionEl) continue;
      }
      const item = typeof trigger.closest === 'function'
        ? trigger.closest('.fb-accordion-item')
        : trigger.parentNode;
      const panelId = trigger.getAttribute?.('aria-controls') || '';
      let panel = panelId && hasDoc && typeof document.getElementById === 'function'
        ? document.getElementById(panelId)
        : null;
      if (!panel && item && typeof item.querySelector === 'function') {
        panel = item.querySelector('.fb-accordion-scroll') || item.querySelector('.fb-accordion-body');
      }
      items.push({ trigger, item, panel });
    }
    return items;
  }

  function setAccordionOpen(accordionEl, triggerOrPanelId, open, opts = {}) {
    if (!hasDoc) return null;
    let targetEl = typeof triggerOrPanelId === 'string'
      ? (typeof document.getElementById === 'function' ? document.getElementById(triggerOrPanelId) : null)
      : triggerOrPanelId;
    let acc = accordionEl;
    if (!acc && targetEl && typeof targetEl.closest === 'function') {
      acc = targetEl.closest('[data-fb-accordion], .fb-accordion');
    }
    if (!acc) return null;

    const entries = accordionItems(acc);
    let match = null;
    for (const entry of entries) {
      if (
        entry.trigger === targetEl ||
        entry.panel === targetEl ||
        entry.item === targetEl ||
        (typeof triggerOrPanelId === 'string' && (entry.trigger.id === triggerOrPanelId || entry.panel?.id === triggerOrPanelId))
      ) {
        match = entry;
        break;
      }
      if (targetEl && entry.panel && typeof entry.panel.contains === 'function' && entry.panel.contains(targetEl)) {
        match = entry;
        break;
      }
    }
    if (!match) return null;

    const wasOpen = match.trigger.getAttribute?.('aria-expanded') === 'true' && !(match.panel && match.panel.hidden);
    const next = open === undefined ? !wasOpen : Boolean(open);
    const isExclusive = opts.exclusive !== undefined
      ? Boolean(opts.exclusive)
      : acc.dataset?.exclusive !== 'false';

    if (next && isExclusive) {
      for (const other of entries) {
        if (other === match) continue;
        other.trigger.setAttribute?.('aria-expanded', 'false');
        if (other.item?.dataset) other.item.dataset.open = 'false';
        if (other.panel) {
          other.panel.hidden = true;
          other.panel.classList?.remove?.('fb-arriving');
        }
      }
    }

    const focusWasInside = !next &&
      match.panel &&
      document.activeElement &&
      typeof match.panel.contains === 'function' &&
      match.panel.contains(document.activeElement);

    match.trigger.setAttribute?.('aria-expanded', String(next));
    if (match.item?.dataset) match.item.dataset.open = String(next);
    if (match.panel) {
      match.panel.hidden = !next;
      if (next) {
        if (opts.animate !== false && !wasOpen) triggerArrival(match.panel);
      } else {
        match.panel.classList?.remove?.('fb-arriving');
      }
    }

    if (focusWasInside && opts.restoreFocus !== false && typeof match.trigger.focus === 'function') {
      match.trigger.focus();
    }

    if (opts.syncScroll !== false) {
      syncScrollPanes(acc);
      if (typeof requestAnimationFrame === 'function') {
        requestAnimationFrame(() => syncScrollPanes(acc));
      }
    }

    if (!opts.silent && typeof CustomEvent === 'function' && typeof acc.dispatchEvent === 'function') {
      try {
        acc.dispatchEvent(new CustomEvent('fb-accordion-change', {
          bubbles: true,
          detail: { trigger: match.trigger, panel: match.panel, item: match.item, open: next },
        }));
      } catch {}
    }

    return { trigger: match.trigger, panel: match.panel, item: match.item, open: next };
  }

  function initAccordions(root = document) {
    if (!hasDoc || !root || typeof root.querySelectorAll !== 'function') return [];
    const seen = new Set();
    const list = [];
    for (const el of root.querySelectorAll('[data-fb-accordion]')) {
      if (!seen.has(el)) { seen.add(el); list.push(el); }
    }
    for (const el of root.querySelectorAll('.fb-accordion')) {
      if (!seen.has(el)) { seen.add(el); list.push(el); }
    }
    for (const acc of list) {
      if (acc.dataset?.fbAccordionBound === 'true') continue;
      if (acc.dataset) acc.dataset.fbAccordionBound = 'true';
      const isExclusive = acc.dataset?.exclusive !== 'false';
      const entries = accordionItems(acc);
      let openedCount = 0;
      for (const entry of entries) {
        const wantsOpen =
          entry.trigger.getAttribute?.('aria-expanded') === 'true' ||
          entry.item?.dataset?.open === 'true' ||
          (entry.panel && !entry.panel.hidden && entry.trigger.getAttribute?.('aria-expanded') !== 'false');
        const shouldOpen = wantsOpen && (!isExclusive || openedCount === 0);
        if (shouldOpen) openedCount++;
        entry.trigger.setAttribute?.('aria-expanded', String(shouldOpen));
        if (entry.item?.dataset) entry.item.dataset.open = String(shouldOpen);
        if (entry.panel) entry.panel.hidden = !shouldOpen;

        entry.trigger.addEventListener('click', () => {
          if (entry.trigger.disabled || entry.trigger.getAttribute?.('aria-disabled') === 'true') return;
          const curOpen = entry.trigger.getAttribute?.('aria-expanded') === 'true';
          setAccordionOpen(acc, entry.trigger, !curOpen);
        });

        entry.trigger.addEventListener('keydown', event => {
          const { key, altKey, ctrlKey, metaKey } = event;
          if (altKey || ctrlKey || metaKey) return;
          if (key !== 'ArrowDown' && key !== 'ArrowUp' && key !== 'Home' && key !== 'End') return;
          const activeTriggers = accordionItems(acc)
            .map(e => e.trigger)
            .filter(t => !t.hidden && !t.disabled && t.getAttribute?.('aria-disabled') !== 'true');
          if (!activeTriggers.length) return;
          const idx = activeTriggers.indexOf(entry.trigger);
          if (idx < 0) return;
          event.preventDefault();
          let nextIdx = idx;
          if (key === 'ArrowDown') nextIdx = (idx + 1) % activeTriggers.length;
          else if (key === 'ArrowUp') nextIdx = (idx - 1 + activeTriggers.length) % activeTriggers.length;
          else if (key === 'Home') nextIdx = 0;
          else if (key === 'End') nextIdx = activeTriggers.length - 1;
          activeTriggers[nextIdx]?.focus?.();
        });
      }
      syncScrollPanes(acc);
    }
    return list;
  }

  // --- Compact Anchored Top-Layer Popover Card (Law E4a: .fb-popover-card) ---
  const openPopovers = new Map();
  const popoverBindings = new WeakMap();
  let popoverAutoId = 1;
  let popoverGlobalBound = false;

  function ensurePopoverId(panelEl) {
    if (!panelEl.id) panelEl.id = `fb-popover-${popoverAutoId++}`;
    if (!panelEl.getAttribute?.('popover')) panelEl.setAttribute?.('popover', 'manual');
    return panelEl.id;
  }

  function positionAnchoredPopover(triggerEl, panelEl, opts = {}) {
    if (!hasWin || !triggerEl || !panelEl) return;
    if (typeof triggerEl.getBoundingClientRect !== 'function' || typeof panelEl.getBoundingClientRect !== 'function') return;
    const pid = ensurePopoverId(panelEl);
    const sel = `#${cssEscape(pid)}.is-open`;
    const tr = triggerEl.getBoundingClientRect();
    const vw = window.innerWidth || 1024;
    const vh = window.innerHeight || 768;
    const rootStyle = typeof getComputedStyle === 'function' ? getComputedStyle(document.documentElement) : null;
    const rawGap = parseFloat(rootStyle?.getPropertyValue('--feel-menu-gap')) || 6;
    const gap = Math.max(6, rawGap);
    const maxViewportH = Math.max(120, Math.floor(Math.min(vh * 0.72, vh - 24)));

    // Measurement pass
    setDynamicRule(`popover-${pid}`, sel, [
      'position: fixed;',
      'inset: auto;',
      'margin: 0;',
      'left: 8px;',
      'top: 8px;',
      `max-height: ${maxViewportH}px;`,
    ].join(' '));

    const pr = panelEl.getBoundingClientRect();
    const panelW = Math.min(Math.ceil(pr.width || 360), Math.max(180, vw - 16));
    const naturalH = Math.min(Math.ceil((panelEl.scrollHeight || pr.height || 160) + 2), maxViewportH);

    let desiredLeft = tr.left;
    if (opts.align === 'end') {
      desiredLeft = tr.right - panelW;
    } else if (opts.align === 'center') {
      desiredLeft = tr.left + tr.width / 2 - panelW / 2;
    } else if (tr.left + panelW > vw - 8) {
      desiredLeft = tr.right - panelW;
    }
    const left = Math.max(8, Math.min(Math.round(desiredLeft), Math.round(vw - panelW - 8)));

    const availBelow = Math.max(0, vh - tr.bottom - gap - 8);
    const availAbove = Math.max(0, tr.top - gap - 8);
    const flipUp = availBelow < Math.min(naturalH, 180) && availAbove > availBelow;
    let top;
    let maxH;
    if (flipUp) {
      maxH = Math.max(120, Math.floor(Math.min(maxViewportH, availAbove)));
      const actualH = Math.min(naturalH, maxH);
      top = Math.max(8, Math.round(tr.top - gap - actualH));
      panelEl.dataset.placement = 'top';
    } else {
      top = Math.round(tr.bottom + gap);
      maxH = Math.max(120, Math.floor(Math.min(maxViewportH, availBelow)));
      panelEl.dataset.placement = 'bottom';
    }

    setDynamicRule(`popover-${pid}`, sel, [
      'position: fixed;',
      'inset: auto;',
      'margin: 0;',
      `left: ${left}px;`,
      `top: ${top}px;`,
      `max-height: ${maxH}px;`,
    ].join(' '));
  }

  function bindGlobalPopoverListeners() {
    if (popoverGlobalBound || !hasDoc || typeof document.addEventListener !== 'function') return;
    popoverGlobalBound = true;
    // Bubble phase so inner #fb-help-tip (capture) and fb-select (trigger bubble) dismiss first
    document.addEventListener('keydown', event => {
      if (event.key !== 'Escape' || openPopovers.size === 0) return;
      const entries = [...openPopovers.values()];
      const topRec = entries[entries.length - 1];
      if (!topRec) return;
      event.preventDefault();
      event.stopPropagation();
      closeAnchoredPopover(topRec.panelEl, { restoreFocus: true });
    });
    document.addEventListener('pointerdown', event => {
      if (openPopovers.size === 0) return;
      for (const rec of [...openPopovers.values()]) {
        const insidePanel = typeof rec.panelEl.contains === 'function' && rec.panelEl.contains(event.target);
        const insideTrigger = rec.triggerEl && typeof rec.triggerEl.contains === 'function' && rec.triggerEl.contains(event.target);
        const insideChildHelpTip = Boolean(
          helpTipEl &&
          typeof helpTipEl.contains === 'function' &&
          helpTipEl.contains(event.target) &&
          helpActiveAnchor &&
          typeof rec.panelEl.contains === 'function' &&
          rec.panelEl.contains(helpActiveAnchor)
        );
        if (insidePanel || insideTrigger || insideChildHelpTip) continue;
        const allowOutside = typeof rec.opts?.dismissOnOutsideClick === 'function'
          ? rec.opts.dismissOnOutsideClick(rec, event) !== false
          : rec.opts?.dismissOnOutsideClick !== false;
        if (!allowOutside) continue;
        closeAnchoredPopover(rec.panelEl, { restoreFocus: false });
      }
    }, true);
    if (hasWin && typeof window.addEventListener === 'function') {
      const onMove = () => {
        if (openPopovers.size === 0) return;
        const vh = window.innerHeight || 768;
        for (const rec of [...openPopovers.values()]) {
          const anchor = rec.anchorEl || rec.triggerEl;
          if (!anchor || typeof anchor.getBoundingClientRect !== 'function') continue;
          const r = anchor.getBoundingClientRect();
          if (r.bottom < 0 || r.top > vh) {
            closeAnchoredPopover(rec.panelEl, { restoreFocus: false });
            continue;
          }
          positionAnchoredPopover(anchor, rec.panelEl, rec.opts);
        }
      };
      window.addEventListener('resize', onMove);
      window.addEventListener('scroll', onMove, true);
    }
  }

  function closeAllAnchoredPopovers(exceptPanel = null, opts = {}) {
    for (const [panelEl] of [...openPopovers.entries()]) {
      if (panelEl !== exceptPanel) {
        closeAnchoredPopover(panelEl, { restoreFocus: false, ...opts });
      }
    }
  }

  function openAnchoredPopover(triggerEl, panelEl, opts = {}) {
    if (!hasDoc || !panelEl) return false;
    bindGlobalPopoverListeners();
    const pid = ensurePopoverId(panelEl);
    closeAllAnchoredPopovers(panelEl, { restoreFocus: false });
    closeAllSelects();
    hideHelpTip();

    const anchorEl = opts.anchorEl || triggerEl;
    panelEl.classList?.add?.('fb-popover-card', 'is-open');
    panelEl.hidden = false;
    if (typeof panelEl.showPopover === 'function') {
      try { panelEl.showPopover(); } catch {}
    }
    if (triggerEl) {
      triggerEl.setAttribute?.('aria-expanded', 'true');
      triggerEl.setAttribute?.('aria-controls', pid);
    }
    const rec = { triggerEl, anchorEl, panelEl, opts };
    openPopovers.set(panelEl, rec);
    positionAnchoredPopover(anchorEl, panelEl, opts);
    if (opts.animate !== false) triggerArrival(panelEl);
    syncScrollPanes(panelEl);
    if (typeof requestAnimationFrame === 'function') {
      requestAnimationFrame(() => {
        if (openPopovers.has(panelEl)) {
          positionAnchoredPopover(anchorEl, panelEl, opts);
          syncScrollPanes(panelEl);
        }
      });
    }
    if (typeof opts.onOpen === 'function') opts.onOpen(panelEl, triggerEl);
    return true;
  }

  function closeAnchoredPopover(panelEl, opts = {}) {
    if (!hasDoc || !panelEl) return false;
    const rec = openPopovers.get(panelEl);
    const triggerEl = opts.triggerEl || rec?.triggerEl || null;
    const focusWasInside = Boolean(
      document.activeElement &&
      typeof panelEl.contains === 'function' &&
      panelEl.contains(document.activeElement)
    );
    openPopovers.delete(panelEl);
    if (typeof panelEl.hidePopover === 'function') {
      try { panelEl.hidePopover(); } catch {}
    }
    panelEl.classList?.remove?.('is-open', 'fb-arriving');
    panelEl.hidden = true;
    if (panelEl.id) removeDynamicRule(`popover-${panelEl.id}`);
    if (triggerEl) triggerEl.setAttribute?.('aria-expanded', 'false');
    const shouldRestore = opts.restoreFocus === true || (opts.restoreFocus === undefined && focusWasInside);
    if (shouldRestore) {
      const customTarget = typeof rec?.opts?.restoreFocusTarget === 'function'
        ? rec.opts.restoreFocusTarget(panelEl, triggerEl)
        : (rec?.opts?.restoreFocusTarget || null);
      const focusDest = customTarget || triggerEl;
      if (focusDest && typeof focusDest.focus === 'function') {
        focusDest.focus();
      }
    }
    if (typeof rec?.opts?.onClose === 'function') rec.opts.onClose(panelEl, triggerEl);
    return true;
  }

  function bindAnchoredPopover(triggerEl, panelEl, opts = {}) {
    if (!hasDoc || !triggerEl || !panelEl) return null;
    if (popoverBindings.has(panelEl)) return popoverBindings.get(panelEl);
    const pid = ensurePopoverId(panelEl);
    panelEl.classList?.add?.('fb-popover-card');
    panelEl.hidden = true;
    triggerEl.setAttribute?.('aria-expanded', 'false');
    triggerEl.setAttribute?.('aria-controls', pid);

    const open = (overrideOpts = {}) => openAnchoredPopover(triggerEl, panelEl, { ...opts, ...overrideOpts });
    const close = (overrideOpts = {}) => closeAnchoredPopover(panelEl, { triggerEl, ...overrideOpts });
    const isOpen = () => openPopovers.has(panelEl);
    const toggle = () => (isOpen() ? close({ restoreFocus: true }) : open());
    const reposition = () => {
      if (isOpen()) positionAnchoredPopover(triggerEl, panelEl, opts);
    };

    triggerEl.addEventListener('click', () => {
      if (triggerEl.disabled || triggerEl.getAttribute?.('aria-disabled') === 'true') return;
      toggle();
    });

    if (typeof panelEl.querySelectorAll === 'function') {
      for (const closeBtn of panelEl.querySelectorAll('[data-popover-close]')) {
        closeBtn.addEventListener('click', () => close({ restoreFocus: true }));
      }
    }

    const ctrl = { trigger: triggerEl, panel: panelEl, open, close, toggle, reposition, isOpen };
    popoverBindings.set(panelEl, ctrl);
    return ctrl;
  }

  // --- Reload-Safe Tear-Off Pop-Out Pane Bridge (Law E6: BroadcastChannel + win.closed watchdog) ---
  function createPopoutBridge(options = {}) {
    const cfg = options && typeof options === 'object' ? options : {};
    const channelName = typeof cfg.channelName === 'string' && cfg.channelName.trim()
      ? cfg.channelName.trim()
      : 'fb-kit-popout-sync-v1';
    const epochGetter = typeof cfg.epochGetter === 'function' ? cfg.epochGetter : () => '';
    const surfaceMode = typeof cfg.surfaceMode === 'string' ? cfg.surfaceMode : '';
    const surfaceGroupOf = typeof cfg.surfaceGroupOf === 'function'
      ? cfg.surfaceGroupOf
      : (s => String(s || ''));
    const reloadDebounceMs = cfg.reloadDebounceMs !== undefined && Number.isFinite(Number(cfg.reloadDebounceMs))
      ? Math.max(0, Number(cfg.reloadDebounceMs))
      : 220;
    const watchdogIntervalMs = cfg.watchdogIntervalMs !== undefined && Number.isFinite(Number(cfg.watchdogIntervalMs))
      ? Math.max(20, Number(cfg.watchdogIntervalMs))
      : 500;
    const onSurfaceOpen = typeof cfg.onSurfaceOpen === 'function' ? cfg.onSurfaceOpen : null;
    const onSurfaceDock = typeof cfg.onSurfaceDock === 'function' ? cfg.onSurfaceDock : null;
    const onStateSync = typeof cfg.onStateSync === 'function' ? cfg.onStateSync : null;
    const onHello = typeof cfg.onHello === 'function' ? cfg.onHello : null;
    const onFocusRequest = typeof cfg.onFocusRequest === 'function' ? cfg.onFocusRequest : null;
    const onDockRequest = typeof cfg.onDockRequest === 'function' ? cfg.onDockRequest : null;
    const onPopupBlocked = typeof cfg.onPopupBlocked === 'function' ? cfg.onPopupBlocked : null;
    const autoBindLifecycle = cfg.autoBindLifecycle !== false;
    const closeWindowOnDock = cfg.closeWindowOnDock !== false;

    const senderId = 'fb-' + Math.random().toString(36).slice(2, 10) + '-' + Date.now().toString(36);
    let destroyed = false;
    let closedAnnounced = false;
    const poppedOut = new Set();
    const popoutWindows = new Map();
    const rawSurfaces = new Map();
    const closeTimers = new Map();
    let watchdogId = null;

    const ChannelCtor = typeof BroadcastChannel === 'function'
      ? BroadcastChannel
      : (typeof globalScope.BroadcastChannel === 'function' ? globalScope.BroadcastChannel : null);
    let channel = null;
    if (ChannelCtor) {
      try {
        channel = new ChannelCtor(channelName);
      } catch {
        channel = null;
      }
    }

    function readEpoch() {
      try {
        const val = epochGetter();
        return val === undefined || val === null ? '' : String(val);
      } catch {
        return '';
      }
    }

    function post(msg) {
      if (destroyed || !channel || !msg || typeof msg !== 'object') return false;
      try {
        channel.postMessage({
          ...msg,
          senderId,
          epoch: readEpoch(),
        });
        return true;
      } catch {
        return false;
      }
    }

    function clearCloseTimer(group) {
      const t = closeTimers.get(group);
      if (t !== undefined && t !== null) {
        if (typeof clearTimeout === 'function') clearTimeout(t);
        closeTimers.delete(group);
      }
    }

    function stopWatchdogIfIdle() {
      if (poppedOut.size > 0 && popoutWindows.size > 0) return;
      if (watchdogId !== null) {
        if (typeof clearInterval === 'function') clearInterval(watchdogId);
        watchdogId = null;
      }
    }

    function markDocked(group, meta = {}) {
      if (!group) return;
      clearCloseTimer(group);
      const wasPopped = poppedOut.has(group);
      poppedOut.delete(group);
      const win = popoutWindows.get(group);
      if (win && win.closed) popoutWindows.delete(group);
      const raw = meta.rawSurface || rawSurfaces.get(group) || group;
      rawSurfaces.delete(group);
      stopWatchdogIfIdle();
      if ((wasPopped || meta.forceCallback) && onSurfaceDock) {
        onSurfaceDock({
          surface: group,
          rawSurface: raw,
          reason: meta.reason || 'dock',
          senderId: meta.senderId !== undefined ? meta.senderId : senderId,
          epoch: meta.epoch !== undefined ? meta.epoch : readEpoch(),
        });
      }
    }

    function ensureWatchdog() {
      if (destroyed || surfaceMode || watchdogId !== null || typeof setInterval !== 'function') return;
      if (popoutWindows.size === 0) return;
      watchdogId = setInterval(() => {
        if (destroyed) {
          stopWatchdogIfIdle();
          return;
        }
        for (const [group, win] of [...popoutWindows.entries()]) {
          if (!poppedOut.has(group)) {
            popoutWindows.delete(group);
            continue;
          }
          if (win && win.closed) {
            popoutWindows.delete(group);
            markDocked(group, {
              rawSurface: rawSurfaces.get(group) || group,
              reason: 'watchdog-closed',
              senderId,
              epoch: readEpoch(),
            });
          }
        }
        stopWatchdogIfIdle();
      }, watchdogIntervalMs);
    }

    function markOpened(group, meta = {}) {
      if (!group) return;
      clearCloseTimer(group);
      poppedOut.add(group);
      const raw = meta.rawSurface || rawSurfaces.get(group) || group;
      rawSurfaces.set(group, raw);
      if (popoutWindows.has(group)) ensureWatchdog();
      if (onSurfaceOpen) {
        onSurfaceOpen({
          surface: group,
          rawSurface: raw,
          senderId: meta.senderId !== undefined ? meta.senderId : senderId,
          epoch: meta.epoch !== undefined ? meta.epoch : readEpoch(),
        });
      }
    }

    function onChannelMessage(event) {
      if (destroyed) return;
      const msg = event?.data;
      if (!msg || typeof msg !== 'object') return;
      if (msg.senderId === senderId) return;
      const localEpoch = readEpoch();
      const msgEpoch = msg.epoch === undefined || msg.epoch === null ? '' : String(msg.epoch);
      if (localEpoch && msgEpoch && msgEpoch !== localEpoch) return;

      const meta = {
        type: msg.type,
        senderId: msg.senderId || '',
        epoch: msgEpoch,
      };

      if (msg.type === 'surface.open' && !surfaceMode) {
        const group = surfaceGroupOf(msg.surface || msg.rawSurface);
        if (group) {
          markOpened(group, {
            rawSurface: msg.rawSurface || msg.surface || group,
            senderId: meta.senderId,
            epoch: meta.epoch,
          });
        }
        return;
      }

      if (msg.type === 'surface.dock' && !surfaceMode) {
        const group = surfaceGroupOf(msg.surface || msg.rawSurface);
        if (group) {
          popoutWindows.delete(group);
          markDocked(group, {
            rawSurface: msg.rawSurface || msg.surface || group,
            reason: 'dock',
            forceCallback: true,
            senderId: meta.senderId,
            epoch: meta.epoch,
          });
        }
        return;
      }

      if (msg.type === 'surface.closed' && !surfaceMode) {
        const group = surfaceGroupOf(msg.surface || msg.rawSurface);
        if (!group || !poppedOut.has(group)) return;
        const reason = typeof msg.reason === 'string' && msg.reason ? msg.reason : 'closed';
        if (reason === 'pagehide' && reloadDebounceMs > 0 && typeof setTimeout === 'function') {
          clearCloseTimer(group);
          const timer = setTimeout(() => {
            closeTimers.delete(group);
            if (destroyed || !poppedOut.has(group)) return;
            const win = popoutWindows.get(group);
            if (win && !win.closed) return;
            popoutWindows.delete(group);
            markDocked(group, {
              rawSurface: msg.rawSurface || rawSurfaces.get(group) || group,
              reason: 'pagehide-timeout',
              senderId: meta.senderId,
              epoch: meta.epoch,
            });
          }, reloadDebounceMs);
          closeTimers.set(group, timer);
        } else {
          popoutWindows.delete(group);
          markDocked(group, {
            rawSurface: msg.rawSurface || msg.surface || group,
            reason,
            senderId: meta.senderId,
            epoch: meta.epoch,
          });
        }
        return;
      }

      if (msg.type === 'surface.dock-request' && surfaceMode) {
        const myGroup = surfaceGroupOf(surfaceMode);
        const targetGroup = surfaceGroupOf(msg.surface || msg.rawSurface);
        if (myGroup && targetGroup === myGroup) {
          closedAnnounced = true;
          if (onDockRequest) {
            onDockRequest({ surface: myGroup, rawSurface: surfaceMode, ...meta });
          } else if (closeWindowOnDock && typeof window !== 'undefined' && typeof window.close === 'function') {
            try { window.close(); } catch {}
          }
        }
        return;
      }

      if (msg.type === 'surface.focus' && surfaceMode) {
        const myGroup = surfaceGroupOf(surfaceMode);
        const targetGroup = surfaceGroupOf(msg.surface || msg.rawSurface);
        if (myGroup && targetGroup === myGroup) {
          if (onFocusRequest) {
            onFocusRequest({ surface: myGroup, rawSurface: surfaceMode, ...meta });
          } else if (typeof window !== 'undefined' && typeof window.focus === 'function') {
            try { window.focus(); } catch {}
          }
        }
        return;
      }

      if (msg.type === 'surface.hello') {
        if (onHello) {
          const reply = onHello({
            surface: surfaceGroupOf(msg.surface || ''),
            rawSurface: msg.rawSurface || msg.surface || '',
            ...meta,
          });
          if (reply && typeof reply === 'object') {
            post({ type: 'state.sync', payload: reply });
          }
        }
        return;
      }

      if (msg.type === 'state.sync') {
        if (onStateSync) onStateSync(msg.payload, meta);
      }
    }

    if (channel && typeof channel.addEventListener === 'function') {
      channel.addEventListener('message', onChannelMessage);
    }

    function openPopout(surface, url, openOpts = {}) {
      if (destroyed) return null;
      const rawSurface = openOpts.rawSurface || surface || '';
      const group = surfaceGroupOf(rawSurface);
      if (!group) return null;
      const existing = popoutWindows.get(group);
      if (existing && !existing.closed) {
        try { existing.focus?.(); } catch {}
        markOpened(group, { rawSurface });
        return existing;
      }
      const winObj = typeof window !== 'undefined' ? window : null;
      if (!winObj || typeof winObj.open !== 'function') {
        if (onPopupBlocked) onPopupBlocked({ surface: group, rawSurface, url });
        return null;
      }
      const scr = typeof screen !== 'undefined' ? screen : null;
      const availW = (scr && Number(scr.availWidth) > 0) ? Math.round(scr.availWidth) : 1440;
      const availH = (scr && Number(scr.availHeight) > 0) ? Math.round(scr.availHeight) : 900;
      const features = typeof openOpts.features === 'string' && openOpts.features
        ? openOpts.features
        : `popup=yes,left=0,top=0,width=${availW},height=${availH}`;
      const epochPart = readEpoch() || 'local';
      const windowName = typeof openOpts.windowName === 'string' && openOpts.windowName
        ? openOpts.windowName
        : `fb-popout-${rawSurface}-${epochPart}`;
      const win = winObj.open(url, windowName, features);
      if (!win) {
        if (onPopupBlocked) onPopupBlocked({ surface: group, rawSurface, url });
        return null;
      }
      popoutWindows.set(group, win);
      markOpened(group, { rawSurface });
      return win;
    }

    function announceOpen(surface = surfaceMode, rawSurface = surface) {
      if (destroyed) return false;
      const group = surfaceGroupOf(surface || rawSurface);
      if (!group) return false;
      closedAnnounced = false;
      return post({ type: 'surface.open', surface: group, rawSurface: rawSurface || group });
    }

    function announceClosed(reason = 'pagehide', surface = surfaceMode, rawSurface = surface) {
      if (destroyed || closedAnnounced) return false;
      const group = surfaceGroupOf(surface || rawSurface);
      if (!group) return false;
      closedAnnounced = true;
      return post({ type: 'surface.closed', surface: group, rawSurface: rawSurface || group, reason });
    }

    function announceHello(surface = surfaceMode) {
      if (destroyed) return false;
      const group = surfaceGroupOf(surface);
      return post({ type: 'surface.hello', surface: group, rawSurface: surface || group });
    }

    function focusPopout(surface) {
      if (destroyed) return false;
      const group = surfaceGroupOf(surface);
      if (!group) return false;
      const win = popoutWindows.get(group);
      if (win) {
        if (win.closed) {
          popoutWindows.delete(group);
          markDocked(group, { rawSurface: rawSurfaces.get(group) || group, reason: 'watchdog-closed' });
          return false;
        }
        try { win.focus?.(); } catch {}
        return true;
      }
      return post({ type: 'surface.focus', surface: group });
    }

    function dockBack(surface = surfaceMode, rawSurface = surface) {
      if (destroyed) return false;
      const group = surfaceGroupOf(surface || rawSurface);
      if (!group) return false;
      if (surfaceMode) {
        closedAnnounced = true;
        post({ type: 'surface.dock', surface: group, rawSurface: rawSurface || group });
        if (closeWindowOnDock && typeof window !== 'undefined' && typeof window.close === 'function') {
          try { window.close(); } catch {}
        }
        return true;
      }
      clearCloseTimer(group);
      post({ type: 'surface.dock-request', surface: group, rawSurface: rawSurface || group });
      const win = popoutWindows.get(group);
      popoutWindows.delete(group);
      if (win && !win.closed) {
        try { win.close?.(); } catch {}
      }
      markDocked(group, { rawSurface: rawSurface || group, reason: 'dock', forceCallback: true });
      return true;
    }

    function sendState(payload) {
      if (destroyed) return false;
      return post({ type: 'state.sync', payload });
    }

    function destroy() {
      if (destroyed) return;
      destroyed = true;
      for (const group of [...closeTimers.keys()]) clearCloseTimer(group);
      if (watchdogId !== null && typeof clearInterval === 'function') {
        clearInterval(watchdogId);
        watchdogId = null;
      }
      if (autoBindLifecycle && typeof window !== 'undefined' && typeof window.removeEventListener === 'function') {
        window.removeEventListener('pagehide', lifecycleHandler);
        window.removeEventListener('beforeunload', lifecycleHandler);
      }
      if (channel) {
        if (typeof channel.removeEventListener === 'function') {
          try { channel.removeEventListener('message', onChannelMessage); } catch {}
        }
        if (typeof channel.close === 'function') {
          try { channel.close(); } catch {}
        }
        channel = null;
      }
      poppedOut.clear();
      popoutWindows.clear();
      rawSurfaces.clear();
    }

    function lifecycleHandler() {
      if (surfaceMode && !closedAnnounced) {
        announceClosed('pagehide', surfaceMode, surfaceMode);
      }
      destroy();
    }

    if (autoBindLifecycle && typeof window !== 'undefined' && typeof window.addEventListener === 'function') {
      window.addEventListener('pagehide', lifecycleHandler);
      window.addEventListener('beforeunload', lifecycleHandler);
    }

    return {
      openPopout,
      announceOpen,
      announceClosed,
      announceHello,
      focusPopout,
      dockBack,
      sendState,
      isPoppedOut: surface => poppedOut.has(surfaceGroupOf(surface)),
      getPoppedOutSurfaces: () => [...poppedOut],
      getSenderId: () => senderId,
      isDestroyed: () => destroyed,
      destroy,
    };
  }

  function init(root = document, opts = {}) {
    if (opts && typeof opts === 'object' && typeof opts.stickyTopSelector === 'string' && opts.stickyTopSelector.trim()) {
      stickyTopSelector = opts.stickyTopSelector.trim();
    }
    bindDelegatedGuards();
    initStickyTopTracking(root);
    enhanceAllSelects(root);
    initCopyButtons(root);
    initLegends(root);
    initHelpTips(root);
    initScrollPanes(root);
    initAccordions(root);
  }

  const FBKit = {
    DEFAULT_STICKY_TOP_SELECTOR,
    POSTURE_META,
    applyFeel,
    readFeel,
    announce,
    postureSvg,
    createCarrier,
    setDisabled,
    setDisclosureOpen,
    enhanceSelect,
    enhanceAllSelects,
    syncSelect,
    closeAllSelects,
    createSplitter,
    setDynamicRule,
    removeDynamicRule,
    setStickyTopSelector,
    getStickyTopSelector,
    syncStickyTopHeight,
    initCopyButtons,
    setLegendMode,
    initLegends,
    initHelpTips,
    hideHelpTip,
    initScrollPanes,
    syncScrollPanes,
    triggerArrival,
    revealTarget,
    hideRevealPill,
    setAccordionOpen,
    initAccordions,
    bindAnchoredPopover,
    openAnchoredPopover,
    closeAnchoredPopover,
    closeAllAnchoredPopovers,
    createPopoutBridge,
    init,
  };

  globalScope.FBKit = FBKit;
  if (hasWin) window.FBKit = FBKit;
})(typeof globalThis !== 'undefined' ? globalThis : this);
