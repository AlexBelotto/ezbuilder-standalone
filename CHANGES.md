# Warning for nested background images, and flexible heights for personalized text (28 Dec 2026)

- **Nested background images:** when a section, cell or block with a background image is inside another one that also has a background image, EzBuilder warns that Outlook Desktop does not support nested background images and recommends placing it as a separate sibling section. The warning appears as a toast when the nesting is created, in **Email check**, in the **Copy HTML** dialog, and as a toast after **Copy body**. Copying is not blocked.
- **Personalized text over a background image:** if a background-image cell contains AMPscript (`%%FIRST_NAME%%`, `%%=...=%%`, `%%[...]%%`) or other personalization tokens in its text, the export no longer locks the cell and its surrounding layout to a fixed height. This also removes heights left by older exports. Outlook gets a VML shape that fits the text (`mso-fit-shape-to-text:true`). Spacers, images, buttons and nested static banners keep their own sizes.
- **Static backgrounds:** unchanged. A banner without personalized text keeps its fixed height and VML shape, even if its button link contains a personalized address.
- Tests: new `t_background_improvements` (50 checks). Full suite 755/755.
- **Previous version:** tag `pre-bg-vml-improvements-2026-12-28` and branch `archive/pre-bg-vml-improvements` (commit dce8fa7).

# Copy HTML and Copy body stop while a link still points to example.com (17 Dec 2026)

- **New check:** pressing **Copy HTML** or **Copy body** first looks for links that still point to `example.com`. New blocks start with that placeholder address, so it is easy to leave one in by mistake.
- **When one is found:** nothing is copied, the Copy HTML dialog does not open, and a popup says "Copy HTML blocked: links still point to example.com" (or "Copy body blocked: ..."). It explains that nothing was copied and lists each link with its text (or "Image link" / "Social icon" and its alt text) and its address. Clicking a listed link selects it on the canvas and closes the popup. The popup closes with OK, the × button, Escape or a click outside it, and it follows light and dark mode.
- **What counts:** `example.com` and any subdomain such as `www.example.com`, in any letter case, with `https://`, `http://`, `//` or no prefix, and `mailto:` addresses at `@example.com`. Look-alike addresses such as `notexample.com`, `myexample.com` or `example.com.other.net` are not blocked. Picture addresses (`src`) are not checked, only links.
- **Same check everywhere:** the </> toolbar button, Copy HTML / Copy body in the Ctrl+K command list, and the Copy HTML button inside an already open copy dialog.
- **After fixing:** once every `example.com` link is changed to a real address or removed, both buttons work as before.
- Tests: new `t_example_links` (43 checks). Older tests that open the copy dialogs on default blocks or samples still using `example.com` now give those links a real test address first (`real_links`). Full suite 705/705.
- **Previous version:** tag `pre-example-link-check-2026-12-17` and branch `archive/pre-example-link-check` (commit c54ffd2).

# Margin and padding: a typed number now counts as pixels (16 Dec 2026)

- **The bug:** in Edit > Margin / Padding (and Border radius), the unit box next to each side shows "-" while that side is 0, auto or empty. Typing a plain number such as `20` then saved it without a unit (`margin:0 auto 20 auto`, `padding:20 20 20 20`). Browsers ignore a length without a unit, so nothing moved: a button stayed flush against the block below it, and padding on its column did nothing either.
- **The fix:** a plain number other than 0 typed into a Margin, Padding or Border radius side is saved as pixels (`20` becomes `20px`). Values that already have a unit, `0`, and keywords such as `auto` are kept as typed. Line height still accepts a plain number such as 1.6.
- **Export and Outlook:** unchanged. A button's top or bottom margin is exported as a spacer row, which Old Outlook also shows, and column padding is kept. Pasting the export back keeps the spacing.
- Tests: new `t_button_spacing` (20 checks) with the reported email as `test/fixtures/button_flush_export.html`. Full suite 662/662.
- **Previous version:** tag `pre-button-spacing-fix-2026-12-16` and branch `archive/pre-button-spacing-fix` (commit fe08964).

