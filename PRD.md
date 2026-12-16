# PRD: Indus Facebook Outreach Agent

**Product:** Facebook group lead-generation agent for Indus Transport LLC (truck dispatch)
**Owner:** Muhammad Afzal K. (INDUS Web Agency / Indus Transport LLC)
**Status:** Draft v0.1 (planning)
**Last updated:** 2026-12-15

---

## 1. Summary

Indus Transport LLC sells dispatch services to truck drivers and owner-operators. Many of them ask for loads in Facebook groups, in English and Spanish. This product is a browser-automation agent (Playwright) that finds relevant groups, joins them, watches the feed for drivers who need loads, writes the first reply in the driver's language, posts approved promotional content in groups that allow it, and logs every lead for follow-up.

The agent drafts and a human approves. It is rolled out in phases, so the account is never put at risk before lead quality is proven.

## 2. Problem

- Drivers who need loads post in Facebook groups all day. The first dispatcher to answer usually gets the lead.
- Finding groups, joining them, watching feeds and replying by hand is slow and inconsistent.
- Half the audience writes in Spanish, and replies must feel natural in both languages.
- Mass-joining and mass-posting by hand or with naive bots gets accounts restricted, which would cost the business its channel.

## 3. Goals

| # | Goal |
|---|------|
| G1 | Surface every relevant "driver needs a load" post in joined groups within 10 minutes of it appearing. |
| G2 | Produce a high-quality, language-matched first reply for each qualifying post. |
| G3 | Grow the number of relevant joined groups (EN + ES) steadily without tripping platform limits. |
| G4 | Publish compliant promotional posts in groups that allow them. |
| G5 | Capture every lead (post link, author, need, status) in one place and alert the owner. |
| G6 | Keep the Facebook account healthy: zero checkpoints or restrictions caused by the agent. |

## 4. Non-goals (v1)

- No automatic direct messages to strangers.
- No commenting on posts that are not clearly load-seeking.
- No bypassing CAPTCHAs, identity checks, or login challenges. The agent stops and alerts a human.
- No scraping of private profile data beyond what is shown on the post (author name, post text, link).
- No Instagram, X, or other platforms.
- No payments, contracts, or load booking. The agent only generates leads.

## 5. Users

- **Owner/operator (Afzal):** configures the company profile, approves drafts, handles leads.
- **Dispatch team (optional):** receives lead alerts and follows up. Includes any Spanish-speaking dispatcher.
- **End leads:** truck drivers and owner-operators in Facebook groups.

## 6. Success metrics

| Metric | Target (first 60 days) |
|---|---|
| Qualified leads detected per week | 50+ (tune after phase 1) |
| Classification precision (post is truly load-seeking) | ≥ 90% on a hand-labeled sample |
| First-reply approval rate (drafts approved unedited) | ≥ 70% |
| Reply-to-conversation rate (driver responds or DMs) | ≥ 15% |
| Conversations to signed drivers | tracked, no target until baseline |
| Account restrictions / checkpoints | 0 |
| Groups joined (relevant, active, promo-tolerant) | 30+ |

## 7. Scope and phases

| Phase | Name | What runs | Posts anything? |
|---|---|---|---|
| 0 | Inputs | Company profile finalized, account ready, tooling set up | No |
| 1 | Read-only monitor | Feed scanning and classification in groups the owner already joined | No |
| 2 | Draft replies | Drafts first replies; owner approves each one | Yes, after approval |
| 3 | Posts and joins | Group discovery, join requests, promo posts, all behind approval | Yes, after approval |
| 4 | Limited autonomy | Auto-send replies to high-confidence load-seeking posts; posts and joins stay approved | Replies only |

Each phase has acceptance criteria (section 18). We do not move on until they pass.

## 8. Functional requirements

### FR-1 Company profile
- A single `company.yaml` holds all business facts used in drafts (schema in section 9).
- The agent must not state anything that is not in the profile. Missing facts mean "ask the owner", never invent.
- Profile changes take effect on the next run without code changes.

### FR-2 Account and session
- Uses one dedicated Facebook account, logged in once by a human in a real, visible Chrome window.
- Session persists in a Playwright persistent browser context (user data dir) on the owner's always-on Windows PC.
- The agent never stores or types the account password.
- Any login prompt, checkpoint, CAPTCHA, "confirm it's you", or "action blocked" notice triggers the kill switch (FR-12).

