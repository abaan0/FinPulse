# FinPulse v2.0

Private Telegram finance alerts for one owner. A replacement for the original expense-entry bot. No Render, Gemini, or expense writes. Python scheduled by GitHub Actions. Existing iPhone Shortcut / Apps Script continues to enter transactions into Google Sheets.

## Features

- **Subscriptions:** 7/3/1/0-day renewal and trial reminders (nearest applicable reminder on a late run), monthly overview, annualized recurring cost, and price-change notifications for configured amounts or opt-in official price-page extraction. Monthly, quarterly, annual and one-time cycles; month-end anchors do not drift. No automatic billing or cancellation.
- **Investment watchlist:** NSE and BSE RSS monitoring, filtered by configured symbols/company names and material event keywords. Financial results, board meetings, dividends, buybacks, splits, bonus issues, earnings calls, annual reports and other listed events. Direct PDFs are downloaded from allowed exchange hosts, validated by signature and sent as Telegram documents (45 MB cap); otherwise the original link is sent. If a landing page exposes exactly one eligible attachment, try it. No trading or price predictions. First run looks back 24 hours for dated filings; subsequent runs consider seven days; undated entries are baselined on first run. Same PDF URL is deduplicated; distinct exchange URLs may generate separate alerts.
- **Spending intelligence:** read-only `Final` worksheet, header-based mapping (supports removed Payment Method column), completed Monday-Sunday and calendar-month reports, category totals, previous-period comparisons, simple current-month run-rate forecast in weekly report, optional category budget alerts at 80% and 100%. All numbers computed with Decimal, not AI. No changes to the worksheet, formulas, or Apps Script.

## Migration (important)

This ZIP is a complete replacement, NOT an overlay onto the old files. Preserve the old code first. In GitHub, create a branch named `legacy-expense-tracker` from the current main branch. If using Git locally, clone the repo, then run `git branch legacy-expense-tracker` and `git push origin legacy-expense-tracker`. In your local main working tree, remove the old tracked files (`git rm -r -- .` after verifying the backup and clean working tree), copy the extracted ZIP contents including `.github` and `.gitignore` into it, then `git add -A`, `git status`, `git commit -m "Rebuild as FinPulse v2.0"`, and `git push origin main`. Do not delete `.git`. Never upload private configuration or credentials. Keep Render suspended. If reusing the old bot token, revoke/rotate it in BotFather because the old webhook URL contained the token; open the bot in Telegram and send /start before delivery. A new BotFather bot is also fine. No interactive Telegram commands are implemented in this release.

## Configuration (GitHub repository Settings > Secrets and variables > Actions)

Add repository **secrets**:

| Name | Value |
|---|---|
| BOT_TOKEN | New or rotated Telegram bot token |
| TELEGRAM_CHAT_ID | Your private numeric user chat ID, not a public channel |
| UPSTASH_REDIS_REST_URL | HTTPS REST URL of a private Redis database |
| UPSTASH_REDIS_REST_TOKEN | Read/write REST token for that database |
| FINPULSE_CONFIG | Entire JSON copied from `examples/config.example.json`, edited privately |
| GOOGLE_CREDENTIALS | Service-account JSON for a separate viewer-only service account (required if expenses enabled) |
| SPREADSHEET_ID | ID from your existing expense sheet URL (required if expenses enabled) |

Use a dedicated Google Cloud service account: enable Sheets API, share only the spreadsheet as Viewer, and use its JSON as the secret. The code also requests only `spreadsheets.readonly`. Never give it editor permission. Sheet tab defaults to `Final`; set `EXPENSE_TAB` in workflow if different. Columns Date, Item, Expenses, Income, Category are required. Remaining, Description, Payment Method are ignored. Dates support Google serial dates, dd/mm/yyyy and other documented formats. Invalid data is flagged, not silently counted as zero; ensure actual headers and dates are correct.

Create a private Upstash Redis database (free plan if available). This avoids storing operational state in the public repo, artifacts or Actions cache. Do not configure public access. State keys are namespaced `finpulse:v2:`. No private transaction rows or full reports are stored there. Price observations and hashed sent-event IDs are stored; delete the database if you want to reset all state. No repository writes during monitoring. Use a separate DB if possible.