# Editor fits every screen size (8 Dec 2026)

- **Editor UI only.** Nothing about the exported email changed (export, Fixed 600px and the Salesforce template are untouched).
- **1440p (2560x1440) looks exactly as before:** the screenshots are pixel-identical. Every size in `css/app.css` is now a multiple of `--ez-u`, which is 1px up to 2560 wide and then grows with the window, so on a 3840x2160 screen the interface is 1.5x (panel 420px, bigger text and buttons) instead of tiny. The email on the canvas keeps its true 600px size.
- **Laptops (1280 to 1536 wide):** the top bar fits on one row (it was two, with the tip text pushing Title/Lang down). The tip now lives in the tooltip of the EzBuilder name. Buttons are a little tighter under 1500px.
- **Old Outlook preview:** its width follows the window (300 to 380px). Under 1200px it floats over the editor instead of squeezing the canvas below 600px, and the Email check sheet docks beside it.
- **Small windows (1100px and under):** the top bar stays on one row and scrolls sideways, so every button is still reachable.
- **About 900px and under:** the Settings / Blocks / Layers column is a drawer. The four tab icons stay in the corner; tap one to open its panel, tap it again or the email to close. The tool buttons row scrolls sideways if it needs to.
- **Dialogs:** Paste HTML, My blocks and the other sheets stay inside the window height (internal scroll) and the picture library stacks to one column on narrow windows.
- **Checked** in headless Chromium at 1280x720, 1366x768, 1440x900, 1536x864, 1920x1080, 2560x1440, 3840x2160, 1024x768 and 800x600: no page overflow, no overlapping controls, canvas and crumbs inside the window.
- Tests: new `t_responsive` (76 checks). Full suite 642/642.
- **Previous version:** tag `pre-responsive-ui-2026-12-08` and branch `archive/pre-responsive-ui` (commit 13bacca).

# Fixed 600px: the whole email is one 600px box on a phone (3 Dec 2026, second fix)

- **Why Outlook on a phone still scrolled:** measured in Chromium at 375px inside the Salesforce template, the 600px email spilled out of boxes that stayed at screen width: our own fluid `width:100%` table around the 600px column, and Content Builder's block table (`stylingblock-content-wrapper`), which the template's phone rule `.email-shell table[width="100%"] { table-layout: fixed !important; }` kept at 375px. The email that zooms correctly (made with the earlier EzBuilder) has no fluid wrapper and its template has no `table-layout:fixed` rule, so every box around it grows to 600px and the app zooms one 600px email.
- **Export:** the fixed column is now a bare centered 600px table (no 100% table around it). Top-level 1-sections use the earlier EzBuilder's pattern: `width:100%; max-width:100%; min-width:600px; table-layout:fixed`, and their non-Outlook rule is `width:100% !important; min-width:600px !important`. The fixed-email style block also sets `table-layout:auto` on Content Builder's block table, so this works with a template that was pasted before this change. No class is repeated on a section any more.
- **Template:** the phone rules add the same `table-layout:auto` for Content Builder's block table. Optional for emails exported from now on (they carry the rule themselves).
- **Paste HTML:** a bare fixed column and these sections round-trip as before; 0d30845 exports still paste.
- Tests: full suite 566/566 (new: no fluid wrapper, section pattern, block table rule, shell and Salesforce block table grow to 600px at 375px, also with the previous template). Not verified in the real Outlook iOS/Android apps.

# Fixed 600px: min-width on each 1-section (3 Dec 2026)

