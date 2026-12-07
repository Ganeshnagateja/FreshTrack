# FreshTrack Signal Desk — design notes

## Visual direction

The previous forest-green/navigation treatment has been replaced with a different visual system: **Signal Desk**. It uses an ink-navy application header, a horizontal navigation rail, vivid cobalt primary actions, vermilion attention markers, citron highlights, a cool technical-grid canvas, and squared editorial panels. Inventory summaries use a high-contrast mix of surfaces instead of repeating a uniform set of softly rounded green cards. Table headers use compact monospaced labels, while workflow forms use strong section numbering and crisp input borders.

## Main design files

- `templates/base.html`: new horizontal application shell, workspace identity, responsive navigation, command panel, global messages, and footer.
- `static/css/dispatch.css`: full Signal Desk theme tokens, component styling, responsive layouts, and authentication design. The older green/Atelier stylesheets are no longer loaded or packaged.
- `static/js/app.js`: responsive nav toggle, dismissible messages, copy-to-clipboard support, and keyboard-driven Quick Find.
- `templates/inventory/*.html` and `templates/accounts/*.html`: backend-connected page structures retained and restyled through the new design system.

## Design changes

- Replaced vertical navigation navigation with a horizontal two-level header and workspace context strip.
- Replaced the warm forest-and-citron palette with ink navy, cobalt, vermilion, citron, icy blue-gray, and clean white surfaces.
- Introduced square-corner controls, hard-line panel framing, category/status colors, more compact data tables, and a bold cobalt dashboard masthead.
- Reworked the public landing, Restaurant/NGO sign-in and registration, admin console, and authenticated workspace to share the same ink/cobalt/vermilion/citron token system. Public portal cards and role-specific copy differ while the brand palette and typography remain consistent.
- Added responsive horizontal navigation that collapses into a visible, labelled Menu/Close control on smaller screens. The control opens an off-canvas navigation drawer and supports Escape, backdrop/outside closure, focus management and accessible state updates.
- Preserved the project's existing server-rendered Django flows, forms, URLs, and database model layer.

## Quick Find

- Click **Find anything**, or press `Ctrl+K` / `Cmd+K`.
- Search existing pages including Overview, Inventory, Add Item, CSV Import, Expiry Watchlist, Food Categories, Stock Activity, and POS Integrations.
- Use arrow keys and Enter to navigate; Escape closes the panel.
- This only changes navigation behavior and does not require a database schema change.

## Notes

The typography uses Archivo with an IBM Plex Mono technical label face and system fallbacks. Google Fonts are an optional enhancement; core layout and functionality do not depend on them. Inventory behavior and URL names are preserved. The UI was checked with source/static validations and a rendered design proof, but a full Django/PostgreSQL end-to-end run still needs to be verified locally.