Edit the example JSON BEFORE saving it as the secret: sample TCS and subscriptions are fictional configuration examples, not your actual holdings or subscriptions. Set each enabled feature to true only once configured. Use unique stable subscription IDs, `due` as YYYY-MM-DD anchor, `cycle` monthly/quarterly/yearly/once, INR `amount`, `trial: true` with `cycle: once` for trials, and `active: false` to stop tracking. Set `monthly_budgets` to category-to-INR values or leave empty. Add each company as `{ "name": "Full company name", "symbol": "NSE_SYMBOL", "bse_code": "BSE_CODE", "aliases": [] }`. Use specific aliases, not generic words. The bot will not monitor the entire market.

### Optional automatic public subscription price checks

For each subscription, supply `price_url` (public HTTPS page without a login), `price_hosts` (array containing the exact approved provider domain) and `price_pattern` (regex with exactly one capture for the numeric INR price, matching exactly once). The source must clearly refer to the same region, plan and billing cycle. Example pattern for a hypothetical provider's HTML: `Monthly INR: ([0-9,.]+)`; not a live selector. Omit all three for ordinary configured-amount tracking. Do not use personal links, authenticated pages or scripts; many providers use JavaScript, geographic pricing or require login, and a custom selector may not work. First successful observation establishes baseline, later changes trigger alerts. Annual cost/reminders always use the configured amount until you update it; a public price is not necessarily the amount you will pay. A failed selector causes that feature to report an error, not invent a price.

## Activate

1. Open Actions > FinPulse monitoring > Run workflow > `test`. This sends a simple connection message using only bot token/chat ID.
2. Run `subscriptions`, `filings`, and `expenses` individually after their configuration is ready. Test receipts in the private chat; confirm actual exchange PDFs and date/category reports. The job reports a failure if any source fails even while successfully processed sources may send alerts. Never consider a successful synthetic test proof of live source availability.
3. Run `all`. Only after verifying, create repository **variable** `FINPULSE_ENABLED` with value `true`. Scheduled runs are otherwise skipped. Checks are at minute 17 and 47 UTC every hour; subscription and expense modules run once per successful IST day. They catch up the latest completed week/month on first successful run; no historical backfill. GitHub schedules can be delayed/disabled after inactivity; no real-time delivery promise. If you need a manual rerun the same day after successful processing, wait until the next day or use a separate test database; state prevents repeat reports. Disable variable to pause. No paid APIs or persistent hosting required, subject to provider free-tier limits.

## Local tests

`python -m pip install -r requirements.txt`

`python -m unittest discover -s tests -v`

`python -m finpulse --mode test` (only after exporting real environment variables locally; don't put them in tracked files). Tests use fake state, bot and RSS fixtures, no live financial data. A failure to persist state after a successful Telegram send can cause a duplicate on retry; Telegram lacks a transaction shared with Redis. No exact-once guarantee. Source changes, stale feeds, malformed RSS and redirects can prevent alerts. The feed adapters are provisional until live testing, and PDF availability depends on what is disclosed in the feed/landing page. No automatic provider-specific price catalog, no Telegram commands, no full portfolio or holdings/NAV analytics in this version.

## Design inspiration and source references

Original Python implementation, not copied or forked code: [Wallos](https://github.com/ellite/wallos) (recurring cost/renewal concepts), [Ghostfolio](https://github.com/ghostfolio/ghostfolio) (watchlist and financial monitoring concepts), [Wealthfolio](https://github.com/wealthfolio/wealthfolio) (private data architecture), [OpenBB](https://github.com/OpenBB-finance/OpenBB) (source adapters), [FinanceOS](https://github.com/shimentosh/financeos) (cash-flow analysis concepts). These are feature-level inspirations, not direct upstream integrations; no third-party code or upstream licenses imported. Existing MIT license retained.

Official references: [NSE RSS](https://www.nseindia.in/static/rss-feed), [BSE RSS directory](https://www.bseindia.com/rss-feed.html), [Telegram Bot API](https://core.telegram.org/bots/api#senddocument), [Sheets scopes](https://developers.google.com/workspace/sheets/api/scopes), [Upstash REST](https://upstash.com/docs/redis/features/restapi), [GitHub scheduled workflows](https://docs.github.com/en/actions/reference/workflows-and-actions/events-that-trigger-workflows#schedule).
