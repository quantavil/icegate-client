# icegate-client

Licensed under GPL-3.0-or-later; see [LICENSE](LICENSE).

Unofficial browser-free client for ICEGATE, eSANCHIT, electronic filing and read-only reports. It logs in with the same
endpoints the portal's own JavaScript uses, refreshes the dashboard token,
performs the dashboard to eSANCHIT handoff, uploads already-signed PDFs, and
can submit one staged batch to obtain the DRN and IRN. Electronic filing
uploads already-signed SB/BE files and reports the portal's initial response.

See the [file-upload research](docs/electronic-filing.md) for observed portal
behavior and the distinction between upload acceptance and Customs processing.

**Staging uploads files; submission creates portal records.** `icegate esanchit submit`
requires a challenge string derived from the file hashes before it sends
anything. Staging is scoped to the current eSANCHIT session: the queue is empty
again on the next handoff, so upload and submit must happen in one process.

> A two-PDF live submission succeeded on 2026-10-29 and its DRN and IRNs
> matched the confirmation email. Other response shapes may still report
> `unknown` even when accepted. The client never retries a submit.

## Why this exists

The portal keeps its authentication state in `sessionStorage`, so a browser
restart means a fresh login, and the eSANCHIT session expires after roughly ten
minutes of inactivity. This client removes the browser from the loop:

- no browser process, profile or cookie store;
- credentials read from a local file;
- direct login with the configured ICEGATE credentials;
- a journal designed to redact secrets.

## Protections

| Rule | How it is enforced |
|---|---|
| Stage never submits | `FORM_ACTION_ALLOWLIST` holds only `uploadDocs`; every POST passes an explicit allowlist |
| Submit needs a typed challenge | `SUBMIT <n> <plan_id>` covers the file hashes, sizes and codes; a changed file changes the challenge |
| Avoid repeat submit | one POST per attempt, a state-directory lock and a receipt per plan; these cannot detect submissions made elsewhere |
| Reduce secret exposure | journal fields and normal console output use the redactor; handoff URL query strings are removed |
| Never disable TLS verification | `verify` is always a CA bundle path, never `False` |
| Never retry a POST | only `GET`/`HEAD` are retried, once |
| Never store tokens | token and `JSESSIONID` live in memory for the life of the command |

## Install

