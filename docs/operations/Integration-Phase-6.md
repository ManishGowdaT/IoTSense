# Integration Phase 6 — reports and notifications

The integrated analytics panel now exposes one-hour, 24-hour and seven-day ranges, five-minute/hour/day aggregation and physical/simulation source filters. Room selection scopes the report. Changing room or report filters clears the old report and invalidates outstanding result generations.

Report pagination retains one fixed UTC window for subsequent pages. CSV export uses the loaded report's exact window and selected filters. Export is disabled until a report has loaded, which avoids exporting a different rolling window from the displayed report. Report pages can be loaded incrementally. Reading history also supports incremental pagination with a fixed query window.

In-app notification preference and read actions continue using existing authenticated APIs. The preferences panel now displays the server's delivery note so stored quiet-hours settings and immediate in-app behavior are clear. Email delivery remains a separate configured extension.

## Verification

Frontend TypeScript and Vite build passed. Six targeted backend analytics/notification tests passed. They cover scoped reports, aggregation/export behavior and persistent notification preference/read behavior. Running-browser verification of the new controls, larger paginated datasets and CSV reconciliation still requires an integrated acceptance run.

Files changed are frontend/src/features/live/PersistedWorkspace.tsx and this report. Existing backend contracts are reused. Numeric scores continue to require approved calibration and bands from Phase 4.