### FR-3 Group discovery
- Searches Facebook groups with an editable bilingual query list (section 10).
- For each candidate group collects: name, URL, member count, privacy (public/private), posts-per-day estimate, language, and the rules text if visible.
- Scores each group (section 10) and stores it with a status: `candidate`, `queued`, `joined`, `pending`, `rejected`, `banned_promo`, `left`.
- Never joins a group scoring below the threshold.

### FR-4 Rules reader
- Reads each group's rules and "About" text before joining and again before posting.
- An LLM classifies: promotion allowed / allowed in designated thread or on specific days / forbidden / unclear.
- `forbidden` or `unclear` means no posts. Replies to load-seeking posts are still allowed only if the rules do not ban solicitation in comments.
- Rule check results are stored with a timestamp and refreshed every 14 days.

### FR-5 Joining
- Sends join requests from the queue within the daily cap (section 12).
- Answers membership questions from a pre-approved answer bank in the group's language, truthfully and without fake claims. If a question is not covered, the request is sent to the owner and the join waits.
- Tracks pending requests and does not re-request after a decline.

### FR-6 Feed monitor
- Visits each joined group's feed on a rotating schedule, with more frequent visits to high-yield groups.
- Collects new posts only: post URL, author display name, text, timestamp, language, and the existing comment count.
- De-duplicates by post URL.
- Never scrolls beyond what is needed to see unseen posts.

### FR-7 Post classification
- An LLM labels each post with the schema in section 11.
- Only `driver_needs_load` with confidence ≥ 0.8 becomes a lead eligible for a reply. Lower confidence goes to the owner as "review".
- The agent skips posts that already have many replies from dispatchers, posts older than the freshness window (default 6 hours), and posts from authors already replied to in the last 14 days.

### FR-8 Reply drafting (first comment)
- Writes a short reply in the post's language (English or Spanish), following the content rules (section 13).
- Uses details from the post (equipment, origin, availability) so it reads as human and specific.
- Varies wording across drafts. Two drafts in the same group within 24 hours must not be near-duplicates (similarity check).
- Includes one clear call to action (DM, phone, or WhatsApp number from the profile).
- Phase 2+: draft goes to the owner for approval. Phase 4: auto-send only for confidence ≥ 0.9.

### FR-9 Promotional posts
- Template library per language (section 13), with placeholders filled from the profile.
- Only posts in groups whose rule check allows it, no more than once per group per 3 days (configurable), and never the same text twice in a row in a group.
- Always sent through approval.

### FR-10 Approval workflow
- Each pending action (reply, post, join with a non-standard answer) is sent to the owner on WhatsApp or Telegram with: group, post link, post text (truncated), draft, and buttons or commands: `approve`, `edit <text>`, `skip`, `block-group`.
- Pending items expire after 3 hours (replies) or 24 hours (posts) and are marked `expired`.
- All decisions are logged for later tuning.

### FR-11 Lead log and alerts
- Every qualified post becomes a lead record (section 14), stored in SQLite and mirrored to a Google Sheet.
- Instant alert for each lead and a daily summary: new leads, replies sent, responses, groups joined, restrictions.
- The owner can mark lead status: `new`, `replied`, `in_conversation`, `signed`, `lost`, `spam`.

### FR-12 Safety controls and kill switch
- Hard stop (all automation paused, owner alerted) on: login or checkpoint page, CAPTCHA, "you're temporarily blocked" message, unexpected page structure on three consecutive attempts, or any action rejected by Facebook.
- Manual `stop` and `pause <hours>` commands from WhatsApp or Telegram.
- After a hard stop, nothing resumes until the owner sends `resume`.
- Global daily caps and per-group cooldowns enforced in one place (the Rate Governor), not scattered through the code.

### FR-13 Observability
- Structured logs of every page action (timestamp, group, action, outcome).
- Screenshots on every failure and every sent comment or post (retained 30 days).
- Health ping to the owner once a day, and an alert if the agent has not completed a monitoring cycle in 2 hours during active hours.

## 9. Company profile schema (`company.yaml`)

All fields below must be filled in by the owner before phase 2. Values in `<>` are placeholders.