Install [uv](https://docs.astral.sh/uv/getting-started/installation/) and Python 3.11 or newer. From the repository directory on Linux, macOS or Windows:

```sh
uv tool install .
icegate --help
```

Run `uv tool update-shell` and restart the terminal if `icegate` is not on your PATH. For development, `uv sync` followed by `uv run icegate ...` also works. On Windows, `uv tool install --editable .` keeps the installed command pointed at the checkout, so edits apply without reinstalling.

## Configure

```bash
icegate init           # creates .env
# Edit .env in your preferred text editor
icegate doctor
```

When run from the source checkout, the client uses the ignored `icegate-client/.env` by default. On Linux and macOS it must not be group- or world-readable. On Windows, mode bits do not enforce privacy: put `.env` and the state directory in a folder whose Windows ACL permits only your account, and verify its permissions yourself. The client does not validate Windows ACLs. An installed wheel
uses `.env` in the current directory by default.

```
ICEGATE_USERNAME=your-id
ICEGATE_PASSWORD=your-password
```

Environment variables with the same names override the file, which is handy for
one-off runs. `ICEGATE_STATE_DIR` and `ICEGATE_TIMEOUT` are optional.
To use another file instead of the default, pass `--env-file PATH` to each
command.

## Usage

```bash
icegate login                  # authenticate and probe the dashboard
icegate status                 # authenticate, rotate the token, probe again
icegate esanchit handoff       # open eSANCHIT and list staged rows
icegate esanchit doc-types "invoice" # search the bundled document codes
icegate esanchit stage a.pdf b.pdf --type 331000
icegate esanchit stage a.pdf --dry-run  # local validation only
icegate esanchit submit a.pdf --type 331000 --dry-run
icegate esanchit submit a.pdf --type 331000 --confirm 'SUBMIT 1 <plan_id>'
icegate filing upload signed.sb --dry-run
icegate filing upload signed.sb --confirm 'FILE 1 <plan_id>'
icegate ecopy search SB --from 2026-10-01 --to 2026-10-28
icegate ecopy sb --yesterday
icegate ecopy be --today
icegate ecopy search BE --location INMBD6 --job-number 123 --job-date 2026-10-28 --json
icegate ecopy download ack --filename <downloadUrl> --output acknowledgement.ack
icegate ecopy download --irn <irn> -o signed-copy.pdf
icegate ecopy search GATEPASS --from 2026-10-27 --to 2026-10-27 --json   # SB35 gatepass records
icegate report job-status --json                  # latest ~200 bills, every column
icegate my-iec --json                             # all IEC clients
icegate notifications --events                    # filing outcomes: submitted, rejected, validation failed
icegate ecopy lookup --window SB=2026-10-28 --window BE=2026-11-05 --events   # one login: one search per kind + notices, JSON
icegate parse-response FILE.nak --json            # offline: errors or numbers in an .ack/.nak ICEGATE mailed
icegate enquiry sb --location INMBD6 --sb-no 6817710 --sb-date 2026-09-14 --json   # public, no login
```

`ecopy sb`, `ecopy be`, `ecopy gatepass`, and `ecopy search` retrieve Shipping Bill (`SB`), Bill of Entry (`BE`) or Shipping Bill gatepass (`GATEPASS`) records
by date range, or by customs location, job number and job date. Dates use
`YYYY-MM-DD`. Add `--json` for the complete portal records, including fields
for available copies; the table shows job, document and location details.
`--today` and `--yesterday` use the calendar date in India. `--yestarday` is
also accepted as an alias for `--yesterday`.
Use either a relative-date flag, a `--from`/`--to` pair, or all three job
fields; they cannot be combined. The JSON `downloadUrl` field is a portal
filename, not necessarily a complete URL.
The portal may restrict the permitted date range. Search only lists records. To
download, use `--json` to find the `downloadUrl` or `irn` for the desired row.
The client remembers each search result's portal user ID in the local state
directory, scoped to your account, and uses it automatically for signed PDF
downloads. Search for the record first; if you have not searched for it, the
command will ask you to do so. `--user-id` is available as an explicit override.
The saved identifiers are not login credentials or session tokens. The signed action downloads a PDF;
the acknowledgement action downloads the portal’s `.ack` file. On Linux and macOS files are mode 0600; on Windows they inherit folder ACLs, which you must restrict. Existing destinations are never overwritten. On 2026-10-29, live
SB and BE signed PDF downloads succeeded. The acknowledgement endpoint
returned HTTP 409 for six sampled files; availability remains uncertain. A signed
download answering 409 means the portal is still retrieving an older document;
retry in about an hour. Gatepass records without an `irn` have no gatepass yet.

`notifications` reads the dashboard bell (read-only; it never marks anything read). Plain, it
prints a formatted table of messages; with `--events` it prints filing outcomes (newest first,
with `outcome`, `doc`, `job`, `date`, `location` and `detail`). Add `--days <N>` to filter within
the last N days (e.g. `--days 1` for today, `--days 2` for today and yesterday, `--days 7`, `--days 30`).
Add `--json` for machine-readable JSON. `submitted` means accepted for processing, not final.
Notifications have a date but no time.
Each filing event also carries `problem` and `errors`. `problem: "not_filed"` is a bare rejection
("... has been rejected." with no error code) or the portal's "error in processing ... try after some time":
ICEGATE did not take the file and filing it again is the fix. `problem: "failed"` means the file itself has
errors (a rejection with `Error code:` lines, or a Header, Field or DSC validation failure); `errors` holds each
code or message exactly as ICEGATE wrote it, so it needs correcting before another upload.
`ecopy lookup` logs in once and does the work of several commands for a script: repeat
`--window KIND=DATE` (SB, BE, GATEPASS) to search each kind from that date up to today (`--to` changes the end),
and add `--events` for the last 30 days of filing events. Repeat `--job-status KIND:LOCATION` (SB or BE) to also
read Enquiries > Job Status of that location (the files ICEGATE received there) in the same login. It prints one JSON object
`{"today", "ecopy": {kind: [rows]}, "events": [...] | null, "events_error": str | null, "job_status": {"SB:LOC": [rows] | null}}`;
a failed notices fetch fills `events_error` and a failed Job Status read gives `null`; neither fails the searches. The local cache of portal user IDs for downloads is one
`index.json` per account, not one file per record.

`report job-status` prints the portal's latest ~200 Shipping Bills (no date
filter), `my-iec` lists your IEC clients, and `enquiry sb` reads the public
Shipping Bill enquiry for one bill without logging in. All three are read-only
and accept `--json`.

