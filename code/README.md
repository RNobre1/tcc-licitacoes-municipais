# Public Procurement Support System

Web application supporting municipal public procurement.

## Setup and Running

1. Install dependencies and create the virtual environment:
   ```bash
   uv sync
   ```
2. Create your local environment file from the example:
   ```bash
   cp .env.example .env
   ```
   For local development, set `DEBUG=True` in `.env`, so that the development server serves the static files. Outside development, replace `SECRET_KEY` with a generated key:
   ```bash
   uv run python -c "from django.core.management.utils import get_random_secret_key; print(get_random_secret_key())"
   ```
3. Run the development server:
   ```bash
   uv run --env-file .env python manage.py runserver
   ```

## Local Services

PostgreSQL and Qdrant run in containers defined in `compose.yaml`, bound to `127.0.0.1` only. The images and ports are set there, and `.env` must point to the same ports.

```bash
make up    # starts both services and waits until they are healthy; requires .env
make down  # stops them; the data volumes are kept
uv run --env-file .env python manage.py migrate
```

The prototype screens read demo data from memory and keep screening decisions in a database-backed session. `runserver` still connects to PostgreSQL on startup to check migrations, so run `make up` first; Qdrant is not needed for the screens. The ingestion commands need PostgreSQL, and the integration tests need both services.

## Public Exposure

For field testing behind a TLS-terminating local reverse proxy, configure `.env` with the production profile:

- `DEBUG=False` (`DEBUG=True` is for loopback-only local development; when `DEBUG=True`, `ALLOWED_HOSTS` is forced to loopback addresses and the production launcher refuses to start).
- A strong random `SECRET_KEY`.
- `ALLOWED_HOSTS` set to the exact public hostname (wildcards `*` and leading `.` entries are rejected).
- `CSRF_TRUSTED_ORIGINS` set to the comma-separated `https://` origin(s) of the public URL.
- `APP_PORT` set to the loopback port (defaults to `8000`).

Create and rotate user accounts directly with Django's management commands (minimum 8 characters; never store passwords in `.env`, files, or commits):

```bash
uv run --env-file .env python manage.py createsuperuser
uv run --env-file .env python manage.py changepassword <username>
```

Before each exposure, verify Django's deployment checks and start the application server:

```bash
make check-deploy  # runs manage.py check --deploy --fail-level WARNING
make serve         # runs check-deploy, collectstatic --noinput, and starts Waitress on 127.0.0.1
```

The public URL points at the loopback port of `make serve`. Never use `manage.py runserver` when exposed, because it logs the full request line with the query string (and runs without the production WSGI configuration). Note that the login throttle checks and updates the backoff counter around password verification without serializing concurrent login requests across Waitress's worker threads (default `4`), so up to ~4 concurrent guesses can pass one throttle window.

### Two files to double-click

For a session with the user, two files in `deploy/` do the setup, with messages in Portuguese:

- `start-system.command`, on the Mac: starts the two containers, connects Tailscale and publishes the port with `tailscale serve`, runs `make serve` and tests the address. Its menu opens the stopwatch of the session or the practice one, and creates the account of the user. Leaving it turns off only what it turned on: a container or a connection that was already on stays on. It refuses to start while the price base is being updated, and a second window does not open while the first one starts. The server log goes to `~/Library/Logs/tcc-system.log`.
- `setup-notebook.bat`, on the Windows notebook: installs Tailscale from the official site after checking its signature, joins the private network with the approval of the owner's phone, finds the Mac, creates a desktop shortcut with a browser profile of its own, and keeps the notebook awake on power. It holds no address and no key, and it can run again at any time.

The server runs one search before it answers, because the first one loads the model.

## Public Data Ingestion

Fetch one window of procurement data from the public PNCP API, then measure it:

```bash
uv run --env-file .env python manage.py fetch_pncp --start 2026-10-26 --end 2026-10-30 --uf PA --modality 6
uv run --env-file .env python manage.py measure_sample --start 2026-10-26 --end 2026-10-30 --uf PA --modality 6
```

- `fetch_pncp` stores every API page whole, as a `RawRecord`. It retries server errors and timeouts with exponential backoff, checks the item count against the API's own count, and writes each walk all or nothing. In both commands, `--uf` defaults to `PA` and `--modality` to `6`, electronic reverse auction.
- `measure_sample` prints a deterministic report on the fetched window: counts, volume per day, missing fields, median description length and distinct units. Running it twice gives the same text.

