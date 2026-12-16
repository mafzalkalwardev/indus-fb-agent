# Verification report

## Verified locally

Windows, Python 3.12, installed Google Chrome, Playwright 1.56.0 and the optional Google Auth test dependency. The starting revision was 7d03530. All 34 original cases passed in this environment before changes. The reported Google import failure was not reproducible with that dependency present. The runtime now imports the service-account module explicitly and only for configured Sheets connections.

The full command was `python -m pytest -q` with requirements-test.txt installed. The result was **120 passed, 0 failed, 0 skipped in 32.13 seconds**.

- The 34 existing tests remain in the suite. New coverage includes 30 English and 30 Spanish synthetic inputs. Model outputs are mocked to exercise classification validation, lead decisions, CTAs and forbidden claims. These are contract tests and do not estimate accuracy.
- Chrome loaded simulated English and Spanish posts and join questions, checkpoint, CAPTCHA, login and blocked pages. A source scan checks the read-only diagnostic and feed methods for write interactions. Later-phase actions remain in separate methods in the same browser module.
- Additional checks cover config ceilings, confidence, contact suppression, group controls, stale decisions, phase evidence, bilingual confusion metrics, lock contention, backup retention and the doctor success and failure paths using mocks.
- Flask and Chrome exercised access control, CSRF, rejection of unsafe limits, stop confirmation, all eight demo views at 320, 768, 1024 and 1440 pixels and narrow dark mode. The [nine screenshots](docs/screens/) contain only synthetic records. The dashboard tests regenerate them. The separate release walkthrough captures twelve running demo states in Chrome. [GitHub Actions](https://github.com/mafzalkalwardev/indus-fb-agent/actions/runs/49703142609) also passed on Linux.
- A clean Windows export ran setup.cmd with Chrome already present and without Google Auth. The CLI demo reported two simulated leads, one broker ignored, one duplicate and zero sends. The separate dry-run replay showed one new English post, one new Spanish post and zero new posts on the repeat visit.
- Local smoke checks started the demo dashboard and combined Phase 0 process on 127.0.0.1:8765. Unauthenticated data requests returned 401. Authenticated stop and resume succeeded. No live Chrome profile was created. SQLite backup succeeded. The unconfigured doctor and phase 1 commands both returned exit code 1 as expected. Doctor detected missing credentials, login and group registration.

## Not verified

No real Facebook session, markup, posting, group membership, rule interpretation, account health, Telegram delivery, provider accuracy, live Sheets access, logon task installation, crash recovery under Windows Task Scheduler or unattended soak was tested. Chrome installation on a machine without Chrome was not exercised. No external messages or Facebook submissions were made during acceptance testing.

## Owner acceptance outstanding

| Phase 1 criterion | Evidence needed |
| --- | --- |
| Seven clean days with at least 10 groups per day | Real monitored coverage and inspection of warning logs |
| At least 90% precision for each language | At least 100 EN and 100 ES owner-labeled real posts including negatives. Gate not met. |
| Real lead alerts reach the owner | Check receipt in the private Telegram chat |
| Zero account warnings | Owner inspection of Facebook and the activity log |

The synthetic data in eval/SYNTHETIC.jsonl is for offline testing only. Do not mix it into the real set. The evaluator rejects the included examples for gate purposes. A passing local test run does not authorize live use or advance the phase.

## Repeat

From the extracted project in Command Prompt, run setup.cmd, then the following commands. Without the optional test requirements, the Sheets integration mock is skipped when Google Auth is absent.

```bat
.venv\Scripts\python.exe -m pip install -r requirements-test.txt
.venv\Scripts\python.exe -m pytest -q
indus dry-run
indus demo
indus dashboard --demo
```