- **Outlook on a phone:** Fixed 600px width was shrinking correctly in Gmail, but Outlook on iOS and Android still scrolled sideways. The 600px wrapper and the per-block min-width pins were not enough: each top-level 1-section still had inline `max-width:100%`, and the fluid `.nl-owN` rules still said `width:100% !important`. Outlook on a phone honors those and will not zoom the email out, so a 600px picture or a pair of 300px columns overflows the screen.
- **What we do now (the method that has worked by hand):** when Fixed 600px is on, every top-level 1-section (a `table[data-nl=section]` that is not nested in another section) gets inline `min-width:600px`, and its `max-width:100%` is cleared (`max-width:none`). Width stays `100%` so Gmail on iOS does not shrink a pixel-width table to the words and park it on the left. The 600px wrapper also gets `min-width:600px`. Those sections are marked `nl-fx-sec` so Paste HTML can take the pins back off (and restore `max-width:100%`). Fluid mode (the switch off) is unchanged.
- **Style rules:** the non-Outlook `.nl-owN` rule for a pinned 1-section is only `min-width:600px` and `max-width:none` — no `width:100% !important`. The small fixed-email style block, and the Salesforce template's phone exemption, reinforce the same pins on `.nl-fixed-600` and `.nl-fx-sec` so a template's `min-width:0` / `max-width:100%` rules cannot undo them. Nested sections are not forced to 600px.
- **Salesforce:** emails already in Marketing Cloud need a fresh Copy body / Copy HTML (or a hand edit of each 1-section). Updating only the template is not enough for Outlook on a phone, which often ignores the style tag and reads the inline styles.
- Tests: `t_fixed600` now checks the inline pins and, at 375px in Chromium, that every top-level 1-section is 600px wide. Full suite 553/553. Not verified in the real Outlook iOS/Android apps.

# Readable block ids, and a map of the code (1 Dec 2026)

- **Block ids:** each new block gets a short, unique id that names its role, for example `text-1`, `button-2`, `section-1` or `hero-1` (a Content over picture section). The number counts up per role in that email. Cloning a block gives the copy a new id, so two buttons never share `button-1`. You can still type a custom id in Settings → Id.
- **Paste HTML of an older email:** ids already on the markup are left alone, including the random ones such as `is03l`. Nothing is added and nothing is rewritten, so a link or a script that pointed at those ids still works. A block you add after the paste gets the next readable id that is not already taken.
- **README:** `README.md` is a short map of the project: what each file does, how export works, and how the ids are assigned.
- Tests: `t_block_ids` (14 checks). The first-version Fixed 600px paste check now compares markup with ids stripped, because a new section has `section-1` and the old fixture does not. Full suite 545/545.

# Content over a picture (1 Dec 2026)

- **Settings > Content position:** this is new for any 1 Section, including the new block. Select the section or its column to see it:
  - **Quick position:** a 3x3 grid that moves the column to a corner, an edge or the center, 24px in from the edges.
  - **Left, Top and Width:** pixels from the section's top-left corner.
  - **Fit height to picture:** sets the section height from the background picture's proportions (600 x 811 gives 811px), including `height=` for Outlook.
  - Under the hood it writes the same parts people stack by hand: a horizontal spacer on the left (and one on the right for the width) and one spacer at the top of the column. Several spacers at the top read as one Top value, so heroes built by hand show their numbers here and keep working.
- **Canvas handles:** with the section or its column selected, a dashed box shows the column.
  - Drag the round handle at its top-left corner to move it; Shift snaps to 10px.
  - Drag the right-edge handle to change the width.
  - Each drag is one undo step.
- **New block "Content over picture" (Email group):** a section with a picture background, a column 300px in and 460px down, and a headline, text and button. Setting its background image fits the height to the picture.
- **Phones (Fixed 600px off):** a section with a background picture, a horizontal spacer and one column now scales like a picture under 620px:
  - the gaps become percents (296px → 49.33%);
  - the height is carried as padding in percent of the width (811/600 → 135.17%);
  - the top spacers turn into padding (489/600 → 81.5%).
  - The copy stays on its spot of the picture; text keeps its size. A hand-built hero gets this too.
- **Phones (Fixed 600px on):** no phone rules; the blocks keep their desktop pixels.
- **Old Outlook:** the same VML picture, and the explicit column widths from the horizontal spacer fix. The Old Outlook preview now ignores media queries, like Word.
- **Paste HTML:** the phone rules and their classes are removed and written again on the next export, so round trips do not grow.
- **Other:**
  - One spacer can be up to 1200px tall (it was 400px, so an 811px picture needed two or three).
  - The top spacer of a positioned column has no editor stripes, so the picture shows.
  - The Fixed 600px switch in Edit > Dimension no longer overlaps its note, and its labels describe the new behavior.
