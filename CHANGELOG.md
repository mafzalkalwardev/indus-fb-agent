# Changelog

## Unreleased

- Recognize explicit story messages and recheck delayed post bodies within the same pilot visit. Reject replies and conflicting bodies.

- Allow one extra viewport for short pilot samples while keeping the five-post cap.

- Read additional parent header time formats and report missing dates separately from comment counts.

- Recognize zero comments with clear English or Spanish controls. Treat uncertain counts as unknown.
- Share feed parsing across scans and worker scrolls. Log skipped cards, keep incomplete metadata out of qualification and stop on unreadable feeds.
- Exclude marked user content from warning phrases while preserving stops for system notices and account challenges.
- Keep classifications with invalid availability dates by clearing the date. Re-run bilingual evaluation for the new prompt.
- Recover stale dashboard evaluation state without interrupting active evaluations or clearing a stop.

## 0.1.0

- First packaged private Windows pilot with an eight-view local dashboard.
- English and Spanish lead capture, SQLite history, owner approval queue and staged rollout.
- Added isolated demo and replay modes, diagnostics, backups, recovery controls and launch media.
