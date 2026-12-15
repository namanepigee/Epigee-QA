"""Privacy-conscious DOM inventory. Captures UI structure, not business table-cell data."""
import json

DOM_SNAPSHOT_JS = r"""
({ maxElements, maxText, redact }) => {
  const limit = Math.max(1, Math.min(Number(maxElements) || 700, 3000));
  const textLimit = Math.max(40, Math.min(Number(maxText) || 300, 2000));
  const clean = value => String(value || '').replace(/\s+/g, ' ').trim().slice(0, textLimit);
  const visible = el => {
    try {
      const r = el.getBoundingClientRect(), s = getComputedStyle(el);
      if (r.width <= 0 || r.height <= 0 || s.display === 'none' || s.visibility === 'hidden')
        return false;
      // Checkboxes are intentionally hidden with opacity:0 by component libraries
      // (e.g. MUI DataGrid row-selection) but are always interactive. Keep them.
      if ((el.tagName || '').toLowerCase() === 'input' &&
          (el.getAttribute('type') || '').toLowerCase() === 'checkbox')
        return true;
      return Number(s.opacity || 1) !== 0;
    } catch (_) { return false; }
  };
  const isAuthenticationPage =
    [...document.querySelectorAll('input[type="password"]')].some(visible) ||
    /\b(log ?in|sign ?in|forgot password|remember me|login with password)\b/i.test(
      String(document.body?.innerText || '').slice(0, 5000)
    );
  const sensitive = el => Boolean(redact) && (
    (isAuthenticationPage && ['input'].includes(el.tagName.toLowerCase()) && /user|email|login|password/i.test([el.name, el.id, el.getAttribute('autocomplete'), el.getAttribute('placeholder'), el.getAttribute('aria-label')].join(' '))) ||
    ['password','hidden','file'].includes((el.getAttribute('type') || '').toLowerCase()) ||
    /password|token|secret|authorization|cookie|ssn|credit.?card|account.?number|account.?no|bank.?account/i.test(
      [el.name, el.id, el.getAttribute('autocomplete'), el.getAttribute('aria-label')].join(' ')
    )
  );
  const safeUrl = raw => {
    if (!raw) return null;
    try {
      const u = new URL(raw, location.href);
      for (const k of [...u.searchParams.keys()])
        if (/token|secret|password|session|auth|code|key|jwt/i.test(k)) u.searchParams.delete(k);
      return u.href;
    } catch (_) { return null; }
  };
  const labelFor = el => {
    const elTag = el.tagName.toLowerCase();
    // Visual heuristics (form-group wrapper, previous sibling) only apply to form
    // inputs. Buttons and links get their accessible name from their own text content,
    // not from surrounding visual context. Applying heuristics to buttons produces
    // wrong accessible_name values like "Or with email and password" or
    // "Remember me Forgot Password? Close" that don't match Playwright's ARIA tree.
    const isFormInput = ['input', 'textarea', 'select'].includes(elTag);
    try {
      // Native associated labels are the strongest source (works for all elements).
      if (el.labels?.length) {
        const value = clean([...el.labels].map(x => x.innerText).join(' '));
        if (value) return value;
      }
      // ARIA references and explicit accessible naming (works for all elements).
      const ids = (el.getAttribute('aria-labelledby') || '').split(/\s+/).filter(Boolean);
      if (ids.length) {
        const value = clean(ids.map(id => document.getElementById(id)?.innerText || '').join(' '));
        if (value) return value;
      }
      // A wrapping label is common in custom form controls (works for all elements).
      const wrappingLabel = el.closest('label');
      if (wrappingLabel) {
        const clone = wrappingLabel.cloneNode(true);
        clone.querySelectorAll('input,select,textarea,button').forEach(x => x.remove());
        const value = clean(clone.innerText);
        if (value) return value;
      }
      if (el.id) {
        const l = document.querySelector(`label[for="${CSS.escape(el.id)}"]`);
        if (l && clean(l.innerText)) return clean(l.innerText);
      }
      // Visual heuristics below are ONLY for form inputs — not buttons or links.
      if (!isFormInput) return '';
      // Common custom-control wrappers. Only use a label-like sibling or
      // explicit label node; avoid treating arbitrary surrounding text as a label.
      const wrapper = el.closest(
        '.form-group,.form-field,.form-item,.field,.input-group,[class*="form-control"],[class*="form-group"],[class*="field-container"]'
      );
      if (wrapper) {
        const candidate = wrapper.querySelector('label,[class*="label"],[data-label]');
        if (candidate && !candidate.contains(el)) {
          const value = clean(candidate.innerText || candidate.getAttribute('aria-label'));
          if (value) return value;
        }
      }
      const previous = el.previousElementSibling;
      if (previous && /^(LABEL|SPAN|DIV)$/i.test(previous.tagName)) {
        const value = clean(previous.innerText);
        if (value && value.length <= 100) return value;
      }
    } catch (_) {}
    return '';
  };
  const fieldNameFor = el => {
    const label = labelFor(el);
    if (label) return label;
    const aria = clean(el.getAttribute('aria-label'));
    if (aria) return aria;
    const labelledTitle = clean(el.getAttribute('title'));
    if (labelledTitle) return labelledTitle;
    const placeholder = clean(el.getAttribute('placeholder'));
    if (placeholder) return placeholder;
    const name = clean(el.getAttribute('name'));
    if (name && !/^\d+$/.test(name)) return name;
    // Do not use framework-generated IDs as logical field names.
    return '';
  };
  const nearest = (el, selectors) => {
    for (const selector of selectors) {
      const node = el.closest(selector);
      if (node) return node;
    }
    return null;
  };
  const tableNodes = [...document.querySelectorAll('table,[role="grid"],[role="table"]')].filter(visible);
  const tableMeta = new Map();
  const tables = tableNodes.map((table, ti) => {
    const headers = [...table.querySelectorAll(
      'thead th,[role="columnheader"],th'
    )].filter(visible).map((h, i) => ({
      name: clean(h.innerText || h.getAttribute('aria-label') || h.getAttribute('title')),
      index: i,
      role: h.getAttribute('role') || (h.tagName.toLowerCase() === 'th' ? 'columnheader' : null)
    })).filter(h => h.name);
    const rows = [...table.querySelectorAll('tbody tr,[role="row"]')].filter(visible);
    const actionMap = new Map();
    rows.forEach((row, ri) => {
      const controls = [...row.querySelectorAll(
        'button,a[href],[role="button"],[role="link"],input[type="button"],input[type="submit"]'
      )].filter(visible);
      controls.forEach(control => {
        const name = clean(control.getAttribute('aria-label') ||
          labelFor(control) || control.innerText || control.getAttribute('title') ||
          control.getAttribute('value'));
        const key = [control.tagName.toLowerCase(), control.getAttribute('role') || '',
          name, control.getAttribute('title') || ''].join('|');
        if (!actionMap.has(key)) actionMap.set(key, {
          tag: control.tagName.toLowerCase(),
          role: control.getAttribute('role'),
          name,
          occurrences: 0
        });
        actionMap.get(key).occurrences += 1;
      });
    });
    // Prefer an explicitly labelled pagination container. If absent, walk up
    // only a few ancestors and select the smallest wrapper that actually has
    // pagination cues; never treat every nearby select/dropdown as a page-size
    // selector (many business filters contain month/status options).
    let paginationRoot = nearest(table, [
      '[aria-label*="pagination" i]', '[aria-label*="pager" i]', '.pagination', '[class*="pagination" i]'
    ]);
    if (!paginationRoot) {
      let ancestor = table.parentElement;
      for (let depth = 0; ancestor && depth < 4; depth++, ancestor = ancestor.parentElement) {
        const cue = ancestor.querySelector(
          '[aria-label*="next page" i],[aria-label*="previous page" i],' +
          '[aria-label*="pagination" i],button[title*="next" i],button[title*="previous" i]'
        ) || /showing\s+[\d,]+\s*[–-]\s*[\d,]+\s+of\s+[\d,]+|\b(rows|items) per page\b/i.test(clean(ancestor.innerText));
        if (cue) { paginationRoot = ancestor; break; }
      }
    }
    const paginationControls = paginationRoot ? [
      ...paginationRoot.querySelectorAll('button,a,select,[role="button"],[role="link"],[role="combobox"]')
    ].filter(visible).map(el => ({
      tag: el.tagName.toLowerCase(), role: el.getAttribute('role'),
      name: clean(el.getAttribute('aria-label') || labelFor(el) ||
        el.innerText || el.getAttribute('title') || el.value),
      value: el.tagName.toLowerCase() === 'select' ? clean(el.value) : null,
      disabled: Boolean(el.disabled) || el.getAttribute('aria-disabled') === 'true',
      options: el.tagName.toLowerCase() === 'select' ? [...el.options].map(o => ({
        label: clean(o.label || o.text), value: clean(o.value), selected: o.selected, disabled: o.disabled
      })) : null
    })).filter(x => /next|previous|prev|first|last|page|rows per page|items per page|page size|show entries/i.test(x.name) ||
      (x.tag === 'select' && x.options?.length > 0 &&
       x.options.every(o => /^\s*\d+\s*$/.test(o.label))))
      .slice(0, 40) : [];
    const paginationText = clean(paginationRoot?.innerText || '');
    const numericOption = value => /^\s*\d+\s*$/.test(String(value || ''));
    const pageSizeCandidates = paginationRoot ? [
      ...paginationRoot.querySelectorAll('select,[role="combobox"],[aria-haspopup="listbox"],button,[role="button"],[aria-expanded]')
    ] : [];
    const pageSizeControl = pageSizeCandidates.find(el => {
      const context = clean([
        el.getAttribute('aria-label'), el.getAttribute('title'),
        el.parentElement?.innerText, el.parentElement?.parentElement?.innerText,
        el.innerText
      ].filter(Boolean).join(' '));
      const optionLabels = el.tagName.toLowerCase() === 'select'
        ? [...el.options].map(o => clean(o.label || o.text))
        : [...(el.querySelectorAll('[role="option"]') || [])].map(o => clean(o.innerText));
      const selectedText = el.value || el.getAttribute('aria-valuetext') || el.innerText;
      const hasExplicitPageSizeContext = /rows per page|items per page|page size|show entries/i.test(context);
      // Check displayed option labels, not just option values: month filters
      // commonly use numeric values (0..11) but have month names as labels.
      return (optionLabels.length > 0 &&
        optionLabels.every(numericOption) &&
        (hasExplicitPageSizeContext || numericOption(selectedText))) ||
        (hasExplicitPageSizeContext && numericOption(selectedText));
    }) || null;
    const pageSizeSelect = pageSizeControl?.tagName.toLowerCase() === 'select' ? pageSizeControl : null;
    const pageSizeCombobox = pageSizeControl && !pageSizeSelect ? pageSizeControl : null;
    const controlledListId = pageSizeCombobox?.getAttribute('aria-controls');
    const controlledList = controlledListId ? document.getElementById(controlledListId) : null;
    const customPageOptions = [
      ...(controlledList ? controlledList.querySelectorAll('[role="option"]') : []),
      ...(pageSizeCombobox?.querySelectorAll('[role="option"]') || []),
      ...(pageSizeCombobox?.getAttribute('aria-expanded') === 'true' && controlledList
        ? controlledList.querySelectorAll('[role="option"]') : [])
    ];
    const pageSizeOptions = pageSizeSelect ? [...pageSizeSelect.options].map(o => ({
      label: clean(o.label || o.text), value: clean(o.value), selected: o.selected, disabled: o.disabled
    })) : [...new Set(customPageOptions)].filter(visible).map(o => ({
      label: clean(o.getAttribute('aria-label') || o.innerText),
      value: clean(o.getAttribute('data-value') || o.getAttribute('value') || o.innerText),
      selected: o.getAttribute('aria-selected') === 'true',
      disabled: o.getAttribute('aria-disabled') === 'true'
    }));
    const currentPageText = clean(paginationRoot?.querySelector('[aria-current="page"],.active,[aria-current="true"]')?.innerText);
    const pageCountMatches = [...paginationText.matchAll(/\bpage\s+\d+\s+of\s+([\d,]+)\b/gi)];
    const pageCountMatch = pageCountMatches.length ? pageCountMatches[pageCountMatches.length - 1] : null;
    const showingMatch = paginationText.match(/showing\s+([\d,]+)\s*[–-]\s*([\d,]+)\s+of\s+([\d,]+)/i);
    const meta = {
      component_type: 'data_table',
      table_index: ti,
      role: table.getAttribute('role') || (table.tagName.toLowerCase() === 'table' ? 'table' : null),
      name: clean(table.getAttribute('aria-label') ||
        table.getAttribute('aria-labelledby') && document.getElementById(table.getAttribute('aria-labelledby'))?.innerText ||
        table.querySelector('caption')?.innerText || ''),
      columns: headers,
      row_count: rows.length,
      aria_row_count: table.getAttribute('aria-rowcount') || null,
      row_actions: [...actionMap.values()],
      pagination: {
        present: paginationControls.length > 0,
        controls: paginationControls,
        current_page: currentPageText || (paginationRoot?.querySelector('input[aria-label*="page" i]')?.value || null),
        page_size: pageSizeSelect ? clean(pageSizeSelect.value) :
          (pageSizeCombobox ? clean(pageSizeCombobox.getAttribute('aria-valuetext') || pageSizeCombobox.value || pageSizeCombobox.innerText) : null),
        available_page_sizes: pageSizeOptions,
        total_pages: pageCountMatch ? pageCountMatch[1].replace(/,/g, '') : null,
        showing_range: showingMatch ? { start: showingMatch[1].replace(/,/g, ''), end: showingMatch[2].replace(/,/g, '') } : null,
        total_entries: showingMatch ? showingMatch[3].replace(/,/g, '') : null
      },
      cell_data_captured: false
    };
    tableMeta.set(table, meta);
    return meta;
  });

  const selector = [
    'a[href]','area[href]','button','input','textarea','select','option',
    'summary','label[for]','[role="button"]','[role="link"]','[role="tab"]',
    '[role="menuitem"]','[role="checkbox"]','[role="radio"]','[role="switch"]',
    '[role="combobox"]','[role="textbox"]','[role="searchbox"]','[role="spinbutton"]',
    '[role="listbox"]','[role="option"]','[role="columnheader"]',
    '[aria-expanded]','[aria-haspopup]',
    '[contenteditable="true"]','[onclick]','[tabindex]:not([tabindex="-1"])'
  ].join(',');
  const all = [...document.querySelectorAll(selector)];
  const visibleNodes = all.filter(visible);
  const nodes = visibleNodes.slice(0, limit);
  const elements = nodes.map((el, index) => {
    const tag = el.tagName.toLowerCase();
    const type = (el.getAttribute('type') || '').toLowerCase();
    const label = labelFor(el);
    const fieldName = fieldNameFor(el);
    const aria = el.getAttribute('aria-label') || '';
    // For form inputs el.value is the current field value (business data), not an identity.
    const isFormField = ['input','textarea'].includes(tag) && !['button','submit','reset','image'].includes(type);
    const text = isFormField
      ? clean(el.innerText || el.textContent || el.title || aria)
      : clean(el.innerText || el.textContent || el.value || el.title || aria);
    // SVG icon extraction: some icon buttons have no text/aria-label but do have
    // an SVG <title> element that ARIA propagates as the button's accessible name.
    const svgTitle = clean(el.querySelector('svg title')?.textContent || '');
    // img[alt] inside a button (e.g. <button><img src="..." alt="Search"></button>)
    const imgAlt = clean(el.querySelector('img[alt]')?.getAttribute('alt') || '');
    // CSS class-based icon identification (FontAwesome, Bootstrap Icons, Material, etc.)
    // Only look at direct SVG/icon children to avoid matching classes on arbitrary wrappers.
    const iconChildEl = el.querySelector('svg,[class*="icon"],[class*="Icon"],i[class]');
    const iconClassMatch = iconChildEl
      ? [...iconChildEl.classList].find(c =>
          /^(fa-|bi-|icon-|feather-|ph-|ti-|mdi-|ri-|heroicon-|lucide-|material-icons?)/i.test(c)
        ) || null
      : null;
    // SVG data-testid: MUI (v5+) stamps data-testid on every SVG icon element
    // (e.g. data-testid="FilterListIcon"). Stable across renders; unique within a button.
    const svgTestId = el.querySelector('svg[data-testid]')?.getAttribute('data-testid') || null;
    // Detect trigger buttons (Open/Clear/Close) that belong to a sibling form control.
    // Common pattern in MUI, Ant Design: each Select/Autocomplete renders a trigger
    // button as a sibling of the input inside a shared wrapper div. Without scoping,
    // multiple "Open" buttons on the same page are indistinguishable.
    let siblingTriggerFor = null;
    let siblingAriaLabel = null;
    if ((tag === 'button' || el.getAttribute('role') === 'button') &&
        /^(open|clear|close)$/i.test(el.getAttribute('title') || el.getAttribute('aria-label') || '')) {
      const parent = el.parentElement;
      if (parent) {
        const sibControl = [...parent.querySelectorAll(
          'input,[role="combobox"],[role="textbox"],[role="listbox"],select'
        )].find(c => c !== el && visible(c));
        if (sibControl) {
          siblingAriaLabel = clean(sibControl.getAttribute('aria-label') || '');
          const computedSibLabel = clean(siblingAriaLabel || labelFor(sibControl) ||
            sibControl.getAttribute('placeholder') || sibControl.getAttribute('name') || '');
          if (computedSibLabel) siblingTriggerFor = computedSibLabel;
        }
      }
    }
    const isSecret = sensitive(el);
    const rawHref = el.getAttribute('href');
    const row = nearest(el, ['tr','[role="row"]']);
    const table = row ? nearest(row, ['table','[role="grid"]','[role="table"]']) :
      nearest(el, ['table','[role="grid"]','[role="table"]']);
    const rowIndex = (row && table) ? [...table.querySelectorAll('tr,[role="row"]')].indexOf(row) : null;
    const cell = row ? nearest(el, ['td','th','[role="gridcell"]','[role="columnheader"]','[role="cell"]']) : null;
    const columnIndex = (cell && row) ? [...row.querySelectorAll('td,th,[role="gridcell"],[role="columnheader"],[role="cell"]')].indexOf(cell) : null;
    // Column header name: used to scope button candidates to their specific column.
    // Try aria-label/title first; when absent (many frameworks only set it on the
    // focused/hovered header), strip button and SVG children from the cell and use
    // the remaining innerText — this yields the column title without Sort/Menu text.
    const columnHeaderName = (cell && (cell.getAttribute('role') === 'columnheader' || cell.tagName === 'TH'))
      ? (() => {
          const al = cell.getAttribute('aria-label') || cell.getAttribute('title');
          if (al) return clean(al);
          const clone = cell.cloneNode(true);
          clone.querySelectorAll('button,[role="button"],svg').forEach(x => x.remove());
          return clean(clone.innerText);
        })() : null;
    const section = nearest(el, ['[role="dialog"]','dialog','form','section','[role="region"]','main']);
    const sectionName = section ? clean(section.getAttribute('aria-label') ||
      section.querySelector('h1,h2,h3,h4,[role="heading"]')?.innerText ||
      section.getAttribute('name') || '') : '';
    const ancestors = [];
    let parent = el.parentElement;
    while (parent && ancestors.length < 4) {
      const role = parent.getAttribute('role');
      const heading = parent.querySelector(':scope > h1,:scope > h2,:scope > h3,:scope > [role="heading"]');
      if (role || heading) ancestors.push({
        tag: parent.tagName.toLowerCase(), role,
        name: clean(parent.getAttribute('aria-label') || heading?.innerText || '')
      });
      parent = parent.parentElement;
    }
    // Nearest preceding DOM sibling (or preceding sibling of a parent) that has a non-empty id.
    // Used by candidates.py to generate a CSS general-sibling selector as a last-resort
    // scoping anchor for anonymous inputs that follow a named control (e.g. a "Go to page"
    // number input that follows the "Rows per page" combobox in a pagination bar).
    // Walks up two ancestor levels so cousins inside framework wrappers are also found.
    let precedingSiblingId = null;
    let precedingSiblingLevel = null;
    {
      // Helper: scan backwards through siblings for an element (or its first child) with an id.
      function findPrecedingSibId(startEl) {
        let sib = startEl.previousElementSibling;
        for (let i = 0; sib && i < 6; i++, sib = sib.previousElementSibling) {
          const sid = sib.id && sib.id.trim();
          if (sid) return sid;
          // Framework wrappers add one layer — also check the sibling's first child
          const child = sib.firstElementChild;
          if (child && child.id && child.id.trim()) return child.id.trim();
          // And first grandchild
          const grand = child && child.firstElementChild;
          if (grand && grand.id && grand.id.trim()) return grand.id.trim();
        }
        return null;
      }
      // Try the element's own siblings first, then walk up two levels.
      // Record how many levels up we had to go (0=direct sibling, 1=parent's sibling, 2=grandparent's).
      // The caller uses this to build either a CSS ~ combinator (level 0) or a :has() scope (level 1-2).
      let _level = 0;
      const ownSib = findPrecedingSibId(el);
      if (ownSib) {
        precedingSiblingId = ownSib; _level = 0;
      } else if (el.parentElement) {
        const parentSib = findPrecedingSibId(el.parentElement);
        if (parentSib) { precedingSiblingId = parentSib; _level = 1; }
        else if (el.parentElement.parentElement) {
          const grandSib = findPrecedingSibId(el.parentElement.parentElement);
          if (grandSib) { precedingSiblingId = grandSib; _level = 2; }
        }
      }
      // If no ID-bearing sibling was found, look for a sibling or ancestor with a named ARIA role
      // that can serve as a :has() scope anchor (e.g. a grid/table next to the pagination bar).
      if (!precedingSiblingId) {
        const namedRoles = ['grid','table','treegrid','list','listbox','tree'];
        function findRoleAnchorSibling(node) {
          if (!node) return null;
          let s = node.previousElementSibling;
          for (let i=0; s && i<4; i++, s=s.previousElementSibling) {
            const r = s.getAttribute('role');
            if (r && namedRoles.includes(r)) return r;
          }
          return null;
        }
        const roleSib = findRoleAnchorSibling(el)
          || findRoleAnchorSibling(el.parentElement)
          || findRoleAnchorSibling(el.parentElement && el.parentElement.parentElement);
        if (roleSib) { precedingSiblingId = '[role="' + roleSib + '"]'; _level = 10; }
      }
      // For anonymous buttons (no text, no aria-label) with no anchor found yet,
      // walk up ancestor elements to find the nearest container that has a preceding
      // <a href="..."> link (covers MUI breadcrumb expand buttons and sidebar toggles
      // that are not direct siblings of the adjacent links).
      // Level 20 signals candidates.py to use an href-based CSS ~ anchor.
      if (!precedingSiblingId && tag === 'button' && !clean(el.innerText)
          && !el.getAttribute('aria-label') && !el.getAttribute('title')) {
        let _anc = el.parentElement;
        for (let _d = 0; _anc && _d < 5; _d++, _anc = _anc.parentElement) {
          const _links = [..._anc.querySelectorAll('a[href]')];
          const _prec = _links.filter(
            a => el.compareDocumentPosition(a) & Node.DOCUMENT_POSITION_PRECEDING
          );
          if (_prec.length > 0) {
            const _last = _prec[_prec.length - 1];
            const _href = _last.getAttribute('href') || '';
            const _seg = _href.replace(/\/$/, '').split('/').pop();
            if (_seg) { precedingSiblingId = 'a[href$="/' + _seg + '"]'; _level = 20; }
            break;
          }
        }
      }
      precedingSiblingLevel = precedingSiblingId ? _level : null;
    }
    const options = tag === 'select' ? [...el.options].map(o => ({
      label: clean(o.label || o.text), value: isSecret ? null : o.value,
      selected: o.selected, disabled: o.disabled
    })).slice(0, 100) : null;
    // For option elements: find the parent listbox and the combobox that owns it.
    // Stored so test generators can answer "which options belong to which dropdown".
    // Primary: combobox with aria-controls pointing to the listbox id.
    // Fallback: any combobox currently expanded (aria-expanded="true").
    let parentComboboxName = null, parentComboboxId = null, parentListboxId = null;
    if ((el.getAttribute('role') || '').toLowerCase() === 'option') {
      const listbox = el.closest('[role="listbox"]');
      if (listbox) {
        parentListboxId = listbox.id || null;
        const ownerCombobox = parentListboxId
          ? document.querySelector('[aria-controls="' + CSS.escape(parentListboxId) + '"]')
          : null;
        if (ownerCombobox) {
          parentComboboxId = ownerCombobox.id || null;
          parentComboboxName = clean(
            ownerCombobox.getAttribute('aria-label') ||
            labelFor(ownerCombobox) ||
            ownerCombobox.getAttribute('title') ||
            ownerCombobox.getAttribute('placeholder') || ''
          );
        }
        if (!parentComboboxName) {
          const expanded = document.querySelector('[role="combobox"][aria-expanded="true"]');
          if (expanded) {
            parentComboboxId = expanded.id || null;
            parentComboboxName = clean(
              expanded.getAttribute('aria-label') ||
              labelFor(expanded) ||
              expanded.getAttribute('title') ||
              expanded.getAttribute('placeholder') || ''
            );
          }
        }
      }
    }
    const download = el.hasAttribute('download') || (rawHref && /\.(pdf|csv|xlsx?|zip)(?:$|[?#])/i.test(rawHref));
    const parentContext = row ? {
      type: 'table_row',
      table_index: table ? tableNodes.indexOf(table) : null,
      row_index: rowIndex,
      column_index: columnIndex,
      row_role: row.getAttribute('role') || (row.tagName.toLowerCase() === 'tr' ? 'row' : null)
    } : section ? {
      type: section.getAttribute('role') === 'dialog' || section.tagName.toLowerCase() === 'dialog'
        ? 'dialog' : section.tagName.toLowerCase(),
      name: sectionName
    } : null;
    return {
      index, tag, type, role: el.getAttribute('role'),
      control_type: el.getAttribute('role') || (type ? `${tag}[type=${type}]` : tag),
      text, accessible_name: clean(aria || label || el.getAttribute('title') || fieldName ||
        // ARIA computes button accessible name from full subtree: img[alt] + visible text
        // are both included. Concatenate when both present so our name matches Playwright.
        (svgTitle) || (imgAlt && text ? imgAlt + ' ' + text : imgAlt || text)),
      field_name: fieldName || null,
      aria_label: clean(aria), label, id: el.id || null,
      id_stable: Boolean(el.id && !/^:r[\w-]+:$/i.test(el.id) && !/^(?:radix-|headlessui-|mui-)/i.test(el.id)),
      name: el.getAttribute('name'),
      placeholder: el.getAttribute('placeholder'), title: el.getAttribute('title'),
      autocomplete: el.getAttribute('autocomplete'),
      test_id: el.getAttribute('data-testid') || el.getAttribute('data-test') || el.getAttribute('data-cy'),
      svg_title: svgTitle || null,
      img_alt: imgAlt || null,
      icon_class: iconClassMatch || null,
      svg_test_id: svgTestId || null,
      column_header_name: columnHeaderName || null,
      sibling_trigger_for: siblingTriggerFor || null,
      sibling_aria_label: siblingAriaLabel || null,
      parent_combobox_name: parentComboboxName || null,
      parent_combobox_id: parentComboboxId || null,
      parent_listbox_id: parentListboxId || null,
      href: rawHref ? safeUrl(rawHref) : null,
      href_raw: rawHref || null,
      download: Boolean(download),
      aria_expanded: el.getAttribute('aria-expanded'),
      aria_controls: el.getAttribute('aria-controls'),
      aria_haspopup: el.getAttribute('aria-haspopup'),
      disabled: Boolean(el.disabled) || el.getAttribute('aria-disabled') === 'true',
      checked: typeof el.checked === 'boolean' ? el.checked : null,
      selected: typeof el.selected === 'boolean' ? el.selected : null,
      required: Boolean(el.required) || el.getAttribute('aria-required') === 'true',
      multiple: Boolean(el.multiple),
      options,
      sensitive: isSecret,
      value: null,
      visible: true,
      parent_context: parentContext,
      parent_section: sectionName || null,
      ancestors,
      form: el.form ? { id: el.form.id || null, role: el.form.getAttribute('role') } : null,
      interaction_kind: (() => {
        const paginationAncestor = el.closest(
          '[aria-label*="pagination" i],[aria-label*="pager" i],.pagination,[class*="pagination" i],nav'
        );
        const isPaginationNav = Boolean(paginationAncestor);
        const isPrevNext = (
          (isPaginationNav && /next|previous|prev|first|last/i.test(clean(aria || text || el.title))) ||
          /(?:next|previous|prev|first|last) page|go to (?:next|previous|first|last)/i.test(clean(aria || text || el.title))
        );
        if (isPrevNext) return 'pagination';
        // Numbered page buttons: purely numeric text on a <button> element.
        // Restrict to button to avoid classifying combobox/select controls whose
        // displayed value happens to be numeric (e.g. a "Rows per page: 25" combobox).
        if (el.tagName !== 'BUTTON') return null;
        if (!/^\s*\d+\s*$/.test(clean(text || aria || ''))) return null;
        // Primary: button is inside a recognised pagination container.
        if (isPaginationNav) return 'pagination_number';
        // Fallback: walk up to 5 ancestors looking for a container that also holds
        // a prev/next page button. Handles apps where the pagination wrapper does not
        // carry standard pagination aria-label or class names.
        const prevNextSel =
          '[aria-label*="previous page" i],[aria-label*="next page" i],' +
          '[aria-label*="go to previous" i],[aria-label*="go to next" i],' +
          'button[title*="previous page" i],button[title*="next page" i]';
        let ancestor = el.parentElement;
        for (let d = 0; ancestor && d < 5; d++, ancestor = ancestor.parentElement) {
          if (ancestor.querySelector(prevNextSel)) return 'pagination_number';
        }
        return null;
      })(),
      // Stable CSS selector for the nearest pagination ancestor. Used by candidates.py
      // to scope page-number locators and avoid matching unrelated numeric buttons.
      // Not included in element_fingerprint — container identity is structural context,
      // not element identity.
      pagination_container: (() => {
        // Try recognised pagination container first.
        const a = el.closest(
          '[aria-label*="pagination" i],[aria-label*="pager" i],.pagination,[class*="pagination" i],nav'
        );
        if (a) {
          const al = a.getAttribute('aria-label');
          if (al) return `[aria-label=${JSON.stringify(al)}]`;
          if (a.tagName === 'NAV') return 'nav';
          return null;
        }
        // Fallback: find the ancestor that contains a prev/next button and use it
        // as the scoping container. Only use an ancestor that has a stable selector
        // (aria-label); otherwise leave null so candidates.py skips css_pagination.
        if (el.tagName !== 'BUTTON') return null;
        const prevNextSel =
          '[aria-label*="previous page" i],[aria-label*="next page" i],' +
          '[aria-label*="go to previous" i],[aria-label*="go to next" i],' +
          'button[title*="previous page" i],button[title*="next page" i]';
        let ancestor = el.parentElement;
        for (let d = 0; ancestor && d < 5; d++, ancestor = ancestor.parentElement) {
          const prevNextEl = ancestor.querySelector(prevNextSel);
          if (prevNextEl) {
            const al = ancestor.getAttribute('aria-label');
            if (al) return `[aria-label=${JSON.stringify(al)}]`;
            if (ancestor.tagName === 'NAV') return 'nav';
            // Container has no stable aria-label or landmark tag — scope via a
            // :has() selector anchored to the prev/next button's aria-label.
            // This is stable because aria-labels on pagination controls are
            // set by the component framework and don't change with data.
            const pnAl = prevNextEl.getAttribute('aria-label');
            if (pnAl) return `:has([aria-label=${JSON.stringify(pnAl)}])`;
            if (['FOOTER','SECTION','ASIDE'].includes(ancestor.tagName))
              return ancestor.tagName.toLowerCase();
            return null;
          }
        }
        return null;
      })(),
      // Whether a pagination_number button is the total-pages indicator or a navigable
      // page button. Detected by the presence of an input[type=number] as a preceding
      // sibling within the same pagination ancestor — the layout is:
      //   [<<] [<] [input:number] "of" [total_pages button] [>] [>>]
      // Not included in element_fingerprint (structural context, not identity).
      pagination_role: (() => {
        if (el.tagName !== 'BUTTON') return null;
        if (!/^\s*\d+\s*$/.test(clean(text || aria || ''))) return null;
        // Only applies to elements already in a pagination context.
        // Walk up 5 ancestors to find one that also contains a prev/next button,
        // then check if any preceding sibling of el within that ancestor is input[type=number].
        const prevNextSel =
          '[aria-label*="previous page" i],[aria-label*="next page" i],' +
          '[aria-label*="go to previous" i],[aria-label*="go to next" i],' +
          'button[title*="previous page" i],button[title*="next page" i]';
        const paginationAncestor2 = el.closest(
          '[aria-label*="pagination" i],[aria-label*="pager" i],.pagination,[class*="pagination" i],nav'
        );
        let container = paginationAncestor2;
        if (!container) {
          let anc = el.parentElement;
          for (let d = 0; anc && d < 5; d++, anc = anc.parentElement) {
            if (anc.querySelector(prevNextSel)) { container = anc; break; }
          }
        }
        if (!container) return null;
        // Check for input[type=number] as a preceding sibling of el within the container.
        let sib = el.previousElementSibling;
        for (let i = 0; sib && i < 5; i++, sib = sib.previousElementSibling) {
          if (sib.tagName === 'INPUT' && (sib.type || '').toLowerCase() === 'number')
            return 'total';
        }
        return 'navigable';
      })(),
      preceding_sibling_id: precedingSiblingId || null,
      preceding_sibling_level: precedingSiblingId ? precedingSiblingLevel : null
    };
  });

  // Provide a stable descriptive fallback name for otherwise unnamed controls.
  // This is a logical inventory label, not a claim that the page has an accessible label.
  const unnamedCounters = new Map();
  elements.forEach(el => {
    if (!el.field_name && !el.accessible_name && ['input','textarea','select'].includes(el.tag)) {
      const kind = el.type || el.tag;
      const section = el.parent_section || 'Page';
      const key = `${section}|${kind}`;
      const number = (unnamedCounters.get(key) || 0) + 1;
      unnamedCounters.set(key, number);
      el.logical_name = `${section} ${kind} field ${number}`;
      el.logical_name_source = 'generated_contextual_fallback';
    } else if (el.field_name) {
      el.logical_name = el.field_name;
      el.logical_name_source = 'dom_label_or_attribute';
    } else if (el.accessible_name) {
      el.logical_name = el.accessible_name;
      el.logical_name_source = 'accessible_name';
    }
  });

  // Add one structural table record per table/grid. No row/cell contents are read.
  const tableElements = tableNodes.map((table, ti) => {
    const meta = tableMeta.get(table);
    const tableSection = table.closest('section,main,[role="region"]');
    const sectionHeading = tableSection?.querySelector('h1,h2,h3,h4,[role="heading"]');
    const pageHeading = document.querySelector('h1,[role="heading"]');
    const caption = meta.name || clean(sectionHeading?.innerText || pageHeading?.innerText) ||
      `Table ${ti + 1}`;
    return {
      index: nodes.length + ti,
      tag: table.tagName.toLowerCase(),
      type: 'table',
      role: meta.role,
      text: '',
      accessible_name: caption,
      label: caption,
      id: table.id || null,
      name: table.getAttribute('name'),
      test_id: table.getAttribute('data-testid') || table.getAttribute('data-test') || table.getAttribute('data-cy'),
      columns: meta.columns,
      row_count: meta.row_count,
      aria_row_count: meta.aria_row_count,
      row_actions: meta.row_actions,
      pagination: meta.pagination,
      cell_data_captured: false,
      visible: true,
      component_type: 'data_table'
    };
  });

  const headings = [...document.querySelectorAll('h1,h2,h3,h4,[role="heading"]')]
    .filter(visible).slice(0, 60).map(el => clean(el.innerText));
  const dialogs = [...document.querySelectorAll('[role="dialog"],dialog,[aria-modal="true"]')]
    .filter(visible).map(d => clean(d.getAttribute('aria-label') ||
      d.querySelector('h1,h2,h3,h4,[role="heading"]')?.innerText || 'Dialog'));
  const hasLoginControls = [...document.querySelectorAll(
    'input[type="password"],button,a,[role="button"],input[type="submit"]'
  )].some(el => visible(el) && /log ?in|sign ?in|continue|password/i.test(
    clean(el.innerText || el.getAttribute('aria-label') || el.getAttribute('title') || '')
  ));
  const authenticationPage = isAuthenticationPage || (
    hasLoginControls && /login|sign.?in|auth/i.test(location.pathname + ' ' + document.title)
  );
  const pageType = authenticationPage ? 'authentication' :
    tableNodes.length ? 'listing_table' :
    document.querySelector('form') ? 'form' :
    dialogs.length ? 'dialog' :
    document.querySelector('[role="tab"],.tab') ? 'tabbed_page' :
    document.querySelector('main') ? 'content_page' : 'unknown';
  return {
    url: safeUrl(location.href), title: document.title, page_type: pageType,
    is_authentication_page: authenticationPage,
    headings, elements: [...elements, ...tableElements],
    tables,
    dialogs,
    extraction: {
      total_matching: all.length + tableNodes.length,
      total_visible: visibleNodes.length + tableNodes.length,
      extracted: elements.length + tableElements.length,
      truncated: visibleNodes.length > limit,
      interactive_extracted: elements.length,
      structural_components_extracted: tableElements.length
    }
  };
}
"""