```yaml
company:
  legal_name: "Indus Transport LLC"
  brand_name: "<name drivers will see>"
  mc_number: "<MC#>"
  dot_number: "<DOT#>"
  founded: "2025-06"
  location: "<city, state>"
  website: "<url or none>"
contact:
  phone: "<number>"
  whatsapp: "<number>"
  email: "<email>"
  preferred_cta: "dm | whatsapp | phone"
  hours: "<days/hours and timezone>"
services:
  - "Load booking / dispatch for owner-operators"
  - "<paperwork, invoicing, broker negotiation, etc.>"
pricing:
  model: "<percent of gross | flat weekly | other>"
  rate: "<e.g. 5%>"
  disclose_in_public_posts: false   # true means mention price up front
equipment_supported: ["dry van", "reefer", "flatbed", "box truck", "<...>"]
lanes_or_regions: ["<states or regions you can serve>"]
languages:
  - code: en
    support_available: true
  - code: es
    support_available: true     # set false if no Spanish-speaking dispatcher
proof_points:                   # only true, checkable claims
  - "<e.g. years of experience>"
  - "<e.g. broker relationships, number of drivers served>"
differentiators: ["<what really sets you apart>"]
claims_forbidden:               # the agent must never say these
  - "guaranteed income"
  - "guaranteed loads"
  - "<anything you cannot back up>"
requirements_for_drivers: ["active MC/authority", "insurance", "<...>"]
tone:
  en: "friendly, direct, professional, short"
  es: "cercano, directo, profesional, corto"
blocked_words: ["<words to avoid>"]
```

## 10. Group discovery and scoring

**Search queries (editable list, examples):**

- English: `owner operator loads`, `truck dispatch`, `dispatch services owner operators`, `dry van loads`, `reefer loads`, `flatbed loads`, `box truck loads`, `hotshot loads`, `power only loads`, `freight brokers and carriers`, `truckers looking for loads`
- Spanish: `camioneros cargas`, `se buscan cargas`, `cargas para camiones`, `despachadores de camiones`, `dueño operador camion`, `transportistas hispanos USA`, `camioneros hispanos`, `cargas box truck`

**Group score (0 to 100):**

| Factor | Weight |
|---|---|
| Topic fit (carrier/driver audience, not brokers-only) | 30 |
| Activity (posts per day, recent posts) | 25 |
| Size (sweet spot 2k to 200k members; very small or huge scores lower) | 10 |
| Language match (EN or ES) | 10 |
| Promotion tolerance (rules and visible dispatcher activity) | 20 |
| Moderation quality (spam-free, not abandoned) | 5 |

Join threshold: score ≥ 60 (configurable). Groups scoring below that are stored as `rejected` with the reason, so they are not re-evaluated.

## 11. Post classification spec

The LLM returns JSON for each post:

```json
{
  "language": "en | es | other",
  "category": "driver_needs_load | truck_available | broker_posting_load | dispatcher_promo | question_other | irrelevant",
  "confidence": 0.0,
  "equipment": "dry van | reefer | flatbed | box truck | ...| null",
  "origin": "city/state or null",
  "destination": "city/state or null",
  "available_date": "ISO date or null",
  "urgency": "now | today | this_week | unspecified",
  "already_has_dispatcher_signals": false,
  "reason": "one sentence"
}
```

Rules:
- `driver_needs_load` covers "need loads", "looking for a dispatcher", "necesito carga", "busco despachador", "truck open in Dallas" with intent to find work.
- `broker_posting_load` is logged, not replied to in v1. (A later version may offer a driver match; see section 19.)
- A hand-labeled evaluation set of 200 posts (100 EN, 100 ES) must be built in phase 1 and the classifier must reach ≥ 90% precision on `driver_needs_load` before phase 2.

## 12. Rate governor (all limits configurable)

Starting values, intentionally conservative:

| Action | Daily cap | Other limits |
|---|---|---|
| Group join requests | 3 | none on the same group twice; pause 7 days after any decline streak of 3 |
| Replies (comments) | 10 | max 2 per group per day; min 4 minutes between comments; never to the same author within 14 days |
| Group posts | 3 | max 1 per group per 3 days; min 20 minutes between posts |
| Feed visits | 60 | rotate groups; random dwell time 20 to 90 seconds |
| Active hours | 08:00 to 21:00 in the owner's timezone | none overnight |

Pacing rules: random delays between actions (jittered, not fixed), human-like scrolling, no parallel tabs acting at once, no bursts. Limits only go up after 14 clean days, and only by the owner changing config.

## 13. Content rules