Fetched data is real and stays in the local database. It is never committed.

## Supply-Unit Vocabulary

Price proximity comparison (`RF23`) and screening estimate panels compare supply units through the closed vocabulary in [`ingestion/units.py`](ingestion/units.py) and [`ingestion/unit_manifest.py`](ingestion/unit_manifest.py):

- **Catalog snapshot (`fetch_unit_catalog`):** Downloads both Compras.gov.br open-data endpoints (`modulo-material/6_consultarMaterialUnidadeFornecimento` and `modulo-servico/7_consultarUndMedidaServico`) and writes a deterministically sorted JSON snapshot with retrieval date, source URLs, and payload SHA-256 to [`ingestion/unit_catalog_snapshot.json`](ingestion/unit_catalog_snapshot.json):
  ```bash
  uv run --env-file .env python manage.py fetch_unit_catalog
  ```
  After a refresh, the app refuses to import until the pinned digest is updated, by design. Copy the printed SHA-256 into `PINNED_CATALOG_SHA256` in `ingestion/unit_manifest.py` and run the suite. If any catalog key changed, re-audit `HAND_ADDED_SPELLINGS`, `AMBIGUOUS_SHORT_FORMS` and `PACKAGING_KEYS` before committing.
- **Single manifest (`ingestion/unit_manifest.py`):** Derives canonical `CAT:...` keys programmatically from the snapshot on disk (unifying catalog synonym abbreviations and preserving `CAT:MAT:TB` `TAMBOR` vs `CAT:SRV:TB` `TERABYTE`), pins the snapshot SHA-256 (verified by the freshness test in `tests/test_units.py`), declares separate `PROJ:...` keys (`PROJ:SERVICO`, `PROJ:KIT`, `PROJ:DIARIA`) for domain concepts absent from the federal catalog, declares `AMBIGUOUS_SHORT_FORMS` (`tb`, `ser`, `lt`, `pte` with reasons, kept `UNRECOGNIZED`), and lists hand-added PNCP spellings with a reason per entry.
- **Canonicalization & comparison (`canonicalize_unit`, `units_equal`):** Applies explicit normalization rules (case, whitespace, accents/mojibake/superscripts, punctuation/parentheses, leading unit-1 and trailing zero capacity, Portuguese plurals with invariant guards), caches results with `functools.lru_cache`, extracts packaging content (e.g. `CAIXA 100 UN`, `CX C/12`) as an attribute without ever merging packaging with its content, classifies unknowns and declared ambiguous short forms explicitly as `UNRECOGNIZED`, and preserves monotonicity with `normalize_unit`.
- **No database migration:** `normalize_unit` and `PublicItem.unit_normalized` intentionally remain strip+casefold without a schema migration. Persisting canonical unit keys at ingestion time requires a database migration and explicit author approval, deferred to a separate change.
- **Coverage report (`report_unit_coverage`):** Read-only aggregate report over `items.npz` / `unit_vocab` and a tuning run output (`split="tuning"` only; prints aggregates and top unrecognized spellings, never item descriptions or prices):
  ```bash
  uv run --env-file .env python manage.py report_unit_coverage --tuning-output <path/to/tuning.json> --eval-dir <eval_dir> --pattern "<glob>" --allow-real-data
  ```

## Semantic Index

The system semantic embedding model and Qdrant storage configuration are declared once in [`semantic_index/system_model.py`](semantic_index/system_model.py) and shared by screening search (`pricing/views.py`), `index_public_items`, `load_battery_vectors`, and `prune_index`:

