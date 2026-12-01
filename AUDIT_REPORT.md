# JUKA Production Readiness Audit

Updated: 2026-12-01

## Scope and preservation requirements
- Target repository: `Loovon/JUKA`.
- Base branch: `fix/payment-escrow-audit` (commit `c7dcc98f4a5646ccf9ad2877573c0ae9e4e74221`).
- Work branch: `production-readiness-performance-seo`.
- The work branch was created from the escrow-audit branch; it is not a replacement for `main`.
- Preserve JUKA's existing brand identity, colors, marketplace functionality, seller/buyer flows, and PesaPal integration.

## Changes committed on the work branch
- Removed the inline share/copy script from every product card and moved share/copy handling into one delegated listener in `static/main.js`.
- Cached shared category context and short-lived authenticated unread-count summaries; removed unnecessary listing-card prefetches and annotated save/like counts to reduce per-card queries.
- Added the Redis Python client dependency because production shared-cache configuration uses Django's Redis backend when `REDIS_URL` is supplied.
- Added a GitHub Actions workflow to run Django system checks, migration consistency, disposable-database migrations and the test suite on the work branch.
- Consolidated seller trust review counts into one aggregate query and selected review users to avoid repeated lookups.
- Optimized cart and saved-items relationship loading, seller shop/dashboard listing loading, and buyer/seller order dashboard relationship loading.
- Forced a warm light palette on mobile even when Android requests dark mode; desktop theme behavior remains unchanged.
- Added WebSite SearchAction structured data, fixed Organization structured-data URLs to the canonical domain, enriched Product JSON-LD and social preview image URLs, and published `/llms.txt` for AI discovery.
- Updated listing sitemap last-modified metadata to use the listing update timestamp.
- Removed event-type uniqueness constraints from PaymentEvent and EscrowTransaction with explicit migrations, allowing repeated event history; escrow event writes now append each attempt/transition.
- Added escrow tests for order financial-state synchronization after release and preservation of repeated payout failures.
- Added mobile spacing, product-card sizing, touch-target, form and reduced-motion refinements in `static/main.css`.
- Reduced authenticated unread-count polling from every 10 seconds to every 60 seconds while the page is visible.
- Set canonical and Open Graph URLs to the primary `https://juka.co.ke` host and added favicon/apple-touch references.
- Added a noindex directive for internal search results, while allowing crawlers to read it; removed internal search and map pages from the sitemap.
- Made homepage listing order deterministic and cache anonymous listing pages briefly; removed the redundant categories query from the homepage view (the global context processor supplies categories).
- Moved SMTP credentials to environment variables; the Google Maps key was subsequently confirmed hardcoded and has now been removed from settings. DEBUG now defaults to False unless explicitly enabled for local development.
- Added explicit `PESAPAL_ENVIRONMENT` selection with sandbox as the safe default and the documented production API base URL when production is deliberately selected.
- Removed duplicate commission calculation/write work in escrow release.
- Synchronized the parent order's completed/released state when escrow release succeeds, including staff-triggered releases.

## Findings that remain production blockers
1. **Secrets exposed in repository history.** The prior settings file contained an SMTP credential and Google Maps API key. Moving them to environment variables does not erase them from Git history. Rotate the Brevo SMTP/API credential and Google Maps key, restrict the new Maps key to required APIs and domains, then store new values only in Render environment variables.
2. **PesaPal live account not verified.** The application currently defaults to sandbox. Production mode requires live merchant consumer key/secret, a production IPN registration and its IPN ID, the public HTTPS callback URL, and successful live status verification. Do not set production mode until these exist and have been tested. Official API documentation confirms separate sandbox and live API base URLs and requires IPN registration before submitting orders.
3. **Seller payout is not live.** `ESCROW_PAYOUT_MODE` defaults to `disabled`; the current code exposes only the sandbox payout adapter. A live PesaPal collection credential does not itself provide a seller-disbursement adapter. Do not release customer funds until an approved live payout provider, idempotency semantics, reconciliation, and failure recovery are implemented and tested.
4. **External payout occurs inside a database transaction.** A provider may accept a payout while the local database transaction later rolls back. The stable idempotency key helps only if the live payout provider guarantees idempotent handling. A durable payout-attempt/outbox state machine and reconciliation worker are still required before live disbursement.
5. **Ledger event history is improved but not yet complete.** The work branch removes the one-event-type-per-payment/escrow constraints through new migrations, and escrow retry events are appended. Provider callback attempts still need explicit correlation/idempotency keys and a reconciliation process before this is a complete financial ledger.
6. **Refund is not automated.** The current refund path explicitly records that a manual refund is required; it does not move funds back to the buyer.
7. **No end-to-end tests have been executed in this audit session.** Django tests, migrations, static collection, mobile browser checks, payment sandbox callbacks, payout sandbox tests and production smoke tests remain outstanding.
8. **Deployment has not been verified.** The Vercel status check for the latest work-branch commit was pending when inspected. No production Render deployment or live payment was performed.

## Required verification before production
- Run `python manage.py check --deploy`, `python manage.py makemigrations --check --dry-run`, `python manage.py migrate --plan`, `python manage.py collectstatic --noinput`, and the full Django test suite against a disposable test database.
- Test PesaPal sandbox: initiation, callback/IPN, duplicate notification, wrong reference, wrong amount/currency, delayed completion, rejected payment, and payment-to-escrow creation.
- Test escrow: seller fulfilment gate, buyer release, commission math and rounding, payout failure, duplicate release request, dispute, staff release, refund reconciliation and database/provider mismatch recovery.
- Load-test homepage, listing, search, product detail, seller shop, and authenticated dashboards; record p50/p95 latency and query counts.
- Check mobile layouts on narrow Android/iOS widths, including navigation, search, product details, checkout, forms, messaging and seller tools.
- Verify `https://juka.co.ke/robots.txt`, `/sitemap.xml`, canonical tags, product structured data, favicon, Google Search Console indexing and Core Web Vitals.
- Confirm Render production environment values, PostgreSQL backups, Redis/shared cache, HTTPS/security settings, persistent media storage, email, logs/alerts and rollback procedure.

## Verification status
- Repository changes: committed to the isolated work branch.
- Django checks/tests: a CI workflow has been added, but no completed run is available yet. Newly added migrations and tests remain unverified until execution succeeds.
- Vercel check: pending at time of inspection.
- Render deployment: not verified.
- PesaPal live collection: not enabled or verified.
- Live seller payout: not available/configured.
- Production readiness: **not yet approved**.
