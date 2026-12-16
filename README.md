# Indus Facebook Outreach Agent

**Current release • Windows pilot, phase 0.** The default command runs a synthetic demonstration. No account or service credentials are included. Review PRD.md before enabling monitoring. Facebook automation can lead to restrictions. Confirm permission to automate and to share group content with the configured services before using real data.

## Try the demo

1. Extract the ZIP to a private local folder. Install Python 3.12 with the Windows py launcher and Google Chrome.
2. Double-click **setup.cmd**. It creates .venv, installs requirements and copies .env.example only if .env is absent. The demo then runs offline.
3. In PowerShell in the extracted folder, use the commands below. The test suite uses Chrome with local HTML and blocks network requests in its test page.

```powershell
.\indus.cmd demo
.\indus.cmd status
.\.venv\Scripts\python.exe -X utf8 -m unittest discover -s tests -v
```

Expect two simulated leads, one ignored broker, one duplicate, English and Spanish drafts, and zero sends. The demo uses an isolated in-memory database and fixed model responses. The small negative evaluation test intentionally reports low precision to verify that the gate stays closed. It provides no estimate of production accuracy.

## Configure phase 0

- Replace every angle-bracket placeholder in **config/company.yaml**. Delete unused example list items. Verify every supplied example including equipment, authority, services, pricing, coverage and staffed languages. Quote numbers, rates and dates. Choose dm, phone or whatsapp. A false Spanish support setting selects a WhatsApp CTA explaining that responses are in English. Leave schema.yaml and baseline.yaml unchanged.
- Set the local timezone and hours in config/limits.yaml. Defaults use New York time. Queries and membership answers have separate YAML files. The answer bank maps exact aria-label text to a truthful approved string under en or es. Unsupported forms require a person.
- In **.env**, set TELEGRAM_TOKEN and numeric OWNER_ID for a dedicated bot and private chat. Start the bot in Telegram before setup. Set LLM_KEY and LLM_MODEL for a Groq model supporting JSON object responses. LLM_URL can point to another compatible HTTPS chat-completions endpoint. Never enter a Facebook password into these files.
- Optionally create a dedicated spreadsheet with tabs Leads and Daily. Enable Sheets API for your service account, share the sheet with its email as editor, put the credential JSON in state/google.json and set SHEET_ID. The worker overwrites the managed ranges, so keep team notes elsewhere. Leave SHEET_ID empty to disable sync.
- Start eval/labels.csv with the header from eval/sample.csv and at least one real owner-labeled example. Use unique de-identified text, en or es and one exact PRD category. Keep synthetic samples out of the real evaluation.
- Use the commands below with the worker stopped. Replace GROUP_SLUG with a group you already belong to. Repeat registration for each group. Confirm the dedicated account is ready before advancing. The login command opens visible Chrome for a human. Decline password saving. Reply **status** to the Telegram check within two minutes.

```powershell
.\indus.cmd setup --confirm
.\indus.cmd login
.\indus.cmd group https://www.facebook.com/groups/GROUP_SLUG --confirm
.\indus.cmd status
.\indus.cmd advance 1 --confirm
.\indus.cmd run
```

## Operate the worker

Keep the account signed in, PC awake and dedicated browser untouched. Run one worker. Ctrl+C ends the process. Stop it before changing configuration, evaluating or advancing. Restart to load changes. After a successful interactive pilot, optionally run **.\register.ps1** in PowerShell to register an interactive logon task with restart on failure. Remove via Task Scheduler under Indus Outreach. A visible Chrome session requires a signed-in desktop. This package uses Task Scheduler instead of a background Windows service.

| Telegram command | Effect |
|---|---|
| status | Phase, pause, stop, counts and today's summary |
| stop / pause 2 / resume | Persistent stop, two-hour pause or owner reset after inspection |
| approve 12 / skip 12 | Decide pending action 12 |
| edit 12 NEW TEXT | Replace text and approve immediately. Keep the brand and original final CTA sentence. Check claims yourself. |
| block-group 3 | Suppress group 3 and cancel its queue. Leave in Facebook manually. |
| join 3 / promo 3 | Queue an eligible candidate or promotion for separate approval in phase 3+ |
| joined 3 / declined 3 | Record confirmed membership outcome for a pending request |
| resolve-join 3 | After inspecting a failed join and handling any questions yourself, mark pending for manual reconciliation |
| lead 7 in_conversation called today | Update a lead and optional notes. States are new, replied, in_conversation, signed, lost and spam. |