async def wait_for_interactive_dom(page, timeout=20000):
    try:
        await page.wait_for_function("""() => {
          const q = 'a[href],button,input,textarea,select,[role], [aria-expanded], [onclick]';
          return [...document.querySelectorAll(q)].some(el => {
            const r=el.getBoundingClientRect(), s=getComputedStyle(el);
            return r.width>0 && r.height>0 && s.display!=='none' && s.visibility!=='hidden';
          });
        }""", timeout=timeout)
    except Exception:
        pass

async def extract_dom(page, settings):
    # Client-rendered pages can briefly expose the route before their controls.
    # Retry extraction when diagnostics show DOM controls but the snapshot is empty.
    last_data = None
    last_diagnostics = None
    for attempt in range(3):
        await wait_for_interactive_dom(page, timeout=12000)
        diagnostics = await page.evaluate("""() => ({
          url: location.href, title: document.title,
          body_text_length: (document.body?.innerText || '').length,
          html_length: document.body?.innerHTML?.length || 0,
          counts: Object.fromEntries(['a[href]','button','input','textarea','select',
            'table','[role="grid"]','[role="table"]','[role="dialog"]','[role="button"]',
            '[role="link"]','[role="tab"]','[role="menuitem"]','[aria-expanded]','[onclick]']
            .map(s => [s, document.querySelectorAll(s).length])),
          visible_controls: [...document.querySelectorAll(
            'a[href],button,input,textarea,select,[role="button"],[role="link"],[role="tab"],[role="combobox"],[aria-expanded]'
          )].filter(el => { const r=el.getBoundingClientRect(), s=getComputedStyle(el);
            return r.width>0 && r.height>0 && s.display!=='none' && s.visibility!=='hidden';
          }).length
        })""")
        data = await page.evaluate(DOM_SNAPSHOT_JS, {
            "maxElements": settings.dom_max_elements,
            "maxText": settings.dom_max_text,
            "redact": settings.redact_values,
        })
        data["diagnostics"] = diagnostics
        last_data, last_diagnostics = data, diagnostics
        if data.get("elements") or not diagnostics.get("visible_controls"):
            break
        if attempt < 2:
            await page.wait_for_timeout(1000 * (attempt + 1))

    if last_data is None:
        raise RuntimeError("DOM extraction did not return a snapshot.")

    extraction = last_data.setdefault("extraction", {})
    extraction["element_count"] = len(last_data.get("elements", []))
    extraction["empty_due_to_dom_mismatch"] = bool(
        not last_data.get("elements") and (last_diagnostics or {}).get("visible_controls", 0) > 0
    )
    if extraction["empty_due_to_dom_mismatch"]:
        extraction["truncated"] = True
        print(
            "[DOM][WARNING] Visible interactive controls exist, but zero elements were extracted. "
            "Snapshot marked incomplete; inspect diagnostics.",
            flush=True,
        )

    print(f"[DOM] {extraction.get('interactive_extracted', 0)} interactive + "
          f"{extraction.get('structural_components_extracted', 0)} table components; "
          f"truncated={extraction.get('truncated', False)}; "
          f"elements={extraction['element_count']}", flush=True)
    return last_data

async def diagnose_page(page):
    return await page.evaluate("""() => ({url:location.href,title:document.title,
      html_length:document.body?.innerHTML?.length||0})""")
