# The harness of the Reconciliation Workbench

Shows the Reconciliation Workbench in a browser without a bench, for looking at a change of the page and for screenshots of the documentation. The page script and the components of the app run unchanged; around them stand a stand-in for the desk and a server that answers from invented data. It is development tooling: the app does not import it, Frappe does not build it, and nothing here is real (`bankbote/tests/test_workbench_harness.py` checks all three).

## What is in it

| File | What it is |
|---|---|
| `fixtures.py` | the answers of the server, built by `bankbote/reconciliation/` from invented data in the shape of `views.KEYS`, and the files of the document pane: a PDF, an image and placeholders for the images of parties |
| `build.mjs` | builds `dist/workbench.js` and `dist/workbench.css` from the real entry `reconciliation_workbench.bundle.js` |
| `package.json`, `package-lock.json` | the three tools, pinned exactly: esbuild and Vue in the versions Frappe 16 builds with (its `yarn.lock`), so a style or a template the harness accepts is one Frappe's build accepts, and playwright-core for the screenshots; they are updated by hand when Frappe's change |
| `desk.js` | the stand-in for the desk: `__` with the rows of `translations/de.csv`, the formats, `frappe.call` answered from the fixtures, controls, dialogs and page shortcuts |
| `desk.css`, `icons.svg` | stand-ins for the desk's style sheet (its custom properties and the few classes the page uses) and for the symbols of its icon set that the page names |
| `index.html`, `harness.css`, `frame.css` | the page, what only the harness draws, and the frame beside the desk's own style sheet |
| `serve.mjs` | serves all of it on `127.0.0.1` |
| `shoot.mjs` | takes the screenshots with a headless Chromium and measures the jump between bank transactions |
| `readme.mjs` | takes the pictures of the README under `docs/bilder/`, see [Pictures of the README](../../../docs/development.md#pictures-of-the-readme) |

The fixtures are about forty bank transactions in every group of the list: long names, a description of more than 400 characters with matches in its hidden part, images, initials and category icons (one image is missing on purpose), rows with one, five and twenty candidates, proposals of a rule, three documents that wait to be captured (one on a chart that keeps its rates in Item Tax Templates; one on a chart that keeps them on its templates, with a complete form and what it would book; one on a chart with Item Tax Templates, complete with a rate of 7 % and 19 % on its lines and what it would book, whose supplier is the owner of the row's IBAN while ERPNext's own matching suggested another), a payment of a sales invoice less its early payment discount after the discount's last day, money in and out, rows of a payment service without an IBAN, a possible duplicate, and a held, a reserved and a partly reconciled row. The invoice 4711 of the stationer has an e-invoice whose data says what its print says, at 19 % and 7 %, and every sales invoice has a print of its own, which names its early payment discount where it has one. Every name, bank, account number and amount is invented; the IBANs have a valid check digit and the bank code 12345678.

The server writes nothing: posting, putting on hold and undoing are answered with a refusal, which the page shows where it shows every refusal. A dropped file is answered with the first waiting document of the fixtures; the complete form is answered with its preview. A choice of several invoices shows the preview of the first.

## Running it

Python 3.14 with the app importable (the virtual environment of [Development](../../../docs/development.md#the-app)), Node 24 and, for the screenshots, a Chromium.

```bash
cd bankbote/tests/workbench_harness
npm ci                                               # esbuild, Vue and playwright-core, pinned in package-lock.json
(cd ../../.. && .venv/bin/python -m bankbote.tests.workbench_harness.fixtures bankbote/tests/workbench_harness/dist)
node build.mjs
node serve.mjs                                       # http://127.0.0.1:8765/?lang=de  (or ?lang=en, &delay=300)
```

Screenshots, in a folder outside the repository:

```bash
node shoot.mjs --out /tmp/workbench                  # German and English at 1800×916, 1440×900 and 1280×720
node shoot.mjs --out /tmp/workbench --lang de --sizes 1800x916 --only overview,chosen,measure
nix shell nixpkgs#chromium -c node shoot.mjs --out /tmp/workbench    # where no Chromium is installed
```

`shoot.mjs` builds the bundle again, starts the server and one browser and stops both when it ends. It finds `chromium` on the `PATH`, or takes `--chromium <path>` or the variable `CHROMIUM`. Each scenario of `SCENARIOS` in `shoot.mjs` is one state of the page (a row of each kind, a chosen candidate, one chosen of twenty, an open description, dragged separators, the large document, the capture form) and one file `<language>-<size>-<scenario>.png`.

`measure` selects five bank transactions with candidates one after the other, from a short text to the longest and one of a payment service, and writes where the heading of the candidates stands within the pane for each, how tall the rows of the list are and how wide the panes are, to `measurements.json`, with a crop of the pane per row. The spread of the heading is what a person sees move.

## The desk's own style sheet

`desk.css` and `icons.svg` are close to the desk, with the fonts of the machine instead of the desk's. For screenshots that look like a site, give the assets of a bench: its style sheet, fonts and icons then replace the stand-ins.

```bash
node shoot.mjs --out /tmp/workbench --assets ~/frappe-bench/sites/assets
node serve.mjs --assets ~/frappe-bench/sites/assets
```

The folder needs `assets.json` with the entry `desk.bundle.css` and `frappe/` as `bench build` leaves them. The frame (`frame.css`, and the same in `desk.css`) leaves the room beside the page that a site's desk takes, 295 pixels with the scroll bar, so that the panes are as wide as on a site: in a window of 1600 pixels 300, 494 and 483 pixels by default.