- Tests: `t_content_over_picture` (32 checks), using the stand-in poster `test/fixtures/poster_600x811.png`. Full suite 531/531.

# Old Outlook horizontal spacer, fixed 600px reworked (1 Dec 2026)

- **Horizontal spacer in Old Outlook:** the content cell next to a spacer had no width, so every Outlook-only box and text table inside it was sized for the whole 600px email. The row came out wider than 600, Word squeezed the spacer column away, and the content ended up flush left. Now the cells beside a spacer get the width that is actually left (600 - 296 = 304px) as a `width` attribute and an Outlook-only `.nl-owN` rule, the spacer gets `mso-width-alt`, and the boxes and text tables inside follow that width. Other clients get `width:auto` for that cell, so they lay it out as before. Paste HTML takes all of it back off.
- **Section height:** setting a section's height in Edit only changed its CSS, so a section with `height="150"` still showed 150px tall in Old Outlook after you set 10px. The editor now updates the attribute too, and the export lines up an old mismatch with the CSS height.
- **Paste HTML, background picture on a section:** the Outlook box around a section with a background picture was left behind on paste and the email column was lost. Paste now takes the picture's shape off first, so the round trip is stable.
- **Fixed 600px width (non-responsive), reworked:** the email shrinks to fit the screen like any email, but its blocks keep the desktop layout. When the switch is on:
  - every block container gets `min-width` at its desktop pixels (600px for full width, 300px for a 1/2 column, and so on), inline and in the `.nl-owN` `!important` rules (class `nl-fx`);
  - the column table carries `class="nl-fixed-600"`, with one small rule so a template's phone `max-width` rules leave its blocks alone;
  - columns never stack on phones.
- **Removed from the fixed export:** the `width=600` viewport (it is `width=device-width` again), the body min-width, the Gmail no-wrap line, the page shell and the `:has()` rules.
- **Paste HTML:** emails from the first fixed version and from the new one both turn the switch on. Paste removes the old shell or the min-widths, so they never double up.
- With the switch off, every block exports exactly as before.
- **Salesforce template:** the phone rules skip `.nl-fixed-600` blocks, so a fixed email keeps its columns side by side at 375px. The `:has()` block is gone.
- Tests: `t_fixed600` was rewritten and `t_hspacer_outlook` is new. Full suite 499/499.

# Fixed 600px width (non-responsive) (27 Nov 2026)

- **Where:** click empty canvas (the page). The switch "Fixed 600px width (non-responsive)" is in Settings and in Edit > Dimension, and Ctrl+K has "Fixed 600px width (non-responsive) on/off". It is off by default. While it is on, the toolbar badge reads **600px fixed**. It is saved with the email in this browser and works with undo and redo.
- **Editor:** the page keeps min-width:600px, so the Mobile portrait and Mobile landscape previews stay 600px wide and scroll sideways instead of shrinking.
- **Export (Copy HTML and Copy body):** the email goes in a shell that does not shrink:
  - a 100% page table and its cell with min-width:600px;
  - a `table.nl-fixed-600` column with `width="600"` and width, min-width and max-width at 600px;
  - a no-wrap line hidden from Outlook that Gmail's apps cannot squeeze;
  - `!important` rules for the shell, with `:has()` in its own style tag so a client that cannot read it drops only that tag;
  - in Copy HTML, the viewport becomes `width=600` and the body gets min-width:600px.
- **When it is off,** the export is exactly as before.
- **Paste HTML:** pasting a fixed export (Copy HTML or Copy body) turns the switch on and removes the shell, so nothing doubles across round trips. Pasting a responsive email turns it off.
- **Salesforce template:** `templates/sfmc-template.html` keeps `.nl-fixed-600` (and the Content Builder wrapper, via `:has()`) at 600px under its phone rules. A responsive email still shrinks to the screen.
- **Fixed, Old Outlook:** an aligned or colored line inside a padded cell (the hero has 32px side padding) got an Outlook table as wide as the whole box. With the padding that made the email 664px in Old Outlook. Those tables now subtract the cell padding.
- Tests: `t_fixed600` (39 checks). Full suite 482/482.

