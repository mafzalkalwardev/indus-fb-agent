# Runtime architecture

The Windows launcher invokes main.py. The dashboard command starts only the Flask application in dashboard.py. The run command starts that application and the worker in the same process. Demo data lives in a separate temporary SQLite file.

The operator unlocks a local browser tab. Requests carry an access token and mutations additionally require a CSRF token. The UI polls the API every five seconds. operations.py validates settings and phase evidence. The CLI uses the same checks.

worker.py coordinates a single visible Chrome profile through browser.py. governor.py enforces timing, phases and contact restrictions. language.py validates provider output. agent.py records posts, leads and approval decisions. channels.py handles Telegram and optional Sheets synchronization. The first valid approval decision updates the pending action. The worker checks eligibility again before submission.

store.py manages SQLite, event history and retention. On a session warning, the monitor persists a stop, attempts a private screenshot and queues a notification. Inspect the account before resuming.

Tests live under tests/. Browser fixtures contain synthetic examples. docs/screens contains only demo captures.