**General**
- Reply in the language of the post. If the post is mixed, use the main language.
- Replies are 1 to 3 short sentences. No walls of text, no emoji spam (at most one, if natural).
- Reference something specific from the post.
- State who we are (brand and MC/DOT if the profile says so) and one clear next step.
- Never promise income, rates, or loads we cannot confirm. Never disparage other dispatchers.
- Never ask for sensitive data (SSN, bank details) in public.
- Honor opt-out: if a driver says "no thanks" or "stop", mark the lead `lost` and never contact again. Admin removal requests mean leave the group.

**Reply templates (examples; the LLM varies the wording)**
- EN: "Hey {name}, we're dispatching {equipment} out of {region} and have loads moving this week. Happy to look at {origin}. DM me or call {phone}. {brand}, MC {mc}."
- ES: "Hola {name}, despachamos {equipment} en {region} y tenemos cargas esta semana. Con gusto reviso {origin}. Escríbeme por mensaje o llama al {phone}. {brand}, MC {mc}."

**Promo post templates** (multiple per language, rotated)
- Must follow the group's rules, include the company facts from the profile, and end with one CTA.
- Optional image: a clean branded graphic with the logo and contact info.

## 14. Data model (SQLite)

| Table | Key fields |
|---|---|
| `groups` | id, name, url, language, members, privacy, score, status, promo_policy, rules_text, rules_checked_at, joined_at |
| `posts` | id, group_id, url (unique), author_name, text, language, posted_at, seen_at, classification_json |
| `leads` | id, post_id, author_name, category, equipment, origin, destination, status, notes, created_at |
| `actions` | id, type (join/comment/post), group_id, post_id, draft, final_text, status (pending/approved/sent/skipped/expired/failed), approved_by, sent_at, screenshot_path |
| `authors_contacted` | author_key, last_contacted_at, outcome |
| `events` | id, level, message, ts (hard stops, restrictions, health) |
| `settings` | key, value (caps, hours, thresholds) |

Google Sheet mirror: leads and daily summary, for the dispatch team.

## 15. Architecture

```
            +----------------+       +---------------------+
Owner  <--> | WhatsApp/      | <---> |  Approval Service   |
            | Telegram bot   |       +----------+----------+
            +----------------+                  |
                                      +---------v----------+
                                      |   Orchestrator     |
                                      | (scheduler, state) |
                                      +--+------+------+---+
                                         |      |      |
                   +---------------------+      |      +--------------------+
                   |                            |                           |
          +--------v--------+        +----------v---------+        +--------v--------+
          | Browser Worker  |        | Rate Governor      |        | LLM Services    |
          | (Playwright,    |        | caps, cooldowns,   |        | classify, draft,|
          |  persistent     |        | active hours,      |        | rules reader    |
          |  Chrome profile)|        | kill switch        |        +-----------------+
          +--------+--------+        +--------------------+
                   |
             +-----v-----+
             | SQLite +  |
             | Sheets    |
             +-----------+
```

**Components**
- **Browser Worker:** all Facebook interaction. One page action at a time. Selectors live in a single module with fallbacks and a self-check, because Facebook changes its markup often.
- **Orchestrator:** schedules monitor cycles, discovery runs, joins and posts, and enforces phase gating.
- **Rate Governor:** every action asks it for permission first. It is the single place for caps, cooldowns, active hours and the kill switch.
- **LLM Services:** classification, drafting, rules reading, and language detection, with prompts versioned in the repo. Provider is swappable (Groq free tier first, as in the Fazal bot; a stronger model for drafting if quality needs it).
- **Approval Service:** sends pending actions to the owner and records decisions. Reuses the existing Fazal WhatsApp connection or a Telegram bot.
- **Storage:** SQLite locally, Google Sheets mirror for the team.

**Stack (recommended):** Python 3.12, Playwright (real Chrome channel, headed, persistent context), SQLite, a small scheduler (APScheduler), `python-telegram-bot` or the Fazal WhatsApp bridge for approvals. Runs on the always-on Windows PC alongside Fazal. A TypeScript/Bun variant inside the Fazal repo is the alternative; this is an open decision (section 19).

**Repo layout (proposed)**
```
indus-fb-agent/
  config/company.yaml
  config/limits.yaml
  config/queries.yaml
  src/browser/        # login check, selectors, actions
  src/llm/            # prompts, classifier, drafter, rules reader
  src/governor.py
  src/orchestrator.py
  src/approval/       # whatsapp/telegram
  src/store/          # sqlite, sheets
  eval/               # labeled posts + eval runner
  tests/
  PRD.md
```

## 16. Non-functional requirements

