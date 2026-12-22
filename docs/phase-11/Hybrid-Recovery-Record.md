# Phase 11 Hybrid Recovery Record

**Recorded:** 22 December 2026  
**Status:** Software recovery changes implemented; full phase acceptance remains pending.

## Confirmed software gap

The USB gateway opened the configured serial port once. A serial open/read exception stopped the serial-reader thread and set the shared stop event, which also stopped the API sender. This prevented USB reconnect recovery and could interrupt queued HTTP delivery while the device was unplugged.

## Changes

- `gateway/run.py` retries serial open/read failures with interruptible exponential backoff from 1 second to a 30-second cap. USB failures leave the sender running and do not remove queued readings. A new serial record resets the retry interval.
- Existing HTTP delivery retries remain capped at 60 seconds. The sender acknowledges an outbox row only after a successful API response whose sequence matches the queued item.
- `gateway/tests/test_run.py` covers serial reopen after disconnect and retry after a transient API outage.
- `gateway/tests/test_outbox.py` covers an unacknowledged row surviving a gateway restart and being acknowledged after recovery.

## Verification

- Gateway tests: **24 passed** using `py -3 -m unittest discover -s gateway/tests -v`.
- GitHub Actions run **#55** passed the gateway job, including gateway tests and dependency audit, on the final Phase 12 software commit.
- Focused Ruff undefined-name checks passed. Full Ruff reports five existing findings in unchanged code: two `TRY004` warnings in `gateway/run.py` and three `SIM117` warnings in existing configuration tests. They are outside this recovery change and were left untouched.
- `git diff --check` reported pre-existing trailing whitespace in the user's modified `docs/phase-11/Implementation-Record.md`. That file was not changed as part of this implementation.
- No live API, physical USB disconnect/reconnect, ESP32, database, or deployment checks were run. No firmware upload was performed.

## Acceptance gate

Phase 11 remains **partially implemented and not accepted**. Local and CI software contract tests confirm gateway retry and queue durability. Physical serial disconnect/reconnect, live API outage recovery, process restart against the user's retained local outbox, and device-to-database replay still require environment-level verification. Earlier phases' open acceptance gates also remain open.
