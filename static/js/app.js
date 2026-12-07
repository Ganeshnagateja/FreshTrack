document.addEventListener('DOMContentLoaded', () => {
  const primaryNav = document.getElementById('primaryNav');
  const toggle = document.getElementById('menuToggle');
  const navBackdrop = document.getElementById('navBackdrop');
  const mobileNav = () => window.matchMedia('(max-width: 900px)').matches;
  const setMenuIcon = (opened) => {
    const use = toggle?.querySelector('use');
    if (use) use.setAttribute('href', opened ? '#i-close' : '#i-menu');
    toggle?.setAttribute('aria-label', opened ? 'Close navigation' : 'Open navigation');
    const label = toggle?.querySelector('[data-menu-label]');
    if (label) label.textContent = opened ? 'Close' : 'Menu';
  };
  const closeNav = ({ restoreFocus = false } = {}) => {
    if (!primaryNav || !toggle) return;
    primaryNav.classList.remove('is-open');
    toggle.setAttribute('aria-expanded', 'false');
    setMenuIcon(false);
    if (navBackdrop) navBackdrop.hidden = true;
    document.body.classList.remove('nav-open');
    if (mobileNav()) {
      primaryNav.setAttribute('inert', '');
      primaryNav.setAttribute('aria-hidden', 'true');
    } else {
      primaryNav.removeAttribute('inert');
      primaryNav.setAttribute('aria-hidden', 'false');
    }
    if (restoreFocus) toggle.focus();
  };
  const openNav = () => {
    if (!primaryNav || !toggle) return;
    primaryNav.classList.add('is-open');
    primaryNav.removeAttribute('inert');
    primaryNav.setAttribute('aria-hidden', 'false');
    toggle.setAttribute('aria-expanded', 'true');
    setMenuIcon(true);
    if (navBackdrop) navBackdrop.hidden = false;
    document.body.classList.add('nav-open');
    window.requestAnimationFrame(() => primaryNav.querySelector('a:not([aria-disabled="true"])')?.focus({ preventScroll: true }));
  };
  if (primaryNav && toggle) {
    if (mobileNav()) {
      primaryNav.setAttribute('inert', '');
      primaryNav.setAttribute('aria-hidden', 'true');
    } else {
      primaryNav.setAttribute('aria-hidden', 'false');
    }
    toggle.addEventListener('click', () => {
      const opened = toggle.getAttribute('aria-expanded') === 'true';
      if (opened) closeNav({ restoreFocus: true });
      else openNav();
    });
    navBackdrop?.addEventListener('click', () => closeNav({ restoreFocus: true }));
    primaryNav.querySelectorAll('a').forEach((link) => link.addEventListener('click', () => closeNav()));
    window.addEventListener('resize', () => {
      if (!mobileNav()) closeNav();
      else if (!primaryNav.classList.contains('is-open')) {
        primaryNav.setAttribute('inert', '');
        primaryNav.setAttribute('aria-hidden', 'true');
      }
    });
    document.addEventListener('keydown', (event) => {
      if (event.key === 'Escape' && primaryNav.classList.contains('is-open')) closeNav({ restoreFocus: true });
    });
  }
  // Public landing/auth mobile navigation. The button is explicitly labelled and
  // works with touch, keyboard Escape, outside clicks, and anchor navigation.
  const publicToggle = document.getElementById('ftMobileToggle');
  const publicNav = document.getElementById('ft-mobile-nav');
  const publicSetIcon = (opened) => {
    const use = publicToggle?.querySelector('use');
    if (use) use.setAttribute('href', opened ? '#i-close' : '#i-menu');
    const label = publicToggle?.querySelector('[data-public-menu-label]');
    if (label) label.textContent = opened ? 'Close' : 'Menu';
    publicToggle?.setAttribute('aria-label', opened ? 'Close navigation' : 'Open navigation');
  };
  const publicClose = ({ restoreFocus = false } = {}) => {
    if (!publicToggle || !publicNav) return;
    publicNav.classList.remove('is-open');
    publicNav.setAttribute('aria-hidden', 'true');
    publicNav.setAttribute('inert', '');
    publicToggle.setAttribute('aria-expanded', 'false');
    publicSetIcon(false);
    document.body.classList.remove('public-nav-open');
    if (restoreFocus) publicToggle.focus();
  };
  const publicOpen = () => {
    if (!publicToggle || !publicNav) return;
    publicNav.classList.add('is-open');
    publicNav.removeAttribute('inert');
    publicNav.setAttribute('aria-hidden', 'false');
    publicToggle.setAttribute('aria-expanded', 'true');
    publicSetIcon(true);
    document.body.classList.add('public-nav-open');
    window.requestAnimationFrame(() => publicNav.querySelector('a')?.focus({ preventScroll: true }));
  };
  if (publicToggle && publicNav) {
    publicToggle.addEventListener('click', () => publicToggle.getAttribute('aria-expanded') === 'true' ? publicClose({ restoreFocus: true }) : publicOpen());
    publicNav.querySelectorAll('a').forEach((link) => link.addEventListener('click', () => publicClose()));
    document.addEventListener('click', (event) => {
      if (publicToggle.getAttribute('aria-expanded') === 'true' && !publicNav.contains(event.target) && !publicToggle.contains(event.target)) publicClose();
    });
    document.addEventListener('keydown', (event) => {
      if (event.key === 'Escape' && publicToggle.getAttribute('aria-expanded') === 'true') publicClose({ restoreFocus: true });
    });
    window.addEventListener('resize', () => {
      if (!window.matchMedia('(max-width: 780px)').matches) publicClose();
    });
  }

  // Soft reveal only enhances content; without JS, all content remains visible.
  if (!window.matchMedia('(prefers-reduced-motion: reduce)').matches && 'IntersectionObserver' in window) {
    const revealTargets = document.querySelectorAll('.ft-public .ft-trust-row > div, .ft-public .ft-section-intro, .ft-public .ft-feature-card, .ft-public .ft-workflow-steps article, .ft-public .ft-portal-card, .ft-public .ft-safety-band, .ft-public .ft-login-aside, .ft-public .ft-login-panel, .ft-public .ft-register-intro, .ft-public .ft-register-panel');
    const observer = new IntersectionObserver((entries) => {
      entries.forEach((entry) => {
        if (entry.isIntersecting) {
          entry.target.classList.add('is-visible');
          observer.unobserve(entry.target);
        }
      });
    }, { threshold: 0.12, rootMargin: '0px 0px -24px 0px' });
    revealTargets.forEach((element, index) => {
      element.classList.add('ft-reveal');
      element.style.setProperty('--reveal-order', String(index % 4));
      observer.observe(element);
    });
  }

  document.querySelectorAll('.message-close').forEach((button) => {
    button.addEventListener('click', () => button.closest('.message')?.remove());
  });
  document.querySelectorAll('[data-copy-target]').forEach((button) => {
    button.addEventListener('click', async () => {
      const element = document.getElementById(button.dataset.copyTarget);
      if (!element) return;
      const original = button.textContent;
      try {
        await navigator.clipboard.writeText(element.textContent.trim());
        button.textContent = 'Copied';
      } catch (_) {
        const range = document.createRange();
        range.selectNodeContents(element);
        const selection = window.getSelection();
        selection.removeAllRanges();
        selection.addRange(range);
        button.textContent = 'Select & copy';
      }
      window.setTimeout(() => { button.textContent = original; }, 1800);
    });
  });

  // Small, restrained page entrance motion. Content remains visible if JS is disabled.
  if (!window.matchMedia('(prefers-reduced-motion: reduce)').matches) {
    document.querySelectorAll('.page-content > .page-heading, .page-content > .metric-grid, .page-content > .panel, .page-content > .ai-status-banner, .page-content > .ai-work-grid, .page-content > .dashboard-grid').forEach((element, index) => {
      element.style.setProperty('--entry-order', String(Math.min(index, 5)));
      element.classList.add('motion-enter');
    });
  }

  // Quick find: keyboard-first navigation across common FreshTrack tasks.
  const commandOverlay = document.getElementById('commandOverlay');
  const commandTrigger = document.getElementById('commandTrigger');
  const commandClose = document.getElementById('commandClose');
  const commandSearch = document.getElementById('commandSearch');
  const commandLinks = Array.from(document.querySelectorAll('[data-command-link]'));
  const commandEmpty = document.getElementById('commandEmpty');
  let commandReturnFocus = null;
  let activeCommandIndex = -1;

  const visibleCommandLinks = () => commandLinks.filter((link) => !link.hidden);

  const setActiveCommand = (index) => {
    const visible = visibleCommandLinks();
    commandLinks.forEach((link) => link.classList.remove('is-active'));
    if (!visible.length) {
      activeCommandIndex = -1;
      return;
    }
    activeCommandIndex = (index + visible.length) % visible.length;
    const activeLink = visible[activeCommandIndex];
    activeLink.classList.add('is-active');
    activeLink.scrollIntoView({ block: 'nearest' });
  };

  const closeCommandPalette = () => {
    if (!commandOverlay || commandOverlay.hidden) return;
    commandOverlay.hidden = true;
    commandTrigger?.setAttribute('aria-expanded', 'false');
    if (commandReturnFocus && typeof commandReturnFocus.focus === 'function') commandReturnFocus.focus();
  };

  const openCommandPalette = () => {
    if (!commandOverlay) return;
    commandReturnFocus = document.activeElement;
    commandOverlay.hidden = false;
    commandTrigger?.setAttribute('aria-expanded', 'true');
    if (commandSearch) {
      commandSearch.value = '';
      filterCommandLinks('');
      window.requestAnimationFrame(() => commandSearch.focus());
    }
  };

  const filterCommandLinks = (query) => {
    const normalized = query.trim().toLocaleLowerCase();
    let visibleCount = 0;
    commandLinks.forEach((link) => {
      const haystack = `${link.textContent} ${link.dataset.search || ''}`.toLocaleLowerCase();
      const matches = !normalized || haystack.includes(normalized);
      link.hidden = !matches;
      if (matches) visibleCount += 1;
    });
    if (commandEmpty) commandEmpty.classList.toggle('is-visible', visibleCount === 0);
    activeCommandIndex = -1;
    if (visibleCount) setActiveCommand(0);
  };

  commandTrigger?.addEventListener('click', openCommandPalette);
  commandClose?.addEventListener('click', closeCommandPalette);
  commandSearch?.addEventListener('input', () => filterCommandLinks(commandSearch.value));
  commandSearch?.addEventListener('keydown', (event) => {
    if (event.key === 'ArrowDown') {
      event.preventDefault();
      setActiveCommand(activeCommandIndex + 1);
    } else if (event.key === 'ArrowUp') {
      event.preventDefault();
      const visible = visibleCommandLinks();
      setActiveCommand(activeCommandIndex <= 0 ? visible.length - 1 : activeCommandIndex - 1);
    } else if (event.key === 'Enter') {
      const visible = visibleCommandLinks();
      if (activeCommandIndex >= 0 && visible[activeCommandIndex]) {
        event.preventDefault();
        visible[activeCommandIndex].click();
      }
    }
  });
  commandOverlay?.addEventListener('click', (event) => {
    if (event.target === commandOverlay) closeCommandPalette();
  });
  commandLinks.forEach((link) => link.addEventListener('click', () => closeCommandPalette()));

  document.addEventListener('keydown', (event) => {
    const shortcut = (event.ctrlKey || event.metaKey) && event.key.toLowerCase() === 'k';
    if (shortcut) {
      event.preventDefault();
      if (commandOverlay && !commandOverlay.hidden) closeCommandPalette();
      else openCommandPalette();
    }
    if (event.key === 'Escape') closeCommandPalette();
  });
});
