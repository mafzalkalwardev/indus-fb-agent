# Owner runbook

## Stop first

Use **Stop**, `indus stop`, or send `stop` to the Telegram bot. Check `indus status` in a second terminal. The stop persists across restarts. The task can stay running to receive control commands. For immediate manual intervention, also close the worker with Ctrl+C or stop the scheduled task. A paused worker may restart automatically at the end of the pause. A hard stop requires explicit resume. Commands cannot cancel a request Facebook has already received.

## Checkpoint, login or restriction

1. Leave the worker stopped. Review the last Activity event and the private screenshot in state/shots. If a tab closed before capture, no screenshot may be available.
2. Check the account in person. Use the normal Facebook process to handle a login or identity prompt. Never automate the challenge. For restrictions, respect the notice and resolve it with Facebook. Confirm authorization before returning to monitoring. If the session needs renewal, stop the worker and run `indus login`.
3. Compare Facebook with the Sent actions history. An interrupted submission is marked failed for manual reconciliation. Never resubmit based solely on a missing confirmation.
4. If necessary, use the Phase page to step back one phase at a time, down to Phase 0. This cancels queued sends. Stop the combined process before running a separate doctor. After checking the account, use `indus resume` or confirm the dashboard checkbox. Run diagnostics during active hours. Restart only after the problem is resolved. If a warning involved a group or driver, record the opt-out first.

## Broken selectors or missing posts

Inspect the visible group homepage manually. Confirm the group is joined and its rules permit access. Do not use a private profile or paste live page content into source control. Reproduce the layout with sanitized simulated HTML in tests/fixtures. Update the selector constants, check, extract and Browser.feed in browser.py. Scan and the worker skip individual unreadable cards and log reasons in Activity. A completely unreadable feed stops the run. Check the separate missing timestamp and missing comment counts in Activity. The reader checks parent header links, accessible time labels and explicit dates with time zones. Conflicting times stay unknown. Missing dates and uncertain comment counts prevent qualification. A visible Comment or Comentar control can establish zero only without other count or reply evidence. The pilot may scroll once within a visit when the first screen is readable and short. It still samples at most five posts. When an identified card has no message, the Phase 0 pilot can check it again after the single allowed scroll. A recovered post must still match the original author and post URL. Activity records recovered text without storing the author in the log. A photo or reply alone is not a post body. The pre-comment check still requires complete metadata. Run the offline tests, `indus dry-run`, and a supervised doctor before restarting Phase 1. Doctor only checks one sample and cannot prove continued compatibility.

## Alerts and approvals

- Verify Telegram with doctor. Use a dedicated bot with no other polling client. Check the correct owner chat and network. Telegram failures can delay alerts, including stop notifications. A local CLI stop remains available. Health warnings require a running process. Check Task Scheduler independently if updates disappear.
- Verify each reply against the original post. Edits must preserve the contact sentence. No automation can determine whether every human edit is true. Use Skip whenever uncertain. Replies expire after three hours and promotions and joins after 24 hours. Restricted or unclear promo rules withhold promotion. A manual policy can restrict the automated decision but cannot override a prohibition.
- Membership answers must match preapproved question labels in Settings. The approval card shows the applicable bank. Remove unwanted entries only. New answers require editing the bank and reapproval. An unfamiliar question can leave an incomplete join dialog after the approved join click. Inspect on Facebook, handle it yourself, then use `resolve-join GROUP_ID` if appropriate, followed by `joined GROUP_ID` or `declined GROUP_ID`.
- Manually review driver responses and group admin messages. Mark declines **lost** and spam **spam**, or use **Block author** on the queue. These suppress the normalized display name permanently. Different people can share a name and names may change. Block a group when an admin objects and leave it manually. The agent does not read DMs.
- Dashboard startup clears an interrupted evaluation only when the shared evaluation lock is free. This never resumes the worker. The Evaluation import replaces the labeled set. Keep an offline master CSV. Adding or changing labels invalidates the gate. If already in an outbound phase, roll back before re-evaluating. Model, endpoint or classifier prompt changes also require evaluation. The updated date prompt requires a new bilingual evaluation. Only valid YYYY-MM-DD availability dates are kept. An invalid date becomes null without discarding the classification.

## Keys, storage and recovery

Stop the task and close dashboard terminals. Revoke old provider credentials, update .env and restart. For the dashboard key, close the server, remove only **state/dashboard.token**, relaunch and unlock with the new key. The demo uses a separate key. Keep state, .env, company and answer files private. Never share a screenshot containing a real driver, session or account information.

The worker rotates state/monitor.log at 1 MB and keeps five previous log files. It backs up SQLite daily while running, keeping 14 dated copies. Run `indus backup` before updates. For recovery, stop every process, preserve the current database, then copy a known-good backup to state/agent.sqlite. Use the CLI stop before starting any worker. Inspect phase, approval queue, recent sends and opt-outs against current records. Backups do not include config, browser profile or credentials.

## Export and deletion

Use Leads → Export CSV for the current filtered rows. Protect exported personal data. To delete a lead, stop the worker, verify its ID using `indus leads`, then use `indus delete-lead ID --confirm`. This removes the lead row only. The next configured Sheets sync refreshes the range. Dedupe, audit, suppression and evaluation records remain. Raw post text is cleared after 90 days and screenshots expire after 30 days during cleanup. Separately manage evaluation copies, screenshots, backups, CSV exports, Telegram and provider retention. For full retirement, unregister the task, close all processes, revoke credentials and remove the private local state and external copies under your retention policy. Preserve lawful opt-out records if outreach might resume.

## Release commands

Install requirements-test.txt first. From PowerShell in this directory, run these tasks.

| Command | Result |
| --- | --- |
| ./tasks.ps1 dev | Start the isolated demo on http://127.0.0.1:8765 |
| ./tasks.ps1 test | Run the full offline test suite |
| ./tasks.ps1 lint | Check imports and Python errors with Ruff |
| ./tasks.ps1 build | Archive the committed checkout with Git |

For deployment, extract the Windows release ZIP on the signed-in owner's PC. Run setup.cmd, then indus dashboard --demo for the isolated preview. The live command is indus run after configuration. Credentials stay on that PC. This project requires local Chrome and a private loopback listener. Do not publish the dashboard to a hosted site.