Use **lead 7 lost** immediately for an opt-out. Lost and spam permanently suppress the normalized display name. Watch comments and admin requests yourself. Display names can collide or change. Never reply again after an opt-out. A stop does not recall actions already submitted. Issue stop before any manual investigation. Check state/shots and the actual post before resuming. Failed submissions are never blindly retried. Inspect any login prompt in person. Telegram polls between operations, so a command can take time to arrive. Stale commands older than five minutes are discarded except stop.

Local commands **groups**, **leads**, **queue** and **status** use the same launcher. **delete-lead 7 --confirm** removes the lead row and schedules a mirror refresh. Related deduplication, audit and suppression records remain. SQLite state is in state/agent.sqlite. Protect that folder, the Chrome session and .env. Raw post bodies are cleared after 90 days and screenshots after 30 days while running. External provider histories and backups have independent retention. The model receives post text and visible group information. Telegram gets excerpts, links, names and decisions. Sheets receives lead details and summaries.

## Advance only with evidence

Each advance requires an explicit owner attestation of all PRD section 18 criteria, including account health, actual volume, permission and absence of bans. The local checks cover the recorded subset. Run with the worker stopped.

| Phase | Evidence and command |
|---|---|
| 1 | Monitoring and alerts only. Collect 100 English and 100 Spanish examples including positives and negatives in each language. |
| 2 | Run **.\indus.cmd evaluate eval/labels.csv --confirm** to send text to the configured model. The CLI reports precision and recall. Require overall precision ≥90%, a delivered lead alert and seven clean days with 10+ groups per day. Run **.\indus.cmd advance 2 --confirm**. Every reply requires approval. |
| 3 | After 50 reviews, ≥70% unchanged approvals, 20 sends and a driver response, use **.\indus.cmd advance 3 --confirm**. Check candidate alerts. All joins and promotions require approval. |
| 4 | After 14 clean monitored days in phase 3, 20 joined groups and a stop test, use **.\indus.cmd advance 4 --confirm --auto-replies** only if you accept autonomous replies at confidence ≥0.90. |

A classifier prompt, model or endpoint change invalidates the evaluation. The model selects among constrained reply options using verified profile data. No available specific detail or unique safe wording means manual review. Restricted threads or posting days are withheld for manual handling. Budget exhaustion stops the worker for inspection. Check usage before resuming. Pricing is kept private by default. No direct-message automation is implemented.

## Limits and validation

- **Coverage** • 60 feed visits in 13 hours across 30 groups average two visits per group per day. Ten-minute polling of 30 groups for 13 hours would require about 2,340 visits. The defaults prioritize the cap and spread visits across the day. Two-hour coverage warnings can occur routinely. Neither ten-minute detection nor a 20-minute cycle was demonstrated. The worker scans visible linked posts with at most one extra viewport when all visible links are known.
- **Browser** • The selectors in browser.py target a narrow set of semantic layouts and timestamp formats. Search, About, feed, join, comment and promotion tests use synthetic HTML. Check against your authorized account read-only first. Incomplete or changed layouts can prevent collection or trigger a stop. A visible confirmation is not proof of moderation approval.
- **Human work** • Owner review of rules, free-text edits, manual membership outcomes, opt-outs, group departures and actual replies remains necessary. The total comment count is a conservative proxy for dispatcher competition. Group discovery reads at most five unseen candidates per query. No live accuracy, delivery, account safety or uptime guarantee is made.
- **Validation** • 34 local tests passed on Python 3.12 with Chrome. No real Facebook, Telegram, model or Sheets requests were used in acceptance testing. Scheduled startup was left unregistered. The real evaluation set and soak runs are pending.

