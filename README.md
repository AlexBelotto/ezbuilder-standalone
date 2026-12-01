# EzBuilder Standalone

A visual editor for HTML emails. There is no build step and no third-party
library: open `index.html` in a browser (or the live copy at
https://alexbelotto.github.io/ezbuilder-standalone/), edit, then use
**Copy HTML** or **Copy body**. Work is saved in this browser. The app runs
from a `file://` page as well as over HTTP.

Blocks sit in a 600px column. **Copy body** is meant to be pasted into a
Salesforce Marketing Cloud HTML block, inside the wrapper template in
`templates/sfmc-template.html`.

## What each file does

| File | Role |
| --- | --- |
| `index.html` | The shell: toolbar, canvas iframe, Settings / Blocks panels. |
| `css/app.css` | Styles for the editor chrome, not for the email itself. |
| `js/blocks.js` | The catalog. Each block is an HTML string dropped onto the canvas as-is. |
| `js/editor.js` | The canvas: selecting, typing, Settings, drag and drop, undo, and readable block ids. |
| `js/mail.js` | Paste HTML, Copy HTML, Copy body, and the Outlook / phone export rules. |
| `js/studio.js` | Ctrl+K, Email check, keyboard shortcuts, and toasts. |
| `templates/sfmc-template.html` | The Salesforce Content Builder wrapper used with Copy body. |
| `test/` | Playwright checks. They are not part of the app. |

The email on the canvas is a normal HTML document inside the iframe. Colors,
fonts and widths are written on the element they belong to. `js/mail.js` reads
that document and writes the extra markup old Outlook and some phone clients
need (VML background pictures, pixel widths next to a horizontal spacer,
`min-width` when **Fixed 600px width** is on, and so on). Those extras are
taken off again on Paste HTML, so a round trip does not grow the email.

## Block ids

New blocks get a short, unique id that names their role, for example `text-1`,
`button-2`, `section-1` or `hero-1`. The number counts up per role in that
email. Cloning a block gives the copy a new id, never a duplicate.

Emails pasted in from an older version keep the ids they already have,
including the random ones such as `is03l`. Nothing is rewritten and nothing
is added, so existing links or scripts that point at those ids still work.
A block you add after that paste gets the next readable id that is not already
taken (`text-1` is fine next to `is03l`).

You can still type a custom id in Settings → **Id**.

## Tests

From a checkout, with Playwright installed:

```
python test/test_standalone.py
```

The suite also lives in the nearby `ezb-test` folder used during development;
keep `test/test_standalone.py` in this repo in sync with it.