`filing upload` accepts `.sb` and `.be` files containing signature and
certificate sections. It checks the section structure only: it does not
cryptographically verify the DSC or sign the file. `accepted_for_processing`
is the initial portal response, not a Customs filing result. Check the separate
ICEGATE status email. Each file is sent once, and an attempt receipt prevents
automatic resubmission; an uncertain response must be reconciled manually.
For a batch, processing stops at the first failed or unknown response and
remaining files are not attempted. The challenge printed by the dry run must
be copied exactly into the upload command. A local receipt prevents repeat
uploads only within the same state directory. After reconciling a previous attempt,
`--allow-duplicate` permits an intentional repeat; it can create a duplicate filing.

`submit` is two runs by design. The first prints the plan and a challenge; the
second, with `--confirm`, authenticates, hands off, uploads, re-checks that the
portal shows exactly the planned rows, and posts one `submitDocs`. Exit codes:
`0` verified response, `3` outcome unknown, `4` confirmation missing. Local
validation failures stop before submission.

`stage` performs the whole flow in one process: login, handoff, upload, then a
report. It prints the staged rows (file, start time, signature verdict, the
portal's own type field) and exits. `--doc-type` and `--doc-type-map` are
*plans*: the client checks each code against the row's real option list and
prints it, but the portal only persists a type when it submits.

Useful `stage` flags:

| Flag | Meaning |
|---|---|
| `--doc-type CODE` | plan one document code for every file |
| `--doc-type-map FILE=CODE` | per-file plan, repeatable |
| `--dry-run` | validate files and stop before any network call |
| `--append` | allow uploading when rows are already staged |
| `--allow-unsigned` | do not fail on missing signature markers |
| `--strict-limits` | treat portal size and count limits as errors |
| `--dump-html PATH` | save the post-upload page (private permissions on POSIX) for debugging |

Warnings and errors go to stderr; successful `--json` output goes to stdout.
ICEGATE expiry date strings are interpreted as India time (the portal does not
provide a timezone), independent of the computer’s timezone.

Workflow commands accept `--json`, `--env-file`, `--state-dir`,
`--no-journal` and `-v`.

## Fast Customs Operations with `icerun`

```bash
icerun "FILE_PATH"                         # Linux/macOS
scripts/icegate-run.py "FILE_PATH"         # Direct script
uv run scripts/icegate-run.py "FILE_PATH"  # Windows
scripts\upload.cmd "FILE_PATH"             # Windows launcher
```

Replace `FILE_PATH` with the path to your folder containing the files. The folder can be anywhere. Note: `upload` remains available as an alias for `icerun`.

### Core Daily Commands

1. **Filing & Signing a Folder:**
   ```bash
   icerun /path/to/folder            # Signs, uploads, tracks SB/BE, copies table to clipboard
   icerun /path/to/folder --dry-run  # Preview files and codes without signing or uploading
   ```

2. **Viewing Past Run History:**
   ```bash
   icerun history /path/to/folder    # Merges all completed runs and copies combined table to clipboard
   icerun history /path/to/folder --select  # Interactively pick a specific past run (alias: --ls)
   ```

3. **Live ICEGATE Status Checks:**
   ```bash
   icerun check                      # Recent dashboard notifications (default: 1 day)
   icerun --notices                  # Recent dashboard notifications (default: 1 day)
   icerun check --days 2             # Notifications from last 2 days
   icerun check sb                   # Today's Shipping Bills (--days 1, the default; --days 2 adds yesterday)
   icerun check sb --days 7          # Last 7 days of Shipping Bills
   icerun check be --days 30         # Last 30 days of Bills of Entry
   icerun --sb --days 7 --job 893    # one fetch, filtered here: --job N (also N plus a two-digit year) and --loc CODE
   icerun --be --days 30 --loc INHDD6 --json
   ```

4. **Looking up and re-filing finished uploads:**
   ```bash
   icerun /path/to/folder --yes --wait 0        # upload and archive only: no waiting, no portal checks
   icerun --lookup Done/<ts> [Done/<ts> ...]    # ONE login for all runs; one JSON line per SB/BE job
   icerun --refile Done/<ts> --yes              # file a "not filed" / "not received" run again, once (--dry-run shows the plan)
   icerun --parse-response FILE                 # offline: read an .ack/.nak ICEGATE mailed, one JSON line
   ```
   `--lookup` reads the signed `.sb`/`.be` files of the given completed runs, makes one portal lookup and
   prints one JSON line per job on stdout (notes go to stderr):
   `{"run", "file", "kind": "sb"|"be", "location", "job", "status", "number", "date", "draft", "note",
   "notice": {"message", "date"} | null, "errors": [...], "refiled": bool}`. `status` is `found`
   (number registered; `number` and `date` filled; the run's `draft-sb.html`/`draft-be.html` is written once
   every job of that kind in the run is found or rejected, without the rejected ones, and never overwritten), `pending` (nothing yet), `multiple`
   (more than one matching record), `not_filed` (ICEGATE's newest notice says it did not take the file:
   filing again is the fix), `not_received` (Job Status lists no row for this location and job received after the
   upload time in `.uploaded.json`, and the upload is over 1 minute old (after a refile it is counted from the refile and is 5 minutes):
   ICEGATE never got the file; filing again
   is the fix; if Job Status or the notices cannot be read the job stays `pending`), `failed` (errors in the file: `errors` has every line exactly as ICEGATE gives it,
   and `draft-error.html` in the run folder lists Job No, file name and each error), or `unreadable` (location or job
   not readable from the file). "Header validation failed" notices are ignored (a duplicate upload gets one, and it says
   nothing about the first). A rejection counts only if its notice is newer than the upload (a later
   "submitted" notice cancels an earlier rejection, and a number found beats a rejection). Exit 0 means the
   lookup worked, whatever the statuses; exit 1 means login or network failure or a folder that is not a run.
   Right before every filing upload (whatever `--wait` is) the script counts the notices ICEGATE already holds for
   each SB/BE job and stores the count as `baseline` in `Done/<ts>/.uploaded.json`; `--lookup` and `--refile`
   then count only notices newer than that. If the notices could not be read, the upload still goes ahead and
   `baseline` is null: `--lookup` still reports the status with a "no baseline" note (judged by upload day
   only), and `--refile` refuses a `not_filed` job ("no baseline ... check the notices by hand"). A
   `not_received` job has no notice to confuse, so it is refiled without a baseline if the upload is under
   24 hours old. Runs made before this existed have no baseline either.
   `--refile` uploads the archived signed file again without signing, only when a job is `not_filed` or `not_received`, and at most once per run (recorded in `Done/<ts>/.uploaded.json` before sending, so
   a second try or a crash cannot repeat it). It needs `--yes`.

   `--parse-response FILE` reads the `.ack` or `.nak` result file that ICEGATE mails after an SB or BE upload
   (offline, no login) and prints `{"type": "ack"|"nak", "doc": "SB"|"BE", "jobs": [{"location", "job", "job_date",
   "number", "date", "errors": [...]}]}`. A nak lists each distinct error per job (a BE error names the IGM, MBL and
   HBL it is about); an ack carries the SB or BE number and date (a BE ack has no job number). Anything that is not an
   SB/BE result file exits 1.

5. **Machine interface (for programs such as a mail monitor).** The caller never needs to know ICEGATE's
   folder layout, token or signer details; it calls these and reads their output:
   ```bash
   icerun --token                                        # JSON line; exit 0 token plugged in, 1 not
   icerun JOB_FOLDER --yes --type CODE --wait 0 --json   # sign + upload + archive; stdout = ONE JSON line
   icerun --lookup RUN_DIR [RUN_DIR ...]                 # as above: one JSON line per SB/BE job
   icerun --drafts DIR [DIR ...]                         # read only: the reply tables, one JSON line each
   ```
   - `--token`: `{"token": "HYP2003", "usb": "2ccf:080a", "present": true|false}`. Read only (sysfs; on an `rsign` client with no local token, it asks the host).
     `ICEGATE_TOKEN_USB=vendor:product` overrides the id.
   - `--json` on an upload: narration goes to stderr, stdout holds exactly one final line
     `{"ok": true, "runs": [{"dir": "/abs/Done/<ts>", "kind": "filing"|"esanchit", "files": ["name_Signed.ext", ...],
     "draft": "/abs/Done/<ts>/draft-esanchit.html" | null}]}`. One entry per upload group; an eSANCHIT and an SB/BE
     upload of one folder share the same `dir`. `draft` is the eSANCHIT reply table (it exists at once); it is always
     `null` for `filing` (the numbers come later: `--lookup` returns each job's `draft`). When the run stops
     (exit 1) the line is `{"ok": false, "error": "...", "runs": [...uploaded before the stop...]}`. `--json` never
     prompts: it needs `--yes`. `--dry-run --json` prints `{"ok": true, "runs": []}`.
   - `--drafts`: for each job folder (holding `Done/`) or completed run, one line
     `{"run": dir, "kind": "esanchit"|"sb"|"be"|"error", "draft": path}`, ordered eSANCHIT, SB, BE, error. `error` is
     the rejection table; reply wording is the caller's.
   - The signer is always started with `SIGN_ALL_IN_TERMINAL=1`, so no terminal window opens whatever the caller's
     environment; callers do not set it.

---

A personal workflow around the client, not part of it. Both scripts are plain Python and
system-neutral. The signer is separate: on Linux `icegate-sign` finds the vendor
`libcastle_v2.so` in `~/.local/lib/hyp2003/`; on Windows the driver EXE from the token
vendor installs `eps2003csp11v2.dll` in `System32`, and `sign-all.py` passes it to
`icegate-sign` as `ICEGATE_PKCS11_MODULE`. Install the signer once per machine:
`git clone https://github.com/quantavil/icegate-sign` to `~/Documents/icegate-sign`
(or set `ICEGATE_SIGN_DIR`); it runs in its own uv environment. To sign with a token plugged into
another machine, run `remote/rsign setup client` from `icegate-sign`. `--no-sign` lets
the upload half run anywhere on files signed elsewhere. The script declares its own
dependencies (`questionary` for the prompts, `rich` for the tables and spinner, `pymupdf` to flatten PDFs) in a header, so `uv` installs it on first run; the client's
own dependencies are unchanged. It does this, in order:

1. **Sign.** Each unsigned PDF is first flattened to page images (PyMuPDF, 120 dpi colour;
   old signatures become part of the image, the original goes to
   `FOLDER/.original/`, text is no longer selectable). Unsigned `.pdf`, `.sb` and `.be` files are then signed by running
   `scripts/sign-all.py FOLDER` as a separate program (`--no-sign` skips this). The
   signer alone handles the token and PIN; the script never sees them.
2. **Pick files.** A checklist of the signed files (all ticked). Uploaded names and
   original-file hashes are recorded in each run's `Done/<run>/.uploaded.json`; the `Done`
   folder is the only memory, with nothing in global state. A different original with a
   previously used name can be signed and uploaded; a known identical original is stopped.
   An upload whose outcome is unknown (client exit 2, 3 or 130) is recorded there too, with
   `"status": "unknown"`, and its files stay in the folder: check the portal and mail, then
   delete that Done run to allow another upload. A refusal before anything was sent (exit 1)
   records nothing. To upload a file again on purpose, delete the Done run that holds it;
   deleting `Done` forgets everything. When a file you are about to sign matches an earlier run, an
   interactive `icerun` lists every such run (all its files, any SB/BE number already known) and asks
   "Delete that run and upload again?", default No, even with `--yes` (a second filing is never
   automatic). On yes the run goes to the desktop trash (`gio trash`), else `Done/.deleted/<run>`
   (dot-folders are not runs), and the same invocation signs and uploads. On no, without a terminal or
   with `--json`, it stops as before.
   Signing is isolated to files that need it, so existing signed files are not replaced.
   If a run is cancelled after signing, it can resume while both files remain unchanged
   (the marker is `Done/.pending.json`, dropped once the files are recorded);
   if either changes, review and remove the stale signed copy before signing again.
3. **Pick the document type per PDF.** A searchable list of every code in
   `document_codes.txt`, with the best guess from the file name pre-selected, so Enter
   accepts it. What you filed before comes first: the code the same words (digits ignored)
   were filed under most, else that of a word which meant one code at least 80% of the time
   over three or more filings. This history is `<state-dir>/code-history.json`, kept per
   machine; every submit adds the codes you chose or passed. Fill it once from your sent
   IRN/DRN mails with `uv run python scripts/learn-codes.py` (needs a signed-in `gws`).
   When the history says nothing, the guess comes from the catalogue: a multi-word catalogue name
   found whole in the file name, such as "commercial invoice", or "invoice" plus
   "packing list" meaning 331000. `INV` and `PL` are read as invoice and packing
   list, so `INV&PL 123` gets 331000; `INV` alone only suggests candidates.
   Without a terminal the history is not used: it takes a code only when exactly one catalogue
   entry fits, otherwise 331000.
4. **Confirm.** It shows the selected files, PDF document types and validation summary,
   then asks once; `--yes` skips the question and is needed when not on a
   terminal. It then passes the plan's challenge to the client's `--confirm`. An
   unknown outcome stops the run with "do not re-run".
5. **Draft and archive.** It writes the reply as HTML tables (eSANCHIT from the
   receipt, SB and BE from an e-copy search using the location, job number and job date read from the SB or BE file; the number can take a couple of minutes to appear,
   so it re-checks every 60 s for up to `--wait` seconds, default 600 (`--wait 0` uploads and archives only, with no portal checks at all; look up later with `icerun --lookup`), and Ctrl-C skips it. Each round is one login that searches every kind from the file date to today and reads ICEGATE's notifications, and the whole table is filtered locally. A notice that the job was not filed, or failed with errors, ends its wait at once, prints the portal's message and every error, writes `draft-error.html` for failures, and the run exits with an error after the other tables are made. Only notices that appear after the upload count, because job numbers repeat), copies each
   table to the clipboard as rich text the moment it exists (IRN/DRN first, then the SB and BE tables when they appear; paste in between) (`wl-copy` or `xclip` on Linux, Windows PowerShell; macOS `osascript` is
   in the code but untested), and moves the
   originals, signed files and drafts into `Done/<timestamp>/` inside the folder. That
   folder is created after every upload and is safe to delete.

To show and copy tables from a completed run, use `upload "FILE_PATH" --recheck`,
replacing `FILE_PATH` with that run's specific `Done/<timestamp>` folder, wherever it is located.
If both tables exist, both are printed and the
last is copied; use `--table esanchit`, `--table sb` or `--table be` to copy one specifically.
If an SB or BE table was not created, recheck makes one read-only lookup (one login for all jobs and kinds) using the
archived file, and reports any not-filed or failed notice the portal holds for that job. It never signs or uploads.
Recheck performs one lookup by default; add `--wait 600` to wait up to ten minutes
for a missing SB or BE number. An existing saved table is displayed without a network lookup.

To choose a recent completed run interactively, use `upload "FILE_PATH" --ls`.
Here `FILE_PATH` is the working folder or its `Done` folder. The picker lists runs
newest first with their file names (or "Show all completed runs combined" to view and copy all);
selecting one rechecks it and copies the table.
Use `upload "FILE_PATH" --all` to show and copy all completed runs combined into one table without selecting interactively.
Use `--table sb`, `--table be` or `--table esanchit` to filter which table to copy.

For an `.sb` or `.be` file the customs location is read from the file itself (the first field of its
`<TABLE>SB` or `<TABLE>BE` record); there is no option for it. If the files name different locations or none can be read, the run stops before anything is sent. The SB lookup also uses the job number and date in that record, regardless of the filename. A BE file whose location or job cannot be read is still uploaded, but gets no BE-number check. `--dry-run` lists signed and unsigned files and guessed codes without signing or uploading. If a run
stops after an upload, check the portal and mail before trying again.

| Piece | Owns | Never does |
|---|---|---|
| `scripts/sign-all.py` (holds the PIN; never commit it) | the token, the PIN, writing `name_Signed.ext` | talk to the portal |
| `icegate` client | login, plan, challenge, upload, receipts, e-copy | sign, or read the PIN |
| `scripts/learn-codes.py` | fill the code history from your sent mail (read-only) | upload anything |
| `scripts/icegate-run.py` | the prompts, code guess, calling the signer and client, draft, `Done/` | touch the PIN or token, bypass a client gate |

## What the client checks before uploading

- `%PDF-` header and at least one page;
- not encrypted;
- a signature field, validated with **pyHanko**: all signature digests and CMS
  values must verify and the last signature must cover the entire file;
- file count, per-file size and duplicate names.

Trust is separate from integrity. The PDF validator currently has no trust
roots configured, so it cannot establish signer trust.

`stage` warns if a signature cannot be parsed; `submit` refuses by default.
A signature that parses but fails validation is rejected by both commands.
Both accept `--allow-invalid-signature` as an explicit override. A rejected
submission may still leave a record.

## Limits: what each source says

The published numbers disagree, so they are taken from the live page rather than
from documentation. Everything below was read on 2026-10-28.

| Source | Per file | Per batch | Notes |
|---|---|---|---|
| ICEGATE FAQ (`/help/faq`) | "lesser than 1 MB" | "max 5 documents" | stale |
| eSANCHIT step-by-step PDF (2022-04) | 1 MB | "maximum 5 documents" | stale |
| Upload dialog, live page text | "Maximum size per file is 2 MB." | "The total number of maximum files are 5 per DRN." | current |
| Upload dialog, live JS | `maxSize = parseInt('2097152')` = 2 MiB | `upoadSize > 10485760` for a broker account | per-request cap, not per batch |

Three details that the visible text does not tell you:

- **The client-side per-request cap is 10 MiB, despite the 50 MB message.** The
  JS has one branch per user class: 52 428 800 bytes for agency users and
  10 485 760 for broker accounts, but both branches print "Maximum of 50 MB is
  allowed per request." Five 2 MiB files already reach the 10 MiB ceiling, so
  this is a client-side check; server enforcement has not been established.
- **The five-file check does not actually run.** `numberOfFileCheck()` reads
  `documentBean.maxFile`, which the server never substitutes, so the comparison
  is a number against the jQuery function and is always false. The rule is a
  sentence in the help text, not an enforced client limit. Whether the server
  enforces it is unknown.
- **The dialog accepts PDF/Doc/Docx/jpg/jpeg; this client still only sends
  signed PDFs.** Filenames must be unique, which preflight enforces.

Practical numbers used by the client: 2 MiB per file, 5 files per DRN and the
live page's per-request cap. The page is re-read after the handoff, so a change
there is honoured without a release. `--strict-limits` turns the size and count
warnings into errors.

## Protocol notes

Everything below was observed against the live portal on 2026-10-28.

| Step | Request |
|---|---|
| Login | `POST https://foservices.icegate.gov.in/identity/ext-login` |
| Refresh | `POST /identity/refresh-token` (only before expiry) |
| Dashboard | `POST /dashboard/services/get` |
| Handoff | `POST /esanchit/esanchitDynamicUrl` |
| Upload | `POST https://www.icegate.gov.in/esanchit/uploadDocs` |
| Submit | `POST https://www.icegate.gov.in/esanchit/submitDocs` |

- The password field is base64 of AES-128-ECB/PKCS7 using the key published in
  the public bundle. It hides the password from casual inspection in the
  request body; it is not a secret.
- The dashboard token lasts exactly ten minutes. Activity does not extend it.
  Refresh issues a new ten-minute token, but only while the old one is valid;
  after expiry the API returns HTTP 409 `auth error..!!!`.
- The handoff ticket is a bearer value in the query string. It must be used
  immediately and never logged.
- `www.icegate.gov.in` sends only its leaf certificate and omits the issuing
  intermediate. The client appends `Entrust DV TLS Issuing RSA CA 2` to the
  `certifi` bundle at runtime. Verification stays on.
- Redirect chains answer with `http://` URLs. Each hop to an `icegate.gov.in`
  host is upgraded to HTTPS before the request is made.
- `uploadDocs` returns the staging page directly. Its rows carry read-only
  `DRN`/`IRN`/`digiSignValidated` inputs that stay empty until `submitDocs`,
  which is also the only action that reads `detailBean[N].docTyp`.

## Staging is ephemeral

A live upload on 2026-10-28 confirmed the shape of the queue:

- `uploadDocs` answers with one row per file, but `DRN`, `IRN`,
  `digiSignValidated` and the document type are read-only inputs that are still
  empty or unset after the upload.
- The row's type widget is a plain `<select
  name="detailBean[N].docTyp">` with no `onchange` handler and no save
  endpoint. Its `NONE` option means "not chosen".
- The queue is bound to the eSANCHIT `JSESSIONID` and `tabId`. A fresh handoff
  opens an empty page, so rows staged by a previous command are gone.

In short: staging validates the file and parks it in the current session. DRN,
IRN, the signature verdict and the chosen document type are created only by
`submitDocs`, which `icegate esanchit submit` posts in the same process.

## Document type planning

The portal's document-type options are full strings such as
`101000-Registration Document`. `icegate esanchit doc-types` searches the same catalogue
locally. `--doc-type` / `--doc-type-map` cross-check the requested codes
against the options the row itself offers, then print them in a
`planned type (not saved)` column.

Nothing is POSTed for a type. A requested code that the row does not offer is
reported as a warning, and the upload is kept.

## Submit: one attempt per plan

The portal has no undo, so submission is a state machine rather than a request:

| Step | What happens |
|---|---|
| plan | files are hashed, codes resolved, `plan_id = sha256(name,size,sha256,code)[:12]` |
| challenge | the user must pass `--confirm 'SUBMIT <n> <plan_id>'` |
| lock | `filelock` on `<state-dir>/submit.lock`; a second process is refused |
| receipt check | `<state-dir>/receipts/<plan_id>.json` exists means this exact plan already ran |
| upload | the validated file snapshot is checked against the plan, uploaded, and the resulting rows compared to the plan |
| submit | one `POST submitDocs` carrying `tabId` and `detailBean[N].docTyp` |
| dispatch guard | write an `unknown` receipt before the submit request, so an interrupted process blocks a repeat |
| result | `submitted` (matching rows, 16-digit DRN and IRNs, and verified signatures) or `unknown` |

`unknown` means the request may or may not have been accepted: a timeout, a
5xx, or a 200 without a DRN. The client writes the receipt, prints where it is
and exits 3. It never retries, because a retry can create a second DRN.

Receipts are JSON, one per plan (mode 0600 on POSIX). `--allow-duplicate` is the only way
to submit the same plan again, and it has to be typed on purpose.
These local protections reduce duplicate risk but cannot guarantee exactly-once
processing. The guard covers only the same plan in the same state directory; it
cannot detect submissions made elsewhere or plans with different names or codes.
Check confirmation mail for existing uploads before submitting.

## Known limits

- Browser-free login worked without an OTP challenge in live tests. Per the
  user's request, the client has no OTP fallback; rejected logins stop.
- Other submit response shapes and automated reconciliation remain unverified.
- No delete, no beneficiary editing, no CSV tracking.

## Journal

Each run writes `~/.local/state/icegate-client/runs/<timestamp>-<pid>.jsonl`,
mode 0600 on POSIX. It records intent (file names, sizes, SHA-256, document codes),
protocol outcomes (status codes, hop paths, query parameter *names*), and
staged row identifiers. It never records tokens, session ids, OTPs, passwords,
cookies or handoff URLs with their query strings.

The former top-level `stage`, `submit`, `handoff`, and `doc-types` commands now live under `icegate esanchit`; update any scripts that used the old names.
