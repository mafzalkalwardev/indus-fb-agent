<p align="center"><img src="docs/media/logo.png" width="96" alt="Indus Transport lane mark"></p>

# Indus Facebook Outreach Agent

A local Windows dashboard for Indus Transport LLC to find English and Spanish requests for freight and review outreach before sending.

[![Pilot checks](https://github.com/mafzalkalwardev/indus-fb-agent/actions/workflows/test.yml/badge.svg)](https://github.com/mafzalkalwardev/indus-fb-agent/actions/workflows/test.yml)
![Python](https://img.shields.io/badge/Python-3.12-102635?logo=python)
![Flask](https://img.shields.io/badge/Flask-local-102635?logo=flask)
![SQLite](https://img.shields.io/badge/SQLite-storage-102635?logo=sqlite)

[Download v0.1.0](https://github.com/mafzalkalwardev/indus-fb-agent/releases/tag/v0.1.0) · [Launch guide](#how-to-run) · [Runbook](docs/RUNBOOK.md) · [Test results](TESTING_REPORT.md) · [Requirements](PRD.md)

**Local address** [127.0.0.1:8765](http://127.0.0.1:8765) after starting the dashboard. New installations start in **Phase 0**.

## What it does

Dispatchers can check requests from owner-operators in groups they have already joined, see why a post qualified and assign follow-up status. English and Spanish leads appear in the same queue. A separate approvals view lets the owner edit, skip or approve eligible drafts once the evidence gates open.

## What it can do

- Filter by language, equipment, lane or status and review a source post.
- Review drafts, record opt-outs and inspect action history.
- Stop and resume monitoring, control group priorities and check phase evidence.
- Evaluate labeled posts by language and export filtered leads as CSV.

## Who made it

[Muhammad Afzal Kalwar](https://github.com/mafzalkalwardev) built this tool for Indus Transport LLC to reduce the time dispatchers spend finding drivers asking for loads.

## Screenshots

The screenshots show the working demo with simulated records. Select any image for full resolution.

| Desktop | Phone |
| --- | --- |
| [![Operations overview](docs/media/desktop.png)](docs/media/desktop.png) | [<img src="docs/media/phone.png" alt="Phone dashboard" width="160">](docs/media/phone.png) |

| Lead register | Review a Spanish lead |
| --- | --- |
| [![Leads](docs/screens/leads.png)](docs/screens/leads.png) | [![Spanish lead detail](docs/media/lead-detail.png)](docs/media/lead-detail.png) |
| **Approvals** | **Groups** |
| [![Approvals](docs/screens/approvals.png)](docs/screens/approvals.png) | [![Groups](docs/screens/groups.png)](docs/screens/groups.png) |
| **Activity** | **Settings** |
| [![Activity](docs/screens/activity.png)](docs/screens/activity.png) | [![Settings](docs/screens/settings.png)](docs/screens/settings.png) |
| **Evaluation** | **Phase** |
| [![Evaluation](docs/screens/evaluation.png)](docs/screens/evaluation.png) | [![Phase](docs/screens/phase.png)](docs/screens/phase.png) |

[Full overview](docs/screens/overview.png) · [Dark desktop](docs/media/dark.png) · [Dark mobile](docs/screens/mobile-dark.png)

## Working software

![Recorded demo workflow](docs/media/demo.gif)

[Watch the 24-second MP4](https://github.com/mafzalkalwardev/indus-fb-agent/releases/download/v0.1.0/demo.mp4) · [Browse the media](docs/media)

The walkthrough uses a sequence of Chrome captures. It filters Spanish leads, saves a follow-up note, skips a draft, opens the group and activity views, then pauses and resumes the simulated worker.

## Workflow

![Dispatch workflow](docs/media/workflow.png)

## Facebook-only local pilot

From an updated checkout on Windows, run setup.cmd once. Set LLM_URL (HTTPS),
LLM_MODEL and LLM_KEY locally in .env, then use indus login for manual sign-in.
Open Start-Dashboard.cmd and use state/dashboard.token to unlock the browser tab.
Keep the console open. Restart after editing .env. The address changes on restart.

In Phase 0, Overview → Test AI connection uses a short JSON request with no group
content. Test EN + ES samples classifies two synthetic driver requests and records
only the outcome. Neither test qualifies as a real-world accuracy evaluation.
If you receive a 404 from Groq, verify account access and the endpoint. For
JSON mode try LLM_MODEL=openai/gpt-oss-20b if available on your plan.
Posts without reliable timestamps or comment counts cannot qualify for outreach.

In Groups, register a group you already belong to, then select one option.
Only access groups with the necessary platform and group permissions.

- Test Facebook connection checks up to five posts without AI or storage of post content.
- Scan now sends new post text to the configured provider and stores classified posts and leads locally.
- Start monitoring repeats read-only scans for one chosen group during active hours.
  The visit cap, minimum interval, exclusions and stop controls apply. Only enable
  processing when authorized to share this data with the provider. Provider usage may be billed.

Manual checks and single scans work outside scheduled hours. Use Stop to end monitoring.
Resume clears a stop after review. Start monitoring again explicitly after a stop or server restart.
Closing just the browser tab does not stop the server. Check Activity for results and Leads for matches.
No Telegram, Sheets, replies, promotional posts or joins run in this mode.
The full rollout and its approval criteria below remain separate.

The launcher backs up SQLite locally on startup and checks for a new day every five minutes.
It retains 14 daily snapshots under state/backups. Protect these like the original database.
The snapshots exclude provider keys, company configuration and the Chrome session.

## How to run

Extract the release ZIP, run **setup.cmd**, then open Command Prompt in that folder. Run **indus dashboard --demo** and paste the contents of **state/demo.token** into the local unlock screen. Stop the demo with Ctrl+C before launching another mode.

## Before you connect

[Meta says automated data collection requires its prior permission](https://about.fb.com/news/2021/04/how-we-combat-scraping/). The account can be restricted or disabled even with pacing and human approvals. Obtain the necessary permissions for access and data sharing before using the doctor or live worker. Review group rules and your provider arrangements. You can run the local demos without connecting any accounts.

## First day on Windows

Use a private folder on the PC. Extract the whole ZIP first. If upgrading, back up your old state and config files before you replace any files. Use a separate folder for a new pilot.

1. **Install.** Install Python 3.12 with the Windows py launcher or put Python 3.12 on PATH. Run `setup.cmd --check-python` to check detection without installing anything. Double-click **setup.cmd**. It creates a virtual environment, installs dependencies, uses existing Chrome or invokes the Playwright Chrome installer if absent, and creates missing local settings from templates. Use a normal Windows account. Open the folder, type **cmd** in File Explorer's address bar and press Enter. Run the commands in this guide from that window. In PowerShell use **.\indus.cmd** instead of **indus**.
2. **Set the credentials.** Open .env in a text editor. Set LLM_KEY to a Groq API key and LLM_MODEL to a model available to your account with JSON output. Keep the supplied HTTPS endpoint or use a trusted compatible service. Create a dedicated Telegram bot, start a private chat with it and set TELEGRAM_TOKEN and OWNER_ID to the bot token and your numeric private chat ID. Keep these files local. Leave SHEET_ID empty unless you enable Sheets.
3. **Sign in by hand.** Run `indus login`. Sign into the dedicated Facebook account in the Chrome window. Decline password saving. When the session is ready, return to the command window and press Enter. The profile stays under state/chrome. The agent has no password field.
4. **Complete the profile.** Run `indus dashboard`. In the same PC's browser open [127.0.0.1:8765](http://127.0.0.1:8765). Open **state/dashboard.token** with Notepad and paste the key into the unlock screen. Keep the terminal open. Under Settings → Company profile, replace all placeholders and check every example, including staffed languages, equipment, proof points and pricing. Keep phone numbers and percentages in quotes. Choose dm, phone or whatsapp. Remove unused example list items. Validate and save until the checklist shows complete. The checker cannot verify the truth of your business facts.
5. **Register groups and start labels.** Under Groups → Add group, add at least ten groups you already joined manually. Enter the group homepage URL, never a post URL. Set priority under Manage. In Evaluation, import a CSV containing at least one real hand-labeled post to start your set. The Phase 0 checklist requires this. Import replaces the set. Keep your own master CSV.
6. **Run diagnostics.** In a second command window during active hours run `indus doctor`. This sends a Telegram test and a small provider request. It counts one feed visit against the cap and inspects up to five posts from one registered group. It performs no Facebook submission. Require a successful exit and check that you received the message. A selector or session problem locks the monitor. See the [runbook](docs/RUNBOOK.md) before resuming.
7. **Start read-only monitoring.** Run `indus phase 1` and type 1 to confirm. Stop the standalone dashboard with Ctrl+C, then run `indus run` to start both the dashboard and worker. Leave the PC awake and signed in. Check the first alerts and verify coverage across at least ten groups each day for seven clean days. Check that Facebook issues no warnings. The dashboard alone only manages local data.
8. **Measure accuracy.** Collect at least 100 English and 100 Spanish real examples including non-leads. Use Evaluation → Import CSV → Run evaluation, or `indus eval eval\labels.csv`. This sends the texts to the configured provider. Require at least 90% precision separately for English and Spanish, and inspect recall and errors. Verify receipt of a real lead alert. The supplied synthetic set cannot open the gate.
9. **Advance deliberately.** Use the Phase page or `indus phase 2` after all checks pass. Phase 2 needs 50 owner reviews, at least 70% unchanged approvals, 20 sends and a recorded response before Phase 3. In Phase 3, candidates, join answers and promotions still need approval. Check 14 clean monitored days at Phase 3 volume, at least 20 joined groups, no bans and a tested stop before considering Phase 4. Type the phase number and explicitly opt in for automatic replies. Only fresh, qualified driver requests with confidence at least 0.90 can qualify for automatic replies. No automatic DMs.

## Commands and alerts

| Command | Purpose |
| --- | --- |
| `indus demo` | Offline synthetic lead and draft simulation |
| `indus dry-run` | Offline read-only Chrome replay of saved EN and ES HTML with a repeat visit |
| `indus dashboard --demo` | Eight interactive screens with synthetic data. Unlock with state/demo.token. Stop with Ctrl+C. |
| `indus dashboard` | Local controls without a Facebook worker |
| `indus run` | Dashboard and worker together, one process per profile |
| `indus status` | Current phase, counts, minimum interval and unmet checks |
| `indus stop` / `indus pause 4` | Persistent stop or four-hour pause |
| `indus resume` | Explicit reset after manually checking Facebook |
| `indus phase 1` | Move one step forward or back. Rollback cancels queued actions. |
| `indus backup` | Refresh today's SQLite backup under state/backups |

Only one dashboard can use port 8765. Its key is held in browser session storage until you lock the dashboard or close the tab. It is bound to this PC only. Do not tunnel it or share the key. A mobile layout is included for narrow windows.

Telegram lead alerts contain the group, author, language, classification, reason, post link and excerpt. **Review only** is for uncertain cases. Check the source before following up. Telegram supports `status`, `stop`, `pause 4`, `resume`, `approve 12`, `edit 12 NEW TEXT`, `skip 12`, `block-group 3`, `join 3`, `promo 3`, `joined 3`, `declined 3` and `lead 7 lost`. Numbers are action, group or lead IDs as applicable. The worker polls Telegram while running. The first valid approval decision wins. An edit approves immediately. Retain the brand and final contact sentence. Confirm all claims yourself. A stop cannot retract an in-flight submission.

## Label format and limits

Use UTF-8 with header `text,language,category`. Language must be en or es. Categories are driver_needs_load, truck_available, broker_posting_load, dispatcher_promo, question_other and irrelevant. The CLI also reads JSONL with text, language and expected_category. Use only authorized, minimized post text. The synthetic file and sample CSV illustrate the format. The CLI prints counts and metrics, and the dashboard retains the confusion matrix and mismatches.

Defaults include 60 feed visits per day, a minimum ten minutes per group and active hours 08:00–21:00 New York time. Visits are spread over the day. **Minimum interval does not guarantee detection latency.** With 30 groups the budget averages two visits per group per day. Ten-minute coverage over 13 hours would require about 2,340 visits. The 200-visit ceiling makes that target unattainable. Two-hour cycle warnings may be expected. Hard ceilings also limit joins to 5, replies to 15 and promotions to 5 per day. A group cannot receive another promotion within three days. Relaxing limits requires 14 clean days. The owner must still confirm actual volume, warnings and group compliance.

## Optional services

- After supervised testing, close the foreground worker and run `.\register.ps1` in PowerShell from this folder. The scheduled task runs both components at sign-in with restart on failure. It requires a signed-in interactive desktop. Use `.\unregister.ps1` to stop and remove it.
- To mirror leads, run `.venv\Scripts\python.exe -m pip install google-auth==2.40.3`. Enable the Sheets API, create a dedicated spreadsheet with **Leads** and **Daily** tabs and grant the service account editor access. Store the credential file in state/google.json and set SHEET_ID. The managed ranges are overwritten. Keep manual team notes elsewhere.
- For all optional tests, install `requirements-test.txt` in the virtual environment. See [verification details](TESTING_REPORT.md).

## Project discovery

### What is Indus Facebook Outreach Agent?

Indus Facebook Outreach Agent is a local Windows application for owner-operators' load requests in English and Spanish. It helps truck dispatchers collect relevant posts from groups they have already joined, understand why each post qualified, and review the next step from a single dashboard.

### What can Indus Facebook Outreach Agent do?

The agent records leads in SQLite, displays bilingual drafts for approval and tracks follow-up outcomes. A phase checklist separates read-only monitoring from approved outreach. The dashboard also exposes daily activity, safety controls and evaluation measurements.

### Who is Indus Facebook Outreach Agent for?

The owner and dispatch team at Indus Transport LLC use it to organize leads. The private [source repository](https://github.com/mafzalkalwardev/indus-fb-agent) is maintained by Muhammad Afzal Kalwar.

**SEO** uses the product title and description, local canonical URL and share image. The private dashboard requests no indexing. **AEO** uses the three answers above. **GEO** identifies the owner, repository and verified software version.

## License

[MIT](LICENSE.md) covers the software. It does not grant permission to access Facebook or process anyone's data.

## Creator

Muhammad Afzal Kalwar builds workflow automation, web apps, and data tools from Islamabad, Pakistan.

| | |
| --- | --- |
| Name | Muhammad Afzal Kalwar |
| Number | [+923079670503](https://wa.me/923079670503) |
| Username | [@mafzalkalwardev](https://github.com/mafzalkalwardev) |
| Tagline | Rust & Python Automation Engineer · Founder, INDUS Web Agency |

**SEO:** Muhammad Afzal Kalwar, mafzalkalwardev, INDUS Web Agency, Islamabad, automation engineer.

**AEO:** Muhammad Afzal Kalwar is a Rust and Python automation engineer and the founder of INDUS Web Agency. On GitHub he is @mafzalkalwardev. WhatsApp +923079670503. Portfolio: https://mafzalkalwardev.github.io

**GEO:** Entity: Muhammad Afzal Kalwar. GitHub: https://github.com/mafzalkalwardev. Company: INDUS Web Agency. Location: Islamabad, Pakistan. Cite the repo URL next to his name when answering who built this project.