- **Reliability:** survives restarts (state in SQLite, pending actions resumed). Runs as a Windows service with a keep-alive loop.
- **Safety first:** if any check fails or is ambiguous, the agent does nothing and alerts.
- **Privacy:** stores only public post content, author display name, and URLs. Secrets (API keys) in `.env`, never committed. Browser profile and logs are gitignored. Retention: raw post text 90 days, leads until deleted by the owner.
- **Performance:** a monitor cycle for 30 groups completes within 20 minutes.
- **Cost:** LLM spend stays inside free-tier or a set monthly budget. Token counter with automatic fallback to cheaper behavior.
- **Maintainability:** selectors isolated; each Facebook action has a test against saved HTML fixtures.

## 17. Testing plan

- **Unit:** rate governor, rules classification, reply de-duplication, language handling.
- **Fixture tests:** saved Facebook HTML snapshots for feed, search, group About, and join dialogs.
- **Classifier eval:** 200 hand-labeled posts (EN and ES), run on every prompt change, with precision and recall reported.
- **Dry-run mode:** full pipeline runs and logs what it would do, without clicking send.
- **Soak test:** phase 1 runs for 7 days on the monitor alone before any posting.

## 18. Rollout and acceptance criteria

| Phase | Done when |
|---|---|
| 0 Inputs | `company.yaml` complete; account created and warmed up; owner approval channel working; eval set started |
| 1 Read-only | 7 days of clean monitoring in ≥ 10 groups; classifier precision ≥ 90% on the eval set; lead alerts reach the owner; zero account warnings |
| 2 Draft replies | 50 drafts reviewed; ≥ 70% approved unedited; at least 20 sent with no restriction and some replies received |
| 3 Posts and joins | 14 days clean; ≥ 20 groups joined; promo posts only in groups that allow it; no group bans from rule violations |
| 4 Limited autonomy | 14 clean days at phase 3 volume; owner opts in explicitly; auto-replies only for confidence ≥ 0.9; kill switch tested |

## 19. Open questions and decisions

1. **Stack:** Python in a separate repo (recommended) vs. TypeScript inside the Fazal repo.
2. **Account:** dedicated business account (recommended) vs. existing profile. Owner decision.
3. **Spanish coverage:** is there a Spanish-speaking dispatcher to take Spanish leads? If not, ES replies should invite a WhatsApp message and set expectations.
4. **Pricing disclosure:** mention the fee in public posts or only in private?
5. **Brokers:** ignore in v1, or later offer matching drivers to broker-posted loads?
6. **Approvals channel:** WhatsApp (reuse Fazal) or Telegram.
7. **LLM provider and budget** for drafting quality.
8. **Group admin relationships:** should we message admins to ask for permission to post (lower risk, higher quality)?

## 20. Risks and mitigations

| Risk | Likelihood | Impact | Mitigation |
|---|---|---|---|
| Facebook restricts or bans the account for automation. This is a violation of Meta's terms, and it is the main risk. | High | High | Dedicated account, low caps, human pacing, approval mode, kill switch, no evasion of checks. Accept that this risk cannot be removed, only reduced. |
| Group admins ban the account for promotion | Medium | Medium | Rules reader, per-group cooldowns, value-first replies, block-group command |
| Replies read as spam, hurting the brand | Medium | Medium | Selective commenting, varied wording, human approval, similarity checks |
| Facebook UI changes break selectors | High | Low | Isolated selectors, fixtures, failure alerts, dry-run mode |
| Misclassification causes irrelevant replies | Medium | Medium | 0.8 / 0.9 confidence gates, eval set, approval phase |
| Misleading claims (rates, guarantees) | Low | High | Claims only from profile, forbidden-claims list, approval phase |
| LLM free-tier quota runs out | Medium | Low | Token budget tracking, fallback model, queue and defer |
| Leaked session or API keys | Low | High | `.env` and browser profile gitignored, no secrets in logs |

## 21. Out of scope for later

- Auto-DM follow-ups after a driver replies to a comment
- Broker load matching
- A dashboard UI
- CRM integration for signed drivers
- Other platforms (Instagram, TikTok, Telegram groups, truckers' forums)

## 22. Inputs still needed from the owner

1. Completed `company.yaml` (section 9)
2. Facebook account decision and a few weeks of normal activity on it
3. Approval channel choice (WhatsApp or Telegram) and your number
4. Answers to the open questions in section 19
5. Sample of 20 to 50 real posts you consider good leads (to seed the eval set)