# AGENTS.md

Guidance for agents working in `icegate-client`. Read `README.md` first.

## Purpose

A browser-free ICEGATE client. It authenticates against
`foservices.icegate.gov.in`, keeps the dashboard token alive, performs the
dashboard to eSANCHIT handoff, uploads already-signed PDFs into the staging
queue, and can submit that queue in the same process to obtain DRN and IRN.
The separate electronic filing module uploads already-signed SB/BE files; it
does not sign or verify their DSC and does not claim final Customs acceptance.

**Staging is reversible; submission is not.** `icegate esanchit stage` can only reach
`uploadDocs`. `icegate esanchit submit` lives in `submission.py`, carries its own
allowlist, and refuses to run without a challenge derived from the file
hashes. Staging is ephemeral: the row lives in the current eSANCHIT
`JSESSIONID`/`tabId` and is gone on the next handoff.

## Non-negotiable invariants

1. **Submission is behind a gate.** `FORM_ACTION_ALLOWLIST` (staging) holds
   only `uploadDocs`; `SUBMIT_ALLOWLIST` lives in `submission.py` and holds
   only `submitDocs`. Never widen the stage allowlist. `submit` must keep the
   plan id (file hashes, sizes, codes), the typed challenge, the lock file, the
   duplicate-receipt check and the no-retry rule. A reconciliation step must
   never auto-resubmit.
   A durable `unknown` receipt is written immediately before the submit POST
   and replaced atomically after a result; duplicate receipts are checked again
   under the lock. The guard is local to a plan and state directory, so check
   existing confirmation mail as well. A complete, matching set of rows with
   one 16-digit DRN, distinct 16-digit IRNs and verified signature statuses
   is required to report `submitted`. A 4xx after dispatch remains unknown;
   it may be a failed follow-up after an accepted POST.
2. **No secret output.** Never print, log, journal or commit credentials, OTPs,
   dashboard tokens, session ids, cookies, `tabId`, or handoff URLs with their
   query string. Use `redact.scrub` / `redact.safe_url`. `Session.login()`
   registers the token and session id with the process redactor; do not bypass
   it with raw `print`.
3. **TLS verification stays on.** `verify` is always a CA bundle path from
   `tls.build_ca_bundle`, never `False` and never `verify=False` "just for a
   test".
4. **No automatic POST retries.** `IcegateSession.send` retries only `GET` and
   `HEAD`, once. A retried login can create extra sessions; a retried upload can
   duplicate a document.
5. **No token persistence.** Tokens and `JSESSIONID` live in memory for one
   command. Never write them to disk.
6. **Document types are never "saved" during staging.** The select is
   `<select name="detailBean[N].docTyp">` with no handler, and only
   `submitDocs` reads it. `--doc-type` produces a validated plan during
   staging; `submit` sends it as part of its single request. Do not invent a
   "save type" endpoint.

## Layout

| Path | Role |
|---|---|
| `src/icegate_client/shared/session.py` | login, token expiry, refresh, handoff ticket |
| `src/icegate_client/esanchit/client.py` | redirect chain, upload, per-call POST allowlist |
| `src/icegate_client/esanchit/page.py` | lxml page and form parsing |
| `src/icegate_client/esanchit/submission.py` | plan, challenge, lock, submit state machine, receipts |
| `src/icegate_client/esanchit/pdf.py` | local preflight and pyHanko signature validation |
| `src/icegate_client/shared/redact.py` | pattern and exact-value redaction |
| `src/icegate_client/shared/progress.py` | optional upload status on the DMS dot; never raises; counts and states only, no file or client names |
| `src/icegate_client/shared/files.py` | private diagnostic files and atomic receipt writes |
| `src/icegate_client/shared/config.py` | env file and settings |
| `src/icegate_client/shared/tls.py` | certifi plus the pinned eSANCHIT intermediate |
| `src/icegate_client/cli.py` | commands and output |
| `src/icegate_client/esanchit/data/document_codes.txt` | bundled eSANCHIT codes |
| `src/icegate_client/filing/client.py` | signed SB/BE filing upload and per-file receipts |
| `src/icegate_client/ecopy.py` | read-only Shipping Bill, Bill of Entry and gatepass searches and downloads |
| `src/icegate_client/jobstatus.py` | read-only Shipping Bill Job Status detailed report, and the per-location Enquiries > Job Status rows (`enquiry`) |
| `src/icegate_client/response.py` | offline reader of the `.ack`/`.nak` result files ICEGATE mails (`icegate parse-response`, `icerun --parse-response`) |
| `src/icegate_client/notifications.py` | read-only dashboard notifications; parses filing outcomes (submitted, rejected, validation failed) and classifies them: `problem` is `not_filed` (file again) or `failed` (`errors` lists each code or message verbatim) |
| `src/icegate_client/myiec.py` | read-only My IEC client list |
| `src/icegate_client/enquiry.py` | public Shipping Bill enquiry, no login |
| `scripts/icegate-run.py` | personal one-folder workflow: sign, upload via the CLI gates, draft, archive |
| `tests/` | mocked tests, no network |

## Protocol facts (observed 2026-10-28)

For separate SB/BE electronic-file upload research and the 2026-10-29
authorized test, see [`docs/electronic-filing.md`](docs/electronic-filing.md).
One direct SB upload was accepted for processing; the later filing-status
email reported DSC validation failure. A deliberate repeat through the reusable
filing module also returned HTTP 202 accepted for processing. An email arriving
at the same time reported header validation failure for the same control
number; it lacks an upload identifier, so attribution remains uncertain.
The e-copy date and job searches were live-tested for both SB and BE using the
dashboard search endpoints. Signed PDFs for one SB and one BE were downloaded
through the CLI using `/esanchit/getDocument` with the record’s `irn` and
`userId`. The record's `userId` differs from the configured ICEGATE login;
searches cache the record's ID locally by account and IRN (one `index.json` per account, written only when it changes, capped) so downloads can
reuse it. Never replace it with the login ID. The separate `/dashboard-utility/download-utility/downloadAckFile`
endpoint returned HTTP 409 for six acknowledgement files; do not claim it
works until a successful response is observed. Date flags `--today` and `--yesterday` (also `--yestarday`)
use Asia/Kolkata calendar dates. A 27 October search returned four BE and 15
SB records; the portal's BE page showed those four alongside the 28 October
record when searched for 27–28 October. `downloadUrl` is a portal filename,
not necessarily a complete URL.

