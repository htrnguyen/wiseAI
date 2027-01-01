# WiseAI Studio

WiseAI Studio is a local web app for multi-provider AI image generation, vision-grounded prompt planning, and node-based social-media workflows. The React web app and FastAPI server run in Docker at `http://127.0.0.1:8989`, powered by [LiteLLM](https://docs.litellm.ai/) so any OpenAI-compatible, OpenAI, Gemini, OpenRouter, or Azure provider can be configured from the UI (**API** modal) or `.env`.

## Rules for every task

- Start and stop the app through `./studio` (or `STUDIO_UID="$(id -u)" STUDIO_GID="$(id -g)" docker compose up -d --build`). Don't run `./studio logs` from an agent because it never exits; use `docker logs --tail 100 wiseai-studio` instead.
- Check for queued or running work (`GET http://127.0.0.1:8989/api/runs`) before rebuilding or restarting the container, since a restart interrupts active runs.
- Never print, log, or commit API keys from `.env` or SQLite (`./data/runtime/app/studio.db`).
- Never delete `./data/runtime`, `./outputs`, or legacy `~/Library/Application Support/ImageStudio` without asking the user first.
- Don't call real billable provider endpoints during automated verification unless the user asks for it.
- Run `make format && make check` after code changes; it checks syntax, `ruff`, `mypy`, backend unit tests, frontend `tsc --noEmit`, and `vite build`.
- Keep `docs/` in sync when changing routes, workflows, storage layout, or user-visible behavior.

## Where to look

| For | Read |
|---|---|
| Where code lives & storage layout | `docs/architecture.md` |
| HTTP routes, workflow schema, and SSE events | `docs/api.md`, with types in `frontend/src/lib/api.ts` |
| What each screen and setting does | `docs/product.md` |
| Install, configure providers, and troubleshoot | `docs/setup.md` |
| Development setup and checks | `CONTRIBUTING.md` |

<!-- knu-style-language:start -->
## 1. The 6 canonical styles

Knowns UI styles live on a single CSS attribute (`data-kn-style`) plus shadcn/Tailwind v4 tokens. Never fork installed component TSX to restyle an app; configure tokens and `data-kn-style` in `globals.css`.

| Style | Mode | Base / Accent | Heading / Body | Radius (card / ctrl) | Motion (fast / base / slow) | Character |
| --- | --- | --- | --- | --- | --- | --- |
| `ink` | Dark | Neutral / Mono | Inter / Inter | `14px / 9px` | `120 / 180 / 280ms` | Quiet graphite depth; reserve colour for semantic icons and live signals. |
| `dew` | Light | Slate / Blue | Geist / Geist | `20px / 13px` | `160 / 230 / 340ms` | Tactile frosted glass-beads, specular top rims, cushion shadows, glossy CTAs. |
| `toplight` | Dark | Zinc / Violet | Geist / Geist | `14px / 9px` | `130 / 190 / 290ms` | Overhead studio key-light sheen on every panel, crisp top highlights. |
| `chamfer` | Light | Warm / Amber | Instrument Serif / Inter | `8px / 6px` | `155 / 230 / 350ms` | Warm limestone paper, crisp ink rules, tactile 2px bottom bevels, serif titles. |
| `blueprint` | Dark | Midnight / Cyan | JetBrains Mono / Geist | `8px / 6px` | `85 / 130 / 210ms` | Quiet 24px drafting grid, corner calibration ticks, monospace telemetry. |
| `swiss` | Light | Neutral / Mono | Space Grotesk / Inter | `2px / 2px` | `70 / 110 / 180ms` | Zero drop shadows, sharp 2px hairline geometry, monochrome clarity. |

## 2. Token contract (bridge into Knowns UI primitives)

Set these CSS variables on `:root` (light) and `.dark` (dark), and place `data-kn-style="<id>"` on `<html>` or the app root:

```css
:root {
  --kn-accent: #2563eb;
  --kn-accent-foreground: #ffffff;
  --kn-radius-control: 9px;
  --radius-2xl: 14px;
  --radius-xl: 14px;
  --radius-lg: 9px;
  --radius-md: 6px;
  --kn-dur-fast: 120ms;
  --kn-dur: 180ms;
  --kn-dur-slow: 280ms;
}
```

Always pair `--kn-accent` with `--kn-accent-foreground` so primary `Button`, `Badge`, and checked controls maintain WCAG AA contrast in both themes.

## 3. Material and icon discipline

1. **Primitive geometry propagation**: drive `Button`, `Input`, `SegmentedControl`, `Badge`, and `Card` radii from `--kn-radius-control` and `--radius-*` instead of rewriting component classes.
2. **Icon colouring**: pick one workspace mode and keep it consistent: `colored` (subtle semantic tint per domain), `muted` (quiet monochrome), or `mono` (high-contrast foreground).
3. **Motion personality**: tune `--kn-dur-fast`, `--kn-dur`, and `--kn-dur-slow` to match the style (snappy 70-85ms for Swiss/Blueprint, 155-160ms for Dew/Chamfer) while keeping `prefers-reduced-motion: reduce` intact.
4. **Live preview and export**: preview all 6 styles on real Free and Pro components and export `globals.css` + `SKILL.md` at https://knowns-ui.com/studio.

## Avoid

- Mixing multiple styles or conflicting corner-radius families inside the same screen.
- Editing installed `components/ui/knowns/*` files to hardcode colours, shadows, or border radii.
- Using loud neon glows or low-contrast transparent surfaces that fail readability in light or dark mode.

## Checklist

- [ ] `data-kn-style="<id>"` is applied at the app root and documented in `globals.css`.
- [ ] Both `:root` (light) and `.dark` (dark) define matching `--kn-accent` and `--kn-accent-foreground` pairs.
- [ ] All real Knowns UI primitives (`Button`, `Input`, `SegmentedControl`, `Badge`, `Card`) share one radius and motion cadence.
- [ ] Verified in light mode, dark mode, 390px mobile width, and with `prefers-reduced-motion: reduce`.

> Tip: Connect the Knowns UI MCP server (`https://knowns-ui.com/mcp`) to call `search_components` or `get_skill` for production React components and live motion references.
<!-- knu-style-language:end -->

<!-- knu-responsive:start -->
# Knowns UI Responsive

Responsive architecture for modern AI products and dense SaaS apps means preserving live state across viewport sizes. A 3-pane agent workspace (sidebar, chat stream, artifact preview) must collapse cleanly to a 2-pane drawer and a mobile bottom sheet without unmounting the active stream, breaking `position: sticky`, or letting a mobile keyboard bury the prompt composer.

## Use it on an existing component

1. **Inspect.** Read the layout at 390, 768, and 1280 px. Note fixed widths, `100vh`, hover-only actions, and what sits next to the main task.
2. **List the problems** a person would hit: sideways scroll, a crushed column, an input under the keyboard, an action they cannot reach by touch.
3. **Fix each one in place.** Keep the props, data, copy, brand styles, and the desktop layout. On a phone, the main task fills the screen and every other pane stays one tap away.
4. **Check** the same widths again: no sideways scroll, and a typed draft survives a resize. Run the checker. Say what you could not run.

Finish with a short before/after list, one line per fix ("Before: ... After: ..."), then anything you could not check.

## 1. Multi-pane workspace collapse without remounting state

Define three clean workspace shell bands driven by available container width (`resolveWorkspaceMode(width)` in `responsive.js`):

- **Desktop (`>= 1024px`, `3-pane`)**: Navigation rail + main conversation/work column + docked artifact or inspector panel side by side.
- **Tablet (`640px to 1023px`, `2-pane`)**: Collapsible rail + primary column; the secondary artifact opens as a slide-over drawer so the reading measure never gets crushed below `45ch`.
- **Mobile (`< 640px`, `sheet`)**: Single primary column with a pinned bottom composer; secondary panels rise as dismissible bottom sheets.

Keep the streaming transcript mounted in the same React tree across all three modes so resizing or rotating never restarts an active agent run.

## 2. Keyboard-safe pinned composers and dynamic viewports

Classic `100vh` traps pinned chat composers behind iOS Safari toolbars and virtual keyboards.

- Use `min-height: 100svh; min-height: 100dvh;` on full-screen app shells (`.kn-ws-shell`).
- Track the live keyboard height into `--kn-kb` with `bindKeyboardInset()` from `responsive.js` and offset sticky composers with `padding-bottom: calc(env(safe-area-inset-bottom, 0px) + var(--kn-kb, 0px))`.
- Keep `<input>`, `<textarea>`, and `<select>` font sizes at `>= 16px` on touch devices so iOS Safari never auto-zooms the viewport on focus.

## 3. Zero horizontal overflow without breaking `position: sticky`

Two classic Tailwind/CSS mistakes break dense app layouts:

- **`overflow-x-hidden` kills `position: sticky`**: Setting `overflow-x: hidden` on a page shell turns `overflow-y` into `auto` per the CSS spec and disables sticky headers and sidebars. Always use `overflow-x: clip` (`.kn-ws-clip`) instead.
- **Missing `min-w-0` on flex/grid children**: Code blocks, long URLs, and streaming tables blow out flex/grid columns unless their parent carries `min-w-0`.
- **Hardcoded pixel widths**: Never ship `w-[560px]` or `width: 640px` without `max-w-full` (`max-width: 100%`).

## 4. Pointer vs touch ergonomics

Hover is a hardware capability, not a viewport width.

- Gate hover-only row actions behind `@media (hover: hover) and (pointer: fine)` (`.kn-ws-hover-action`). Keep actions reachable by default on touch screens.
- Enforce `>= 44px x 44px` hit areas on `(pointer: coarse)` controls (`.kn-ws-touch`).
- Use `grid-template-columns: repeat(auto-fit, minmax(min(100%, 17rem), 1fr))` for card grids so columns wrap cleanly before squeezing content.

## What never happens

- Never put `overflow-x-hidden` on an ancestor of a `position: sticky` header or sidebar (use `overflow-x-clip`).
- Never use `100vh` without a `100dvh` or `100svh` companion.
- Never hardcode fixed widths `>= 320px` without `max-w-full`.
- Never drop mobile input font sizes below `16px`.
- Never hide critical row actions behind `:hover` without `@media (hover: hover) and (pointer: fine)`.

## Included runtime & CLI checker

- `responsive.js`: zero-dependency ESM helpers (`resolveWorkspaceMode`, `observeWorkspaceShell`, `bindKeyboardInset`, `getInputCapabilities`).
- `responsive.css`: drop-in `.kn-ws-shell`, `.kn-ws-clip`, `.kn-ws-composer`, `.kn-ws-hover-action`, and coarse-pointer touch utilities.
- `check-responsive.mjs`: run `node check-responsive.mjs ./src --strict` in CI to catch sticky-breaking `overflow-x-hidden`, uncapped pixel widths, `100vh` traps, `< 16px` touch inputs, and unguarded hover reveals.
<!-- knu-responsive:end -->

<!-- knu-alignment:start -->
# Alignment

Out-of-line UI rarely comes from a big layout mistake. It comes from a title 2px right of its description, gaps of 8, 8 and 12px in one list, a nested card whose inner radius does not follow the outer one, or an icon centred on the line box instead of the label's cap height. Measure the rendered page, judge visual weight by eye, and fix the token or primitive behind the miss.

## 1. Measure the render, never the CSS

Open the page at the width it ships at, with a device scale factor of 2, in each theme and state you are checking. Read the spacing scale from the project's tokens first, then pass the rendered boxes to `measureAlignment()` or the helpers in `alignment.js`. A 1 to 4px miss is a finding: it reads as a mistake, while a 16px indent reads as intent.

## 2. Check the lines

- **Shared edge**: text, icons and controls that start a column share one x. A title 2px right of its description is `shared-edge`.
- **Even gaps**: repeated siblings sit at one gap. Gaps of 8, 8 and 12px are `even-gaps`. A gap at least twice the usual one is a deliberate group break.
- **On scale**: every padding, gap and margin is a step on the project's scale. A 6px padding on a 4px scale is `off-scale`. A 2px optical trim on an icon side is allowed.
- **Padding over gap**: a surface's padding is never smaller than the gap between its children on the axis that gap separates. A card at 8px padding around rows 16px apart is `padding-over-gap`. Tables and full-bleed lists are exempt.
- **Icon-side padding**: a button with a leading or trailing icon takes 2px less padding on the icon side, because the icon box carries its own empty edge. Equal padding around a leading icon is `icon-side-padding`.
- **Whole pixels**: boxes land on whole CSS pixels. Read both `transform` and `translate`; a dialog centred with `translate(-50%, -50%)` at a 301px width sits at x 489.5 and blurs 1px borders at 1x. Center with flex or grid, or use a known even size.

## 3. Check the centres and baselines

- **Ink centre**: text in a control centres on its cap height and baseline, not its line box. Ink sitting 2px low in a button is `ink-centre`; trim with `text-box: trim-both cap alphabetic` or balance the padding.
- **Icon with label**: an icon beside a label centres on the label's cap height, not the line box. An icon sitting 1px low is `icon-with-label`.
- **Shared baseline**: text of two sizes in one row shares a baseline. A 32px price centred beside a 14px unit, baselines 6px apart, is `shared-baseline`. Set `align-self: center` on any button in that row.
- **Wrapping rows top-align**: once text can wrap, the row top-aligns. An avatar centred beside a three-line name drifts to the middle line and is `top-when-wrapping`.
- **Optical glyph**: play icons, arrows and triangles carry their weight on one side. Centring the ink box makes them look shifted. Nudge the glyph 1px toward its light side and name the value, such as `--play-nudge: 1px`.

## 4. Radii and visual weight

- **Concentric radius**: a nested surface's radius is the outer radius minus the inset. A 16px panel inside a 16px card at 8px inset is `concentric-radius` and takes 8px. When the subtraction falls below 2px, the inner radius holds at 2px (`concentric-floor`).
- **Visual weight**: circles and triangles need roughly 10% more size than a square to read as equal. A 2px icon stroke beside 1.5px text stems is `visual-weight`.

## 5. Report with proof

Report each finding with the rule, the element, the measured numbers and a rectangle. Save a 2x screenshot and crop each candidate to confirm the pixels show the miss before reporting it. Drop any candidate the pixels do not show. Fix the token or primitive behind each finding, then measure again and report what cleared.

## What never happens

- Never reason from the CSS about where things should land.
- Never report a pixel miss without a measured rectangle and a confirmed crop.
- Never fix a single instance when the same miss exists on the shared primitive.
- Never use `translate(-50%, -50%)` for a box that can land on a half pixel.

## Included runtime & CLI checker

- `alignment.js`: zero-dependency ESM helpers (`concentricRadius`, `isOnScale`, `nearestStep`, `sharedEdge`, `evenGaps`, `centerOffset`, `wholePixelDelta`, `visualWeightSize`, `iconSidePadding`, `measureAlignment`).
- `alignment.css`: concentric radius, icon-side trim, ink trim and optical nudge utilities.
- `check-alignment.mjs`: run `node check-alignment.mjs ./src --strict` to catch off-scale spacing, fractional pixels, centre transforms, and radii under the 2px floor.
<!-- knu-alignment:end -->

<!-- knu-accessibility:start -->
# Accessibility

Accessibility is the usable default, not a layer added at the end. A keyboard user can reach and operate every control, a screen reader gets a name and a state for each one, focus is always visible and never trapped in the wrong place, and colour is never the only signal. Audit the real page with the keyboard and the accessibility tree, then fix the primitive so every instance improves.

## 1. Contrast and colour

- Body text is at least 4.5:1, large text (24px, or 18.66px bold) and UI controls, icons and focus rings at least 3:1 against their background.
- Placeholder text needs the same 4.5:1, not the muted default. Muted labels on a tinted near-white surface are the most common failure.
- Never use colour alone for state. Pair it with text, an icon or a shape.
- Check the focus ring against both the control and the surface behind it.

## 2. Keyboard and focus

- Walk the page with Tab, Shift+Tab, Enter, Space, Escape and arrow keys. Every interactive element is reachable, visible and operable.
- Focus is always visible with a 2px `:focus-visible` ring at 2px offset. Never remove the outline without a replacement.
- Focus order follows visual order. `tabindex` is 0 or -1 only, never positive.
- Dialogs and menus trap focus while open, start on a sensible control, close on Escape, and return focus to the trigger. Use `trapFocus()` from `accessibility.js`.
- Do not move focus on page load or mount unless the user opened a surface. No `autoFocus` on initial render.

## 3. Names, labels and errors

- Every control has an accessible name: a `<label for>`, `aria-label` or `aria-labelledby`. Icon-only buttons need a name.
- Images have `alt` (empty for decorative images). Links have text that makes sense out of context.
- Form errors sit beside the field, are tied with `aria-describedby`, and are announced. Never replace the label with a placeholder.
- Prefer native elements (`button`, `a`, `input`, `select`) over a `div` with a click handler. If a custom control is unavoidable, give it a role, `tabindex`, and Enter or Space handling.

## 4. Targets, motion and media

- Target size is at least 24 by 24 CSS px (WCAG 2.5.8 AA), and 44 by 44 on touch. Expand small targets with a `::before` hit area, not visible padding.
- Respect `prefers-reduced-motion: reduce`: remove travel and parallax while keeping feedback and the final state.
- Media that plays for more than 5 seconds can pause; motion that loops more than 3 times needs a pause control.
- Content reflows at 320px width and 200% zoom without horizontal scroll.

## 5. ARIA restraint and announcements

- Use ARIA only when native semantics cannot express the state. A `role` without its required states is worse than no role.
- `aria-expanded`, `aria-selected`, `aria-checked` and `aria-current` stay in sync with the visual state.
- Announce asynchronous results in a polite live region with `announce()`. Reserve `assertive` for errors that need immediate attention.
- Decorative SVG and icon components are `aria-hidden="true"` and not focusable.

## 6. Report and fix

Report each finding with the rule, the element, what a keyboard or screen reader user experiences, and the exact fix. Fix the shared primitive first, then rerun the keyboard walk and the checker.

## What never happens

- Never remove the focus outline without a visible `:focus-visible` replacement.
- Never use a positive `tabindex`.
- Never attach a click handler to a `div` or `span` without role, keyboard handling and focus.
- Never ship an icon-only button without an accessible name.
- Never use placeholder text as a label.

## Included runtime & CLI checker

- `accessibility.js`: zero-dependency ESM runtime (`FOCUSABLE_SELECTOR`, `getFocusable`, `trapFocus`, `restoreFocus`, `announce`, `hitAreaPadding`, `isTargetSize`, `isActivationKey`).
- `accessibility.css`: visually hidden text, skip link, focus ring, 44px hit-area helper, forced-colors and reduced-motion guards.
- `check-accessibility.mjs`: run `node check-accessibility.mjs ./src --strict` to catch images without alt, unnamed icon buttons, clickable divs without role, positive tabindex, outline removal without focus-visible, autofocus and empty links.
<!-- knu-accessibility:end -->

<!-- knu-tactile-controls:start -->
# Tactile Controls

Great controls feel physical without feeling theatrical. Every press gives immediate weight, releases crisply, and never scales elements that should stay grounded.

## Use it on an existing component

1. **Inspect.** List every control a person can press, drag, or toggle. For each, note what it shows on hover, on press, and when its state changes.
2. **List the problems**: no press feedback, a thumb or selection that jumps, a readout that shifts the layout, a limit with no feedback, no visible keyboard focus.
3. **Fix each one in place.** Keep the props, state, copy, and brand colors. Do not add hold or slide confirmation to an action that is not high stakes.
4. **Check** each control by mouse, keyboard, and with reduced motion. Say what you could not run.

Finish with a short before/after list, one line per fix ("Before: ... After: ..."), then anything you could not check.

If the project has no `--kn-*` tokens, use these values: `--kn-dur-fast` 120ms, `--kn-dur` 180ms, `--kn-dur-glide` 410ms, and `cubic-bezier(0.22, 1, 0.36, 1)` for both `--kn-ease-out` and `--kn-ease-glide`.

## 1. The three press scales (and nothing else)

Press is quick down (`--kn-dur-fast`, `120ms`) and springy up (`--kn-dur`, `180ms`):

| Control type | Active scale |
| --- | --- |
| Filled or outlined button | `active:scale-[0.97]` |
| Chip, pill, or stepper button (`+` / `-`) | `active:scale-[0.94]` |
| Held drag handle (slider thumb, knob) | `scale(0.9)` while pointer is down |
| Row, tab, segment, menu item, link, ghost icon button | **No scale** (background/color shift only) |

```tsx
<button
  type="button"
  className="inline-flex h-9 items-center justify-center rounded-lg bg-foreground px-4 text-sm font-medium text-background transition-[opacity,transform] duration-(--kn-dur-fast) ease-(--kn-ease-out) hover:opacity-90 active:scale-[0.97] motion-reduce:transition-none"
>
  Run agent
</button>
```

Hover in product UI changes **color, background, or opacity only**. Hover scale is allowed solely on a direct-manipulation handle (`data-kn-handle`, max `1.08`) or an emoji/icon picker cell (max `1.17`). Never lift or grow regular buttons, cards, or rows on hover in product UI.

## 2. Switches and checkboxes

- **Switch thumb**: translate along `X` using `transform` (never `left`) on `--kn-dur-glide` / `--kn-ease-glide`. While pressed, stretch the thumb slightly along travel (`+2px` to `+4px` width feel via `scaleX`), capped at 15%, releasing smoothly as it flips.
- **Checkbox**: fill snaps on `--kn-dur-fast` `--kn-ease-out`; check SVG path draws via `pathLength={1}` and `stroke-dashoffset: 1 -> 0` over `--kn-dur` with a `40ms` delay so the box reads before the stroke lands.

## 3. Segmented control sliding indicator

Measure the active tab's `offsetLeft` and `offsetWidth` relative to its track and drive a single indicator via `transform: translateX(...) scaleX(...)` (or a JS `SPRING.glide` for retargetable rapid clicks). Never re-mount the pill on selection change, and never animate on first paint.

```ts
// Update indicator without first-render slide:
function syncIndicator(pill: HTMLElement, tab: HTMLElement, animate: boolean) {
  pill.style.transition = animate
    ? "transform var(--kn-dur-glide) var(--kn-ease-glide)"
    : "none";
  pill.style.transform = `translateX(${tab.offsetLeft}px) scaleX(${tab.offsetWidth})`;
}
```

## 4. Hold-to-run and slide-to-confirm (high-stakes actions)

- **Hold-to-run**: drive a linear progress fill matched strictly to the hold duration (e.g., `900ms linear`). Releasing early cancels immediately and snaps the fill back on `--kn-dur-fast` `--kn-ease-out`. On completion, lock the state at frame 0 and play a single confirm beat (`--kn-dur`). Always expose a keyboard equivalent (Space/Enter hold or explicit confirm fallback).
- **Slide-to-confirm**: track pointer `1:1` with zero easing while held. Commit at `>= 82%` of track width (or past `65%` with high release velocity). Below threshold, spring back with `SPRING.glide` carrying the release velocity.

## 5. Rubber-band sliders

Track pointer `1:1` inside bounds. If the pointer overshoots min/max, apply subtle rubber-band resistance to the track/thumb (`over = k * Math.tanh(delta / k)` with `k = 12px`) and release on `SPRING.glide`. Keep the numeric readout in `tabular-nums`.

## Avoid

- Scaling tabs, rows, menu items, or ghost buttons on press.
- Hovering cards or buttons upward with `-translate-y-1` inside product dashboards.
- Sliding a segmented indicator on initial mount before the user clicks anything.

## Checklist

- [ ] Press scales strictly follow `0.97` (button), `0.94` (chip/stepper), `0.9` (held handle), or `1.0` (links/tabs/rows).
- [ ] Switch thumbs and tab indicators move with `transform`, never `left` or `margin`.
- [ ] Hold and slide controls commit state immediately at threshold and stay keyboard accessible.
- [ ] Reduced motion snaps thumb, pill, and confirm states instantaneously.

> Tip: Connect the Knowns UI MCP server (`https://knowns-ui.com/mcp`) to call `search_components` or `get_skill` for production React components and live motion references.
<!-- knu-tactile-controls:end -->