# Clean source names (27 Nov 2026)

- The app files (`index.html`, `css/`, `js/`, `templates/`) no longer mention the previous editor at all. The dialog class is now `.ez-mdl-dialog`, and the commands are `ez-get-inlined-html` and `ez-open-import-template`. Code comments describe the behavior directly. Nothing changes in the editor or the exported HTML.
- The earlier notes below still name the previous version, and the tests in `test/` still check that it is never loaded. Neither is part of the app.
- Full suite 443/443.

# Fixes: color fields, Old Outlook line color, button corners (27 Nov 2026)

- **Settings color fields** (social icon background, spacer background, divider line color): the code box, the picker and the recent-color swatches all sat on one row, which squeezed the code box to about 16px so you could not type in it. Now the code box and picker share one full-width row and the swatches wrap on their own row below. Fill fields (social, spacer, background, page) accept `transparent` in any case. It clears the fill, and there is a new "transparent" swatch, the white chip with a red slash. Their empty placeholder reads "transparent".
- **Old Outlook text color:** a line aligned on its own gets an Outlook-only table so Word honors the alignment. That table did not inherit the block's color or font, so after a whole-block color change that line turned black in Old Outlook. The Outlook copy now carries the inherited color, font, size and weight on its cell and `<font>`. Spans with their own color keep it.
- **Button corners:** a button is a table, a cell and a link. With the cell or link selected, radius, fill and border were written to that part only, which left a second shape behind the button. Radius now goes to all three, and fill to the cell and link, whichever part is selected. A button border goes on the link, which the Outlook copy also reads, and is removed from the table and cell.
- Tests: `t_fixes55` (32 checks). Full suite 443/443.

# Salesforce Marketing Cloud template (27 Nov 2026)

`templates/sfmc-template.html` is the Content Builder template for this version. Paste it
in Content Builder > Create > Template > Paste HTML, drop one HTML block into Body Content
and paste EzBuilder's **Copy body** into it. It is kept in this repo and updated with
EzBuilder.

- Kept from the GrapesJS-era template: both tracking tags, the `bodycontent` slot, the
  Content Builder wrapper fixes (`.stylingblock-content-wrapper`, `.camarker-inner`), the
  centered 600px `.email-shell` with its Outlook wrapper, light mode only, and the phone rule
  that shrinks the column to the screen.
- Fixed: the old `img { display:block !important }` turned pictures inside text into their
  own lines; there is no image display rule now. The old
  `table, td { border-collapse:collapse !important }` squared the corners of rounded boxes
  (Icon + text, callouts, buttons); the reset no longer uses `!important`.
- New: on phones, fixed-width boxes (for example a 480px Icon + text) shrink to the screen
  instead of scrolling sideways; `.nl-vbg` Outlook rule as a fallback for VML backgrounds;
  Apple data-detector reset; default font and text color match the editor canvas.
- Removed: duplicated OfficeDocumentSettings/VML blocks, MJML classes (`mj-column-*`,
  `mj-outlook-group-fix`, `mj-full-width-mobile`), campaign styles (`btn-agendar`, `slogan`,
  `force-text`, `bg-light`) and the unused Ubuntu web font.
- Tests: 19 checks render a real Copy body (VML hero, rounded 480px Icon + text, inline image,
  horizontal spacer, social group with 20px spacing, button, divider) inside the template with
  Content Builder's wrapper, at 1280px and 375px.

# Hex colors without "#" (27 Nov 2026)

Like the GrapesJS version, every color field (Font, Background and Border color, page
colors, divider line, horizontal spacer, social plate and button backgrounds) accepts a hex
code typed or pasted without "#".

- `ffffff` and `11223380` get their "#" as soon as the 6 or 8 digits are complete; the caret
  stays where it was. `fff` / `f0a` / `ffff` wait (they may still be on their way to six
  digits) and get the "#" on Enter, Tab or leaving the field. A pasted code is fixed at once.
  Spaces around the code are dropped.