Read-only reports (observed 2026-10-30, live-tested):
- Notifications (observed 2026-11-09): `POST /registration/getNotifications/all` with
  `{icegateId, notificationType: "E", roleId}` returns every notification, newest first, with only a
  `createdDate` (DD.MM.YYYY, no time). Never call `getNotifications/read`: it marks them read. Filing
  outcomes: "`... filing with job no. N dated D has been successfully submitted`" (accepted for processing,
  not final), "`... has been rejected. Error code: ...`", and "`Header|Field|DSC validation failed for control
  no. N, filing date D, Receiver ID LOC`". D is YYYYMMDD, DDMMYYYY or YYYY-MM-DD. "`... with be no. / sb no. N`"
  and "`generated with BE/SB number N`" carry the document number, not the job. Job numbers repeat, so
  `icegate-run.py` judges a job only by notices that appear after its baseline taken before the upload.
  A not-filed or failed job ends the wait for its SB/BE number. Wording seen (digits masked): bare "`... filing with job no. 999 dated 99999999 has been rejected.`" and "`There was an error in processing your file with control no. 999 ... Please try after some time.`" mean ICEGATE did not take it (`not_filed`: filing again fixed it, a rejection was followed by "submitted"); "`... has been rejected. ... Error code: 999,999,,_MAIN,999_IGMS`", "`Header validation failed ... Please use a valid input file.`", "`Field validation failed ... Errors: finalSBModel[9].consigneeAddress9: ...`" and "`DSC validation failed ... Please use a valid DSC.`" are `failed`. BE numbers come from `ecopy search BE` by job
  (`docDate` can be `-`). The e-copy job date is the day ICEGATE processed the file, not the date inside it, so `icegate-run.py` finds SB and BE records with one date-range search from the file date to today, matching location and job number (the e-copy number can carry a two-digit year suffix).
- Gatepass (SB35) is an e-copy kind: `documentType: "LEOGate"` on the same
  `searchByDate`/`searchByJobNumber` calls; CLI kind `GATEPASS`. The list holds the
  same bills as SB; records without `irn`/`userId` have no gatepass yet. Download is
  the same `/esanchit/getDocument` call. Old bills answer HTTP 409 "available in next
  60 min" (queued retrieval); retry later. The PDF carries IEC, exporter, containers.
- `POST /dashboard/jobStatus/sbExcel` with `{icegateId, roleId,
  userType}` (lowercase user type from login). No date parameters: always the latest
  ~200 bills. The xlsx columns are Location Code, IEC, SB No, SB date, Status, Job No,
  Job Date, Error, Control Number; all are kept, empty ones as `""`.
- `POST /dashboard/myIec/getMyIecDetails/` with `{icegateId, roleId, iec, locationCode}`
  returns every client in one response (`locationCode`, `iecName`, `iecCode`); an IEC
  can repeat per location and can carry two names.
- `POST /enquiry/publicEnquiries/SBTrack_Ices_action_Public` with `{location, sbNo,
  sbDate: "YYYYMMDD"}`, no auth headers. One response holds every section, including
  empty ones. It also works for `INSTT6`, which the public form's list omits. IEC and
  GSTIN are masked by the portal.
- `POST /identity/ext-login` with `{icegateId, password, usertype:"external"}`.
  The password is base64 AES-128-ECB/PKCS7 with a key published in the SPA
  bundle. It is obfuscation, not a secret.
- Authenticated calls: `Authorization: <token>`, `session_id: <id>`,
  `channel: browser`.
- Timezone-less expiry strings are interpreted as India time; the portal does not explicitly specify a timezone.
- Token TTL is exactly 10 minutes. Refresh only works before expiry; after
  expiry the API returns HTTP 409 `auth error..!!!`.
- Handoff: `POST /esanchit/esanchitDynamicUrl` returns a URL with a bearer
  `DM_TICKET` query. Follow it with `allow_redirects=False`, upgrade every
  `http://` hop to HTTPS, and capture `JSESSIONID` on `www.icegate.gov.in`.
