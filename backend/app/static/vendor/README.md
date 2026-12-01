# Third-party files kept inside the project

HyperSheet does not load code from the internet at runtime. Each library is
stored here with its exact version, so it works on closed networks and only
changes when we decide to upgrade (and test).

| Library | Version | License | Source |
|---|---|---|---|
| AG Grid Community | 36.3.0 | MIT (see `ag-grid-community/36.3.0/LICENSE.txt`) | npm `ag-grid-community@36.3.0`, `dist/ag-grid-community.min.js` |

To upgrade: add the new version in its own folder, point `templates/index.html`
to it, test, then delete the old folder.