- The color square, the element and the export update together. 8-digit and 4-digit codes
  keep their text, but the email gets the color without transparency (Outlook has none).
- Names (`red`, `white`), `rgb()`, `hsl()` and codes that already have "#" work as before;
  `transparent`, `inherit` and `none` clear the color. Half-typed codes and text that is not a
  color are never written into the email.
- Tests: 22 new checks (typing letter by letter, paste, 3/6/8 digits, names, rgb, Font,
  Background and Border color, divider, button, horizontal spacer, page background, export).

# Image browser upgrade (27 Nov 2026)

The Select Image dialog had no stylesheet rules for its address field or cards, so the
address field kept the browser's default width (about a quarter of its box), and the
preview area had no height, which hid both the picture and its remove button.

- The address field fills its whole box, is focused when the dialog opens, and highlights
  on focus.
- Every card shows a real thumbnail (`<img>`, fitted with `object-fit: contain` on a
  checkerboard so transparent PNGs read clearly), the file name and its pixel size. Images
  that fail to load show "Image unavailable" instead of a broken icon. Images already used
  in the email get an "In email" tag.
- Each card has Preview (eye) and Delete (trash) buttons, shown on hover or keyboard focus.
  Neither picks the image or closes the dialog. Preview shows the picture large with its
  size and address, plus Back, Delete and Use this image.
- Deleting removes the image from the library and is remembered after a reload
  (`ezbuilder-assets-hidden`), including images found in the email. The email itself is
  never changed: a placed image stays where it is. Adding the same address again brings it
  back.
- A filter box appears once the library has 7 or more images.
- Tests: 25 new checks (field width, thumbnails, fallback, preview, delete from the card and
  from the preview, delete of an image in use, persistence across reload, filter).

# EzBuilder standalone v2: studio polish (27 Nov 2026)

Still no GrapesJS, no build step, no network: plain HTML, CSS and JavaScript from file:// or
any web server. Every v1 export guarantee is kept (Outlook tables, VML backgrounds, solid narrow
boxes, valign, horizontal spacers, social spacing, no `src="##"`).

## Direct manipulation on the canvas
- Resize handles: image corner (live px readout, clamped to the column, snaps to full width,
  Shift snaps to 10px, keeps the ratio), spacer height, horizontal spacer width, and the
  border between columns (percent split, snaps to 25/33/50/67/75, never under 10%).
  One drag = one undo step; a click without movement adds none. Width attributes follow
  for Outlook.
- Hover name tag on blocks, a breadcrumb bar under the canvas (`Email › 1/2 Section ›
  Column › Icon + text › Text`) — hover a crumb to outline it, click to select it.
- Drop line is a solid blue line with a label: "Before …", "Into …", "End of email".
- Empty canvas shows how to start (drag, click, or Ctrl+K).

## Faster to drive
- Quick insert / command palette (Ctrl+K or the toolbar): fuzzy search over every block,
  My blocks and commands (undo, redo, copy/paste HTML, preview, Old Outlook, devices, dark
  mode, duplicate, delete, select parent, save block, email check, clear). Arrow keys + Enter.
  Blocks go after the selected block or into the selected column.
- Keyboard shortcuts sheet (`?`), Ctrl/Cmd+D duplicate, Alt+↑/↓ move the block.
- Toasts for save, copy, paste, undo/redo, insert and moves (the status line stays for
  screen readers).

## Email check (preflight)
- Docked, non-modal panel that refreshes as you edit, plus a toolbar badge.
- HTML size meter against Gmail's 102 KB clip (warns at 90 KB); pictures without alt text or
  with file-name alt; data:/SVG/http/placeholder pictures; `#`, javascript:, localhost and
  example.com links (grouped per host); vague link text; missing unsubscribe link; text under
  10px; WCAG contrast (grouped by color pair); placeholder copy; default title; unbalanced
  `{{ }}` merge tags; missing preheader. Click a row to select the element.

## Inspector
- Link toggle for margin and padding (one value on all four sides), on by default when the
  sides already match.
- Color swatches: the colors already used in the email, one click to apply.