- Upload: `POST /esanchit/uploadDocs`, multipart, field `tabId` plus repeated
  `docs` files. The staging allowlist is exactly `{"uploadDocs"}`. One request
  carries the whole batch: the portal's own input is `<input multiple
  id="fileIn">`, so there is no per-file request and no resume. A rejection
  therefore applies to the batch, which is why the stage response is re-parsed
  for errors and every row is checked before submit.
- The upload page is also the authority on limits (`Maximum size per file is
  N MB`, `Maximum files are M`, and the `upoadSize >` comparisons in its
  JavaScript for the per-request cap). Preflight runs before the login and uses
  the documented defaults; both commands re-apply the live page's numbers after
  the handoff. Never hard-code a tighter rule.
- The published limits are stale: the FAQ and the 2022 step-by-step PDF say
  1 MB per file, the live dialog says 2 MB, and the live JS enforces 2 MiB per
  file plus 10 MiB per request for a broker account while printing "Maximum of
  50 MB". Do not "fix" 2 MiB down to 1 MB from documentation alone.
- The five-file rule is text-only: `numberOfFileCheck()` compares against
  `documentBean.maxFile`, which the server never substitutes, so the check is
  always false in the observed page. Treat 5 as advisory; the 10 MiB
  per-request check is client-side and server enforcement is unverified.
- The upload response already shows one row per file, but `DRN`, `IRN`,
  `digiSignValidated` and `detailBean[N].docTyp` are read-only/empty. They are
  populated only by `submitDocs`, which is also the only consumer of the
  document type.
- Staged rows are session-scoped. A new handoff (new `JSESSIONID`/`tabId`)
  renders an empty queue, so stage and submit must share one process.
- Observed 2026-11-18: `uploadDocs` answered HTTP 200 with a fixed 247-byte body,
  no redirect and no staging table, for four attempts. The body is the web
  firewall's block page: `Request Rejected … Your support ID is: <digits>`. The
  same bytes were accepted at 12:06 in a 5-file batch that redirected to
  `/esanchit/home`, so the block is not decided by the file alone. The client stops
  with no dispatch and raises "web firewall rejected" with the support ID; the journal
  records it as `stage_error_body` with `kind: firewall`. Do not work around the
  firewall; wait and quote the support ID to ICEGATE if it persists.
- Submit: `POST /esanchit/submitDocs` must be the browser's whole form:
  multipart with an empty `docs` part, `tabId`, `finalSubmit` (empty), and per
  row `fileName`, `drn`, `irn` (empty) and `docTyp` set to the full option
  string. A urlencoded, trimmed form got HTTP 500 on 2026-10-29. The reusable client
  successfully submitted two signed test PDFs on 2026-10-29; response DRN,
  IRNs and signature status matched the confirmation email, which also
  confirmed type 331000 for each. Other response shapes remain unverified.
- Signature validation is pyHanko, not a marker scan: `intact` (byte range
  digest), `valid` (CMS signature), and full-file coverage are checked
  separately. No PDF trust roots are configured; signer trust is unverified.
- `www.icegate.gov.in` omits its issuing intermediate. The pinned
  `Entrust DV TLS Issuing RSA CA 2` in `certs/` fixes the chain.
- Browser-free login worked without an OTP challenge in live tests. The user
  requested removal of OTP handling; stop with an error if login is rejected.

Filing attempts can only be repeated with `--allow-duplicate` after reconciliation;
the override can create a duplicate filing. The confirmation challenge remains required.

## Testing

```bash
uv sync
uv run pytest
```

Tests use scripted fake transports. They must not touch the network, the real
the real repository `.env`, or the user's browser profile.

Before any live run:

```bash
uv run icegate doctor --env-file <path>
uv run icegate login --env-file <path>
uv run icegate esanchit handoff --env-file <path>
```

## Live staging runs

A live upload requires **explicit user authorization** and a chosen,
already-signed PDF. Run exactly one file first:

```bash
uv run icegate esanchit stage <file> --doc-type <code> --dump-html /tmp/opencode/icegate-client/page.html
```

The `--doc-type` value is cross-checked against that row's option list and
printed as a plan; it is not saved by the portal during staging. Verify the
printed rows, the `planned type (not saved)` column, and the saved HTML. Never
run `stage` twice "to see if it worked": the second run adds more rows to the
same session.

## Live submit runs

Submission is irreversible and needs its own authorization, every time.

```bash
uv run icegate esanchit submit <file> --doc-type <code> --dry-run      # plan + challenge
uv run icegate esanchit submit <file> --doc-type <code> --confirm 'SUBMIT 1 <plan_id>'
```

Before the run: confirm the file is the right one, the SHA-256 prefix matches,
and the document code is correct. After the run: read the receipt at
`<state-dir>/receipts/<plan_id>.json`. On exit 3 (`unknown`) **do not re-run**;
open the portal and look. Record the observed response shape in this file and in
the Smart Gmail portal notes when a new response shape is observed.

`--dump-html` writes the post-upload page to a mode-0600 file. It contains a
session-scoped `tabId`, so keep it out of the repository and delete it when
done.

## Sign and upload (standing authorization)

When the user says "sign and upload" files, do not ask for the token PIN.
Signing goes through the user's script, which keeps the PIN inside itself
(`scripts/sign-all.py`: mode 700, never committed). Never print, echo, log or commit it.

1. Put the files in one folder (for example `~/Downloads/Files`); the signer takes it as its argument, or let `icegate-run.py FOLDER` call it.
2. Run `SIGN_ALL_IN_TERMINAL=1 scripts/sign-all.py <folder>`. It signs every
   unsigned `.pdf`, `.sb`, `.be`, `.txt`, `.xml` there and writes `name_Signed.ext` (spaces become underscores).
3. Upload only the `_Signed` files, each time as plan first, then confirm once:

```bash
uv run icegate filing upload --dry-run <signed .sb/.be>      # prints "challenge FILE N <id>"
uv run icegate filing upload --confirm 'FILE N <id>' <same>  # SB/BE filing
uv run icegate esanchit submit --dry-run --doc-type-map 'NAME=CODE' ... <signed pdfs>
uv run icegate esanchit submit --confirm 'SUBMIT N <id>' --doc-type-map ... <same>
```

If signing fails with `PinIncorrect`, stop: more tries can lock the token. On a
5xx or `unknown` outcome do not re-run; read `submit_error_body` in the run
journal and check mail for the confirmation. Report DRN/IRNs or the HTTP status
and receipt path; a filing 202 is not final, the filing-status email decides.

## One-folder script

`scripts/icegate-run.py FOLDER` is the owner's one-command workflow. Boundaries:

- The private signer (`scripts/sign-all.py`) owns the token and PIN. The script runs it as
  a separate program and never reads, prints or logs the PIN.
- The client owns every portal gate. The script uses `--dry-run`, shows the plan, asks
  the user once, then passes the printed challenge to `--confirm`. It never retries, passes `--allow-duplicate` on confirm (the client's state-dir receipts are not a guard here), and records uploaded signed names in each `Done/<run>/.uploaded.json` (the only memory, nothing global; the sign-resume marker is `Done/.pending.json`). An outcome the client reports as unknown (exit 2, 3, 130) is recorded there with `"status": "unknown"` and its files stay in the folder; exit 1 (refused before sending) records nothing. Deleting a Done run allows a redo; deleting `Done` forgets everything. Interactively (a `Prompts` terminal, not `--json`), `offer_redo` collects every unsigned file whose hash matches an earlier run and asks once per run, default No and never answered by `--yes`, listing all files in the run and its known SB/BE numbers; yes calls `retire_run` (`gio trash`, else `Done/.deleted/<run>`, never a plain delete), `Ledger.reload()`, then signs and uploads in the same invocation. Without a terminal the Stop is unchanged. `Done/.deleted` and any dot-folder are not runs.
- **Always flattened before signing (observed 2026-10-30).** The portal can answer `<name> is not a valid PDF file`
  for a structurally fine, validly signed Excel export; rewriting with pikepdf, Ghostscript or PyMuPDF changed
  nothing, but rasterising each page (120 dpi, grayscale JPEG, PyMuPDF) was accepted. Since 2026-11-12 the script rasterises in colour; the portal has not yet been observed accepting a colour flatten. A download with HTML glued
  on after `%%EOF` also broke the signer. So `prepare_pdf` flattens every unsigned PDF before signing: any old
  signature becomes part of the image, the unflattened original is kept in `FOLDER/.original/`, and a flat
  file is not flattened again unless its size exceeds the safe cap (then it is re-made from the original in `.original/` whose SHA-256 the flat file records, never from the lossy flat copy). If a multi-page document would exceed
  the portal's 2 MiB per-file cap once signed, `prepare_pdf` adaptively compresses it (stepping down DPI and
  JPEG quality) to leave an estimated allowance for signing; actual signed size can vary. If no profile fits,
  preparation stops. Existing signed files are preserved. Flattening loses selectable text. A portal refusal
  stops the run like any other exit 1; there is no retry.
- After a filing upload it looks up the SB/BE numbers with `icegate ecopy lookup` (one login per round: one
  date-range search per kind plus the notices; `match_rows` filters locally) every 60 s up to `--wait`; `--wait 0`
  makes no check after the upload. Whatever `--wait` is, it first takes one notices baseline before sending and
  stores `baseline: {"seen": N}` (or `null` if unreadable; the upload still goes ahead) per file in `.uploaded.json`;
  `--lookup` and `--refile` count only notices past it. With no baseline `--refile` refuses `not_filed`, but still
  takes `not_received` (no notice at all) for an upload under 24 hours old. A not-filed or failed notice ends that job's wait. `icerun --lookup RUN_DIR...`
  does the same for finished runs in one login and prints one JSON line per job (status `found`, `pending`,
  `multiple`, `not_filed`, `not_received`, `failed`, `unreadable`; `notice`, `errors`, `draft`); it never overwrites a draft and
  writes `draft-error.html` for failures. "Header validation failed" notices (duplicate uploads) are ignored.
  `not_received`: the same login also reads Job Status per location (`ecopy lookup --job-status KIND:LOC`); no row
  for the job received at or after the upload time (`at` in `.uploaded.json`) and an upload over 1 minute old (after a refile: counted from the refile, 5 minutes); an
  unreadable Job Status or unreadable notices stay `pending`. `icerun --refile RUN_DIR --yes` re-uploads the archived signed
  file (no signing) only when a job is `not_filed` or `not_received`, once per run: the `refile` record in
  `.uploaded.json` is written before the send and a second refile is refused. Never run `--refile` for the user
  unasked, and never read notifications as 'read'; no other resubmission exists.
- The script owns only: the prompts and tables (questionary and rich, declared in its own header, not
  client dependencies), choosing codes from `document_codes.txt` (the user picks per
  file, the guess pre-selected; no terminal means an unambiguous catalogue code or else 331000),
  the code history (`<state-dir>/code-history.json`: file-name words to filed codes, per machine,
  only pre-selects at a terminal, learns confirmed submits but never unattended guesses; seeded from
  sent mail by `scripts/learn-codes.py`; it holds client names, never commit it), the reply
  draft and clipboard, and moving files into `Done/<timestamp>/`.

### Machine interface

Other programs (mailmon, the Gmail monitor in `~/Documents/mailmon`) use `icerun` as a tool and must not know ICEGATE
internals. Anything about ICEGATE (token id, run-folder layout, file suffixes, notice wording, table files)
belongs here, reached through `--token`, `--json` (upload), `--lookup` and `--drafts`; see the README, section
"Machine interface", for the exact JSON. Keep those shapes stable and add fields rather than renaming. With `--json`,
stdout carries only the final JSON line and every message goes to stderr. Never put a PIN or session value in them.

### Running it

`~/.local/bin/upload` is a symlink to `scripts/icegate-run.py`, so from any folder:

```bash
upload ~/Downloads/Files            # sign, pick files and types, confirm, upload, draft
upload ~/Downloads/Files --dry-run  # preview only: files and guessed codes
```

Plug in the token first. The script finds the client and `sign-all.py` by following the link, reads
the customs location from the `.sb` file itself (asks only if it cannot), and puts the reply draft on the
clipboard. Recreate the link on a new machine with
`ln -s ~/Documents/icegate-client/scripts/icegate-run.py ~/.local/bin/upload`.
Agents: never run it for the user without being asked; it signs with the token and uploads.

## Style

- Python 3.11+, type hints, `from __future__ import annotations`.
- No new runtime dependencies without a reason; the current set is `requests`,
  `cryptography`, `certifi`, `lxml`, `pyhanko`, `filelock`, `python-calamine` (xlsx reading only). `pyhanko` brings
  `aiohttp` and `asn1crypto` transitively; that is the price of real signature
  validation. Do not add `httpx`, `tenacity`, `typer` or `pydantic`.
- Parsing is lxml, not a hand-rolled tree. Never enable entity resolution or
  network access in the parser.
- Errors derive from `IcegateError` and carry no secrets.
- Keep the journal structured; add fields instead of free-form text.
