# Changelog

## 0.4.1

- Register conversations on `SessionStart` and rebind an open pane when `open_console` supplies an explicit conversation ID.
- Browse up to 30 runs in Live Monitor by session, project or workspace-wide scope. New jobs switch the timeline to live activity. Browsing an older run during the same job keeps your selection until you switch back or another job starts.

## 0.4.0

- Each Antigravity conversation gets a stage board. The monitor and history support session, project and global views. The global sidebar starts with all projects.
- Added idle and total runtime thresholds, live process and silence indicators, warning events, ten-minute snooze and optional process-group termination.
- The default policy warns after 10 minutes of silence or 30 minutes of runtime. Saved total limits remain in effect. Set either limit to zero to disable it.
- Existing untagged runs remain available in project and global history. Existing board.json remains available to legacy callers.
- Added regression tests, bilingual documentation, an architecture diagram and the MIT license. Portable archives omit local handoff files.
