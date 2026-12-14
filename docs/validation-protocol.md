# Validation protocol

Automated checks and user tests are different records. This file describes the checks. It does not contain user-test results, because none have been run for this build.

## Software checks

From `liwalegacy/`:

```bash
pytest
python -m agents.evaluate
pytest test_mcp.py
```

`pytest` covers the commission decisions, the HTTP walk from request to quote to acceptance to a repeat that stays an inquiry, the rules agent, review approval, and the MCP client. `agents.evaluate` prints a rules-only score for twelve synthetic sentences. It must not be described as a live model score.

The worked example remains: batch 8 with 2 already reserved, a request for 3, a quote of 15000 fils per unit (45000 total), one reservation, and a later request for 4 that cannot be accepted on the remaining 3.

## What a user test still has to capture

Two people in the UAE each operate the role themselves. Record a participant code, that they are UAE-based, their role, the date, the steps, whether they finished, how long it took, what confused them, and their written feedback. Separate consent for a recording. Do not put names in the public repository. Watching someone else click is not a test.

No payment is required. Say that the batch, the quote, and the acceptance are synthetic.

## What this build does not claim

No time-on-task comparison between manual entry, rules, and a live model has been measured. No regional income, partnership, or environmental result is claimed.