- **Model & revision:** `Snowflake/snowflake-arctic-embed-m-v2.0` at pinned revision `95c2741480856aa9666782eb4afe11959938017f` (`query_prefix="query: "`, empty `passage_prefix`, `trust_remote_code=True`, `config_kwargs={"use_memory_efficient_attention": False, "unpad_inputs": False}`, `max_seq_length=8192`).
- **Collection storage & search (`SYSTEM_COLLECTION_STORAGE`):** On-disk FP32 vectors (`memory=Memory.COLD`, `datatype=Datatype.FLOAT32`), default HNSW (`m=16`, `ef_construct=100`, `on_disk=False`), 1.5-bit pinned binary quantization (`BinaryQuantizationConfig(encoding=ONE_AND_HALF_BITS, memory=Memory.PINNED)`), and query-time `hnsw_ef=200`, `rescore=True`, `oversampling=3.0` on approximate queries (`exact=True` overrides with an exact FP32 scan and `QuantizationSearchParams(ignore=True)`). `create_collection` enforces this storage mode on existing collections for the system model (accepting the adopted quantization at either vector or collection level, while legacy non-system collections keep size + distance verification).
- **Overriding the model via CLI (e.g., E5):** Passing `--model` different from the system default requires passing `--revision` explicitly too (`index_public_items` and `prune_index` refuse to combine another model with Arctic's default revision). For `intfloat/multilingual-e5-base`, pass both `--model intfloat/multilingual-e5-base` and `--revision d13f1b27baf31030b7fd040960d60d909913633f`.

Load the precomputed per-item Arctic battery (plus fresh embeddings for non-battery modalities `9` and `12`) over Qdrant REST:

```bash
uv run --env-file .env python manage.py load_battery_vectors --dry-run
uv run --env-file .env python manage.py load_battery_vectors --resume-after-pk <pk>
uv run --env-file .env python manage.py load_battery_vectors --verify-only
```

- `load_battery_vectors` verifies manifests against `SYSTEM_EMBEDDING_MODEL`, SHA-256 hash chains and chunk shapes (printing `items.npz` SHA-256), PostgreSQL consistency (`modality IN (6, 7, 8)` against `items.npz`, empty descriptions against index `-1`, Python `normalize_unit` scan, 1,000 sampled descriptions), and a `200`-item model cosine (`>= 0.9999`) spot check (including chunk boundaries and the last chunk's first/last rows) before writing to Qdrant; shares `build_public_item_payload` with `index_public_items`; checks Qdrant health (`status`, `points_count`, `update_queue.length`) every 100,000 points with backpressure pausing above `--update-queue-limit` (default `1000000`); supports `--dry-run`, `--verify-only`, `--collection`, `--limit`, `--resume-after-pk`, `--post-load-timeout` (default `21600` = 6h), `--update-queue-limit`, and `--battery-dir`; and runs post-load `green/ok` waiting with progress, exact `count(exact=True)` verification, and a 50-point DB-sampled retrieve check.
- **Resuming safely:** Every `Progress:` line prints `last_pk=<pk>`. Upserting by `PublicItem.pk` is idempotent, so resuming with `--resume-after-pk <pk>` for any `pk <=` the last applied one is safe even after an interruption. Streaming batches use `wait=False` until the final batch, so Qdrant's reported `points_count` lags behind uploaded points until `update_queue.length` drains to `0`; use `--verify-only` at any time after completion to run the wait, exact count, and 50-point DB verification without reloading.

Remove orphan points from a Qdrant collection whose `PublicItem` rows no longer exist in PostgreSQL (pass `--dry-run` first to inspect counts without deleting):

```bash
uv run --env-file .env python manage.py prune_index --dry-run
uv run --env-file .env python manage.py prune_index
```

- `prune_index` derives the collection name from `--model` and `--revision` (matching `index_public_items` defaults) without loading the embedding model, scrolls point IDs in batches (`--batch-size`, default `1000`), and deletes points absent from PostgreSQL.
- `warm_screenings <procurement_id> [<procurement_id> ...]` stores the awarded prices of the screening candidates of every item of the given procurements before the screen is opened, recording no survey start, no screening query and no decision; it exits with an error while a lookup still fails, and rerunning it fetches only what is missing. With `--every-page` it also covers the next pages and the awarded-only filter, about a hundred lookups for each item instead of twenty, so it has to run beforehand.

## Daily Index Update (A3)

Collect the previous day's national PNCP publications (`modalities 6, 8, 7`, date in `America/Sao_Paulo`), build `PublicItem` records for that date slice only, and upsert only that slice into the system Qdrant collection (`SYSTEM_EMBEDDING_MODEL` + A7 storage config):

```bash
uv run --env-file .env python manage.py update_daily_index --dry-run
uv run --env-file .env python manage.py update_daily_index
uv run --env-file .env python manage.py update_daily_index --date 2026-12-20
```

- **Idempotency & slice isolation:** Re-running `update_daily_index --date YYYY-MM-DD` skips purchases already stored in `RawRecord`, updates `PublicItem` rows idempotently within the target day without overwriting existing awarded prices or `/resultados` provenance, and upserts Qdrant points by `PublicItem.pk` without touching other dates.
- **Estimated price only until D17:** Items entering through `update_daily_index` carry only the estimated price (`estimated_unit_price`) until D17 (awarded-price collection), because `temResultado` is captured the next day (`items_with_result` in the log) and never refreshed by this routine.
- **Recovery after failure:** If a night fails or a modality stops partway through, re-run that date safely with `update_daily_index --date YYYY-MM-DD`, or let `catch_up_daily_index` resume every unfinished day at once (see the next section).
- **Dry run (`--dry-run`):** Fetches and counts the target day's publications, purchases, and items without writing to PostgreSQL, Qdrant, or the nightly log.
- **Nightly log (`show_daily_index_log`):** Each non-dry run appends one JSON line to `~/.local/state/preparatory-phase-support/daily_index_runs.jsonl` (outside the repository; override with `--log-file`) recording `started_at`, `finished_at`, `duration_seconds`, public counts (purchases, items, `items_with_result`, points), and failure reasons (exception class and HTTP status, never raw payloads). No confidential prices (`expected_price` / `secret_budget` estimates) or user data are ever logged. If building a purchase fails, the shared builder may print the database error (which can include public PNCP item data) to `stderr` (the `launchd` error log), while the JSONL log keeps the exception class and HTTP status only. A purchase whose `numeroItem` is not an integer of 1 or more is listed under `invalid_purchases` and counted in `purchases_invalid`, not under `failures`; a day whose only problem is such a purchase ends `success`. Inspect the previous night's run with:
  ```bash
  uv run --env-file .env python manage.py show_daily_index_log
  uv run --env-file .env python manage.py show_daily_index_log --date 2026-12-20
  uv run --env-file .env python manage.py show_daily_index_log --last 5 --json
  ```

### Catch-up, stop and resume

`catch_up_daily_index` runs every day from the first logged day up to yesterday that has no successful run, one daily run per day. Days that never ran come first, in date order; then the days to retry (failed or with partial failures), the one tried longest ago first. That order keeps days that PNCP never answers from holding back the others. A run counts as successful only when it started after its day ended:

```bash
uv run --env-file .env python manage.py catch_up_daily_index --list
uv run --env-file .env python manage.py catch_up_daily_index
uv run --env-file .env python manage.py catch_up_daily_index --until 2026-12-20 --max-days 5
uv run --env-file .env python manage.py catch_up_daily_index --rate-limit 1 --concurrency 2
```

- `--list` shows the pending days and their last status, without fetching anything.
- `--until YYYY-MM-DD` sets the last day to catch up (default: yesterday in `America/Sao_Paulo`; later dates are refused).
- `--max-days N` runs at most N pending days in this pass; run the command again for the rest. The days that never ran use the limit first, so a small `N` can leave the retries waiting.
- `--rate-limit` (PNCP requests per second) and `--concurrency` (purchases fetched in parallel, from 1 to 8) apply to both commands. The defaults are `2.0` and `3` for `update_daily_index` and `6.0` and `8` for `catch_up_daily_index`; `--request-timeout` (seconds to wait for each PNCP response) defaults to `90` for both. At 2 requests per second the rate limit, not PNCP, was the bottleneck, and the afternoon publications pages took 28 to 34 seconds each, so the old 30-second timeout cut some of them short.
- Each day prints a `start` line and an `end` line with its status, purchase and item counts, and duration.

**Stopping and resuming.** Ctrl-C (SIGINT) or SIGTERM lets the indexing batch already in flight finish. The stop is checked before each PNCP request, retries included, so no new request is sent after it. A request already sent cannot be recalled: the day stops only when that request answers or reaches `--request-timeout` (90 seconds by default). A purchase that is still waiting for another PNCP request is abandoned, not waited for: it writes nothing and is fetched again on resume (at most `--concurrency` purchases are affected). The day is recorded as `interrupted` in the log, and the command exits with `130` (SIGINT) or `143` (SIGTERM). Run the same command again to resume: purchases already stored are skipped, and indexing skips a Qdrant point whose stored payload already matches the current `PublicItem`. Known limit: the payload identifies neither the description nor the item itself. A changed description alone does not refresh that point's vector, and after restoring a PostgreSQL copy while Qdrant stays as it was, old vectors can remain under other items. The remedy for either is `index_public_items`, which skips nothing.

**PNCP unreachable.** The catch-up command gives each publications listing call (one per modality) a budget of 10 minutes during an outage, then fails that day. The budget counts the waits and failed requests since its last answer, and every answered request gives the whole budget back: a long list with rate-limit blocks along the way finishes, while a PNCP that stops answering fails the day 10 minutes after its last answer. A rate-limit block (429) makes a listing wait 45 seconds before retrying, then back off. A request's timeout never exceeds the budget left; the retry that follows a wait cut to the budget still gets one request, with a timeout of at least 1 second. A listing that is down from the first modality therefore fails the day after about 10 minutes, and time spent earlier in the day does not shorten the budget of a later listing. Two failed days in a row stop the pass with a `PNCP is unreachable` message; run the same command later and it resumes with the days still pending. The nightly `update_daily_index` keeps its long retry patience (about 55 minutes of backoff per request), because it runs unattended.

**Partial failures.** A day that finishes with failures does not stop a catch-up pass. Those days are listed at the end, are not `success` in the log, and are retried by the next run. `update_daily_index` exits non-zero when it finishes with failures.

**One writing run at a time.** `update_daily_index` and `catch_up_daily_index` take an exclusive lock, `daily_index.lock` beside the run log. A second writing run stops at once with `Another daily index run is already active`, before it fetches anything. `--dry-run` and `--list` do not take the lock. The kernel releases the lock when its holder exits, even if killed, so a crash never leaves it behind.

### Scheduling on macOS (`launchd`)

A template LaunchAgent plist is provided at [`deploy/br.dev.rnobre.tcc-daily-index-update.plist`](deploy/br.dev.rnobre.tcc-daily-index-update.plist). It runs `catch_up_daily_index` at `02:00` and `06:30` local time (`America/Sao_Paulo`): the `06:30` run is the retry, and with nothing pending it exits at once. The field test uses this template together with two others, described in [Running the field test from a Mac](#running-the-field-test-from-a-mac).

If no run has been recorded yet, catch-up has no first day to start from: it does nothing and exits `0`. Record a first day once with `update_daily_index --date YYYY-MM-DD`.

1. Ensure PostgreSQL and Qdrant are running (`make up`) and `.env` is configured in `code/`.
2. Copy the template to `~/Library/LaunchAgents/` and replace `/REPLACE_WITH_PATH_TO_REPO` and `/REPLACE_WITH_HOME` with your local paths:
   ```bash
   cp deploy/br.dev.rnobre.tcc-daily-index-update.plist ~/Library/LaunchAgents/
   # Edit WorkingDirectory, StandardOutPath, and StandardErrorPath, then validate:
   plutil -lint ~/Library/LaunchAgents/br.dev.rnobre.tcc-daily-index-update.plist
   ```
3. Load and verify the LaunchAgent:
   ```bash
   launchctl bootstrap "gui/$(id -u)" ~/Library/LaunchAgents/br.dev.rnobre.tcc-daily-index-update.plist
   launchctl print "gui/$(id -u)/br.dev.rnobre.tcc-daily-index-update"
   ```
4. Check the nightly log after a run:
   ```bash
   uv run --env-file .env python manage.py show_daily_index_log
   tail -n 50 ~/Library/Logs/tcc-daily-index-update.out.log ~/Library/Logs/tcc-daily-index-update.err.log
   ```
5. Uninstall the LaunchAgent when field testing ends:
   ```bash
   launchctl bootout "gui/$(id -u)" ~/Library/LaunchAgents/br.dev.rnobre.tcc-daily-index-update.plist
   rm ~/Library/LaunchAgents/br.dev.rnobre.tcc-daily-index-update.plist
   ```

## Importing the Items from a Spreadsheet

The process page reads an `.xlsx` or `.csv` file (RF15). It looks for the header in the first 30 rows of each sheet and needs three columns: description, quantity and unit. `procurement/item_spreadsheet.py` lists the accepted titles, which cover the spreadsheet of the commercial price database, as the user described it, and the one of the court of accounts. Nothing is saved until the person checks the items on the screen, where the rows with a problem open as fields. The page says which sheet and which columns were read. The reader refuses instead of guessing: two quantities without a total, items in two sheets, or a quantity title it does not know. It uses only the standard library.

## Quotation Map PDF and Timestamp

The quotation map PDF is rendered by WeasyPrint 70.0, which needs Pango and HarfBuzz from the system:

- Ubuntu (also used by CI): `sudo apt-get install --no-install-recommends libpango-1.0-0 libpangoft2-1.0-0 libharfbuzz-subset0`.
- macOS with Homebrew: `brew install pango`. dyld does not search Homebrew's library path for bare names, so set `DYLD_FALLBACK_LIBRARY_PATH=/opt/homebrew/lib` in `.env` (`/usr/local/lib` on Intel Macs).

Each price names the company that won the item, with its CNPJ. A natural person is never named: the document goes to a public process, and the PNCP link identifies them. The canonical form is at version 2 since this field exists; a map already issued keeps its file.

Each issued version also gives the spreadsheet that the court of accounts imports (RF41), written from the frozen data of that version, so its values are the ones of the PDF. A unit the court does not have is kept and named on the page. The expense code stays empty: only the person knows it.

The signature with the certificate of the person is off by default, since no document of the system needs it: the page then has no sign button, no upload of a signed PDF and no signed copy, and the addresses that receive and download the signed file answer 404. Set `QUOTATION_MAP_SIGNING_ENABLED=true` in `.env` to turn it on. Signed copies already kept stay in the database either way.

Issuing a map stamps it with OpenTimestamps. Only the SHA-256 of the canonical data file is sent, to the four public aggregators of the official client; the proof is stored once at least two of them answer. Set `QUOTATION_MAP_STAMPING_ENABLED=false` to make no network call from issuance or from the command below. Bitcoin confirmation comes later, so run this periodically:

```bash
uv run --env-file .env python manage.py update_quotation_map_timestamps
```

The command sends the stamps still missing and asks the whitelisted calendars for the Bitcoin attestation. It prints counts only. The procurement page shows one of three states: `carimbo pendente`, `carimbo enviado, aguardando confirmação` or `carimbo confirmado no bloco N`; the `.ots` proof is downloadable once it exists.

## Field Test Summary (C40)

The January field test is described, never decided: R3 stays with the timing session. The condition of the first quotation is drawn once, before the field test starts, and the next ones alternate by whole procurement. The conditions are `system` and `current_tool`, the same vocabulary as the timing session. The analysis reports the time per item of each quotation, the geometric mean per condition and the ratio system over current; it has no interval, no test and no threshold. The log format and a synthetic example are in the docstring of `evaluation/battery/field_test_analysis.py`.

```
uv run --env-file .env python manage.py draw_field_test_start --seed <N> --output <draw.json>
uv run --env-file .env python manage.py analyze_field_test --log <log.json> [--start <draw.json>] [--output <analysis.json>]
```

## Running the field test from a Mac

The field test runs for weeks with the Mac on day and night. Three LaunchAgents keep it running. The first runs `catch_up_daily_index` at 02:00 and 06:30; the second runs `update_quotation_map_timestamps` at 07:30; the third keeps the server up. The three files are `br.dev.rnobre.tcc-daily-index-update.plist`, `br.dev.rnobre.tcc-quotation-map-timestamps.plist` and `br.dev.rnobre.tcc-server.plist`, in `code/deploy/`.

### Pinned checkout

The server and the routines run from their own checkout, pinned to the frozen tag, not from the development checkout. A merge in the development checkout would change files that the running processes read. Create it with `git worktree add`, from the development checkout. Put the frozen tag in `FROZEN_TAG` (the tag must exist locally: `git fetch --tags` first), then run this block. It stops at once while `FROZEN_TAG` is empty.

```bash
FROZEN_TAG=""
: "${FROZEN_TAG:?set FROZEN_TAG to the frozen tag first}"
DEV_REPO="/Users/you/Documents/My Projects/tcc"
FIELD_CHECKOUT="/Users/you/Documents/My Projects/field-test/tcc"
git -C "$DEV_REPO" worktree add "$FIELD_CHECKOUT" "$FROZEN_TAG"
cp "$DEV_REPO/code/.env" "$FIELD_CHECKOUT/code/.env"
chmod 600 "$FIELD_CHECKOUT/code/.env"
cd "$FIELD_CHECKOUT/code" && uv sync --frozen && uv run --env-file .env python manage.py collectstatic --noinput
```

Then check the copied `.env` without printing it: each count must be `1`. `DEBUG=False` keeps the debug pages off, and `DYLD_FALLBACK_LIBRARY_PATH` lets WeasyPrint find Pango. Then run the deploy check in the pinned checkout. If it fails, do not load the services.

```bash
grep -c '^DEBUG=False$' "$FIELD_CHECKOUT/code/.env"
grep -c '^DYLD_FALLBACK_LIBRARY_PATH=' "$FIELD_CHECKOUT/code/.env"
cd "$FIELD_CHECKOUT/code" && make check-deploy
```

Do not run `migrate` against the database during the field test, from any checkout: the schema stays the one the tag was tested with.

### Installing the three LaunchAgents

Copy the three templates together and replace their two markers: `/REPLACE_WITH_PATH_TO_REPO/code` with the `code` directory of the pinned checkout, and `/REPLACE_WITH_HOME` with your home. Run this from the `code` directory of the pinned checkout. The path may contain spaces, because every value is quoted. A `|` or `&` in the path is not supported, since `sed` reads them specially.

```bash
REPO_CODE="/Users/you/Documents/My Projects/field-test/tcc/code"
mkdir -p "$HOME/Library/LaunchAgents" "$HOME/Library/Logs"
for plist in br.dev.rnobre.tcc-daily-index-update br.dev.rnobre.tcc-quotation-map-timestamps br.dev.rnobre.tcc-server; do
  sed -e "s|/REPLACE_WITH_PATH_TO_REPO/code|$REPO_CODE|g" \
      -e "s|/REPLACE_WITH_HOME|$HOME|g" \
      "deploy/$plist.plist" > "$HOME/Library/LaunchAgents/$plist.plist"
done
```

Check each file first:

```bash
for plist in "$HOME"/Library/LaunchAgents/br.dev.rnobre.tcc-*.plist; do plutil -lint "$plist"; done
```

Before the server loads, close any `make serve` or `runserver` you started by hand, and check that port 8000 is free: the next command must print nothing. If a manual server still holds the port, it keeps answering with the code of the development checkout, and the service exits and restarts every 30 seconds (`ThrottleInterval`), because it cannot bind the port.

```bash
lsof -nP -iTCP:8000 -sTCP:LISTEN
```

Then load the three. Each `bootout` removes a copy that is already loaded, and the `|| true` lets it pass when none is. If the nightly routine is still disabled from a timed session, enable it first (see below): a disabled service cannot be loaded. Then confirm they are running.

```bash
for name in br.dev.rnobre.tcc-daily-index-update br.dev.rnobre.tcc-quotation-map-timestamps br.dev.rnobre.tcc-server; do
  launchctl bootout "gui/$(id -u)" "$HOME/Library/LaunchAgents/$name.plist" 2>/dev/null || true
  launchctl bootstrap "gui/$(id -u)" "$HOME/Library/LaunchAgents/$name.plist"
  launchctl print "gui/$(id -u)/$name" | head -n 20
done
```

Once the server is loaded, check which process answers on port 8000 and from which folder. The folder must be the `code` directory of the pinned checkout:

```bash
PID=$(lsof -nP -t -iTCP:8000 -sTCP:LISTEN | head -n 1)
: "${PID:?nothing is listening on port 8000}"
lsof -a -p "$PID" -d cwd
```

To remove them, unload and delete each one:

```bash
for name in br.dev.rnobre.tcc-daily-index-update br.dev.rnobre.tcc-quotation-map-timestamps br.dev.rnobre.tcc-server; do
  launchctl bootout "gui/$(id -u)" "$HOME/Library/LaunchAgents/$name.plist"
  rm "$HOME/Library/LaunchAgents/$name.plist"
done
```

### During a timed session

The nightly routine stays off for the whole timed session, because the base must stay still from the first item to the last. Stopping it takes two commands, and both are needed. `bootout` unloads it now, but its plist stays in `~/Library/LaunchAgents`, so launchd would load it again at the next login. `disable` is what holds across logins: the state persists across boots of the device.

Before the session starts, stop the routine:

```bash
launchctl disable "gui/$(id -u)/br.dev.rnobre.tcc-daily-index-update"
launchctl bootout "gui/$(id -u)" "$HOME/Library/LaunchAgents/br.dev.rnobre.tcc-daily-index-update.plist"
```

After the last item, start it again: `enable` clears the mark, and `bootstrap` loads the service. The other two stay loaded.

```bash
launchctl enable "gui/$(id -u)/br.dev.rnobre.tcc-daily-index-update"
launchctl bootstrap "gui/$(id -u)" "$HOME/Library/LaunchAgents/br.dev.rnobre.tcc-daily-index-update.plist"
```

### After a restart

- The LaunchAgents start when you log in to your user session, not at boot. With FileVault on, a restart stops at the login screen, and the password must be typed before any of the three starts.
- OrbStack must open at login, or the containers stay down. Set it once on the Mac: `orbctl config set app.start_at_login true`.
- `caffeinate -is` keeps the Mac awake while it is idle, and `caffeinate -s` only works while the Mac is on power. A closed lid still makes the Mac sleep, so keep the lid open during the test.
- The restart policy in `compose.yaml` takes effect when the containers are recreated. Apply it once with `make up`, with the collection stopped. That recreates Postgres and Qdrant one time; their volumes are kept.

### Test commands on macOS

Run the tests with `uv run --env-file .env python -m pytest`, not with the `pytest` script in `.venv/bin`. On macOS that script starts with `/bin/sh`, which drops the `DYLD_*` variables before Python runs, so WeasyPrint cannot find Pango. `python -m pytest` keeps them.

## Testing

Run the test suite:
```bash
uv run --env-file .env pytest
```

The default run skips the tests marked `integration`, which need the local services. To include them, start the services first:
```bash
make up
uv run --env-file .env pytest -m ""
```

The integration tests share one test database, so two runs at the same time break each other. Run them one at a time (or set `DATABASE_TEST_NAME` to isolate concurrent runs).

Check code style and formatting:
```bash
uv run ruff check .
uv run ruff format --check .
```

## Frontend Layout

The project vendors the class-based build of [`@picocss/pico@2.0.6`](https://picocss.com/) at `static/vendor/pico-2.0.6/pico.min.css`, alongside its MIT license. The stylesheet's SHA-256 is `dd5fd5591afd81ee21dcc117ad85c014dc3f1f19dc2d7b7d101ea0acc29274c2`.

The project vendors [`htmx.org@2.0.4`](https://htmx.org/) at `static/vendor/htmx-2.0.4/htmx.min.js`, alongside its 0BSD license. The script's SHA-256 is `e209dda5c8235479f1dbcd5a5c1808b7792fc2e6733768fb447`.

The pages use the [Archivo](https://github.com/Omnibus-Type/Archivo) variable font, vendored at `static/vendor/archivo/` (Latin and Latin Extended subsets, version 25 of Google Fonts) under the SIL Open Font License. The SHA-256 of `Archivo-latin.woff2` is `4c98b9d490d1698ec95f2ff17a6c7d0e72691864c0c5d7bc2a2c161b45afe5ad`, and of `Archivo-latin-ext.woff2` is `a75c792f980dc1dbe0e85efb721808267e32d2e7ef6c4a99d525c842d8712a08`. The quotation map PDF keeps Atkinson Hyperlegible Next, so an issued map never changes its look with the pages.

The brand is in `templates/brand/wordmark.svg`, used by the pages and by the quotation map, and in `static/brand/icon.svg`, the icon of the browser tab. The mark is an E whose two lower arms are an equals sign. The word is an outline of [Schibsted Grotesk](https://github.com/schibsted/schibsted-grotesk), weight 800, under the SIL Open Font License 1.1, so no font file is loaded for it. With another `SYSTEM_NAME`, a test fails until the word is drawn again.

Every colour of the pages is a variable at the top of `static/css/app.css`. The system has one light appearance only. The styles were drawn for a 1366×768 notebook; below 1160 px the calculation column becomes a strip above the list of prices.

Two small scripts serve the layout, and the pages work without them: `static/js/band_height.js` tells the stylesheet how tall the item band is, and `static/js/open_linked_details.js` opens the "Adicionar item" form when a link points to it.

Three others keep the screening page truthful. `static/js/panel_updates.js` ignores an answer older than the one already on the panel (each carries the instant its data was read, in `X-Read-At`) and keeps the text typed in the panel when a decision repaints it. `static/js/failed_action.js` covers a dropped connection: a click that gets no answer in 20 seconds, or an error, shows a notice instead of looking like nothing happened. `static/js/one_decision_per_price.js` takes one click per price until its answer arrives, because a repeated click on a waiting price stopped the HTMX queue and lost the decisions behind it. For the same reason, `panel_updates.js` never lets the answer of another price replace a button that waits its turn. Refused actions (`pricing/refusal.html`) and the 403, 404 and 500 pages are in Portuguese and link back to the process or to the list.

The selection criterion was a self-contained stylesheet with no CDN dependency, rather than simply avoiding a frontend build step. The federal government design system (`@govbr-ds/core`) can load without a build step, but its intended appearance depends on Rawline fonts and Font Awesome assets loaded from a CDN. Vendoring those assets would make govbr-ds a viable option later.

## Domain Glossary

Domain concepts in code follow standard English identifiers mapped to Brazilian procurement law. Refer to [`GLOSSARY.md`](GLOSSARY.md) as the single source for domain naming conventions.
