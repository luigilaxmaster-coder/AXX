# Acts and Code Studio

The shared agent view now exposes the two existing studio hosts independently in Design Lab. The canvas uses their mounted elements with local state. The inspector does not open a real project, activate a debugger, fetch agent profiles or clear unsaved edits.

The first 1440 × 900 capture showed an editor compressed between two sidebars and unrelated appearance controls above the studio. The panel now uses container queries, with the explorer and agent controls still reachable in narrow layouts. Compare the before images with the studio images and the 390 × 844 captures here.

- PASS in Chromium with a controlled Tauri bridge. Run `python scripts/verify-design-lab-editing.py`. Both studio hosts render within their panel and the code editing column occupies at least 80% of the available width in the two sampled Lab layouts. Appearance actions remain scoped to their owner.
- PASS in Chrome with the repository fixture. Run `node 1.AXX/scripts/test-code-studio-ui-e2e.cjs`. Monaco suggestions, selective changes, confirmation, rollback, both themes and horizontal overflow were checked.
- NOT_RUN for a live project in the installed Windows app and physical acceptance.