## Paste hardening
- Quoted semicolons and braces survive: `content:"a;b{}"` in a style block and
  `font-family:'A;B'` in a style attribute (both used to be split apart).
- Covered by tests: nested MSO conditionals with VML, :hover / @media / CSS variables /
  comments, tables without tbody, inline SVG, broken tags, BOM / CRLF / tabs / accents.

## Reliability and speed
- Saves are debounced (300 ms) and flushed on page hide; a full browser storage shows one
  clear warning and a note when saving works again, never an error.
- Undo history capped at 80 steps; typing in a field is one step.
- Email check and badge run when the browser is idle.
- Measured in Chromium on a 40-block email: export < 400 ms, check < 300 ms, undo/redo
  < 60 ms, style repaint < 16 ms (all asserted by the tests).
- Layout checked at 1280, 1440 and 1920 px; no overflow or overlap; works over http too.

## Tests
`python test/test_standalone.py [ROOT] [SHOT_DIR]` — 345 checks with real mouse drags and
keyboard, 0 console or page errors required.

## Known limits
- Checked in Chromium only; real Outlook, Gmail and Apple Mail still need a test send.
- The first export of some pasted emails tidies their wrapper once (a divider with margins
  gets the 600px Outlook wrapper); every later round trip is byte-identical.

# EzBuilder standalone: review fixes (27 Nov 2026)

No GrapesJS. Plain HTML, CSS and JavaScript; works offline from file:// or any web server.
Checked against EzBuilder1911c (the GrapesJS version) block by block, field by field, and by
pasting real emails from it.

## Fixed
- Clicking a link or button in the canvas opened the linked page inside the editor and
  replaced the email. Links never navigate now, in the canvas or in the Old Outlook pane.
- Preview had no way back (every button was hidden). It now shows an exit button and Esc
  leaves it; blocks can't be selected, edited or dropped on while previewing.
- Pasted `<style>` rules were not written onto the elements in the export (GrapesJS did this),
  so pasted buttons lost their color in Gmail/Outlook. They are now inlined by specificity;
  @media and other rules stay in a style block, and values keep their written form (#e11d48,
  not rgb()).
- A no-break space in a thin color cell or spacer was dropped on paste, which can collapse it
  in Outlook. Kept now.
- Clicking a paragraph in a pasted email selected the whole cell. Text boxes are selected
  directly again; social icons, buttons and images pick the right element.
- Drops could land inside a table row, a button, a social icon or a spacer cell. Not any more.
- New sections exported their "drop blocks here" starter text into the email. Sections are
  empty 150px columns, like the GrapesJS version (1/3 columns are 33.3333%).
- Icon + text used an SVG icon, which Gmail and Outlook don't show. It uses the original PNG.
- Text block, Hero and Testimonial now match the GrapesJS markup.
- The inline image field added a picture on every key press. It applies on Enter now.
- The Layers eye wrote display:none into the exported email. It hides in the editor only.
- Aligning a table or picture left/right could make the next block float beside it
  (float:none is written, as GrapesJS did).

## Added back (were in the GrapesJS version)
- Toolbar: Fullscreen, Copy HTML, Paste HTML, Toggle images (never writes src="##" into the
  export or the saved project), with tooltips.
- Rich text toolbar on double-click: bold, italic, underline, strikethrough, link, and an image
  at the cursor. Inline images keep their shape when resized and have Link and Baseline align.
- Double-click a picture to open the image library; the Image block opens it on drop.
- Vertical align for sections and columns; Id and Title on blocks.
- Divider settings work on dividers pasted from the GrapesJS version too.
- Layers can be dragged to reorder.
- Keyboard: Ctrl+C / Ctrl+V for blocks, w/s/a/d to move the selection, Esc.

## Tests
- `test/test_standalone.py` (Playwright, Chromium): real clicks, drags and typing; fails on
  any console or page error. Run: `python test/test_standalone.py <folder with index.html>`.
- `test/check.js` (Edge harness) now finds index.html next to it instead of E:\EzBuilder\...,
  and expects empty sections and the original Text block.
