---
name: tabiew
description: Drive a running tabiew (`tw`) table viewer from the CLI with `tw ctl` — find the instance the user already has open, read its tabs, schema and rows, and steer what they see with filters, column selections, ordering, SQL tabs, row selection and imports, or export the current view. Use whenever the user has a CSV, TSV, Parquet, JSON, Excel or SQLite file open in tabiew, mentions tabiew or `tw`, asks about "the table I'm looking at", or wants data shown, filtered, sorted or queried in a pane rather than printed into the conversation.
---

# tabiew remote control

tabiew (`tw`) is a terminal viewer for tabular files. The TUI is the user's;
`tw ctl` is how you read and steer it, the way `hunk session` drives Hunk.
Every command prints JSON and targets one instance by `--pid`.

## 1. Find the instance

Attach to what the user already has open before opening anything:

```bash
tw ctl ps 2>/dev/null          # JSON array of pids, e.g. [49426]
```

- **One pid:** use it.
- **Several:** tell them apart by what they hold
  (`tw ctl schema --pid <pid> | jq -r '.schema | to_entries[] | "\(.key)\t\(.value.origin)"'`)
  and, inside tuios, by pane: `ps -o tty= -p <pid>` gives `ttysNNN`, which
  matches the `tty` (`/dev/ttysNNN`) of a window in `tuios list-windows --json`.
  Ask the user when that still leaves more than one.
- **None:** open one (section 5) when the user wants the data shown, or ask them
  to open the file in tabiew.

`tw ctl ps` lists instances only; it says nothing about which pane or file.

## 2. Read what the user sees

```bash
tw ctl tabs   --pid <pid>                       # tabs, each a stack of views; "selected" is the active tab
tw ctl schema --pid <pid>                       # loaded tables: origin file, height/width, per-column dtype, nulls, min, max
tw ctl rows   --pid <pid>                       # the rows on screen in the current view
tw ctl rows   --pid <pid> --offset 0 --count 50 # any slice; "total" is the view's row count
```

- A tab holds a **stack**: the loaded table first, then one entry per filter,
  selection, ordering or query on top (`description.key` names the step,
  such as `Table`, `Filter` or `Query`; `val` holds the expression).
  The top entry is what the user sees.
- Every `tw ctl` command acts on the **top view of the selected tab**. Run
  `tabs` first when the user may have moved since your last call.
- `schema` answers "what columns, how many rows, any nulls, what range" without
  reading rows. Prefer it to paging through `rows`.
- Rows come back as objects keyed by column name; nulls are `null`.

## 3. Steer the view

Each of these pushes a new view onto the selected tab, built from the current
top view, and the user sees it at once:

```bash
tw ctl filter --pid <pid> "delay_min > 5 AND origin = 'NO201'"   # WHERE clause
tw ctl select --pid <pid> "train, delay_min, price / area AS ppa"  # select list, expressions allowed
tw ctl order  --pid <pid> "delay_min DESC, train"                  # ORDER BY clause
```

They compose: filter, then select, then order, each on the result of the last.
The reply is the new view's shape (`{"height": 2, "width": 5}`); a zero height
means the filter matched nothing, and the user is now looking at an empty table.

```bash
tw ctl sql --pid <pid> "SELECT origin, avg(delay_min) AS avg_delay FROM trains GROUP BY origin"
```

- `sql` opens a **new tab** and selects it. `FROM _` is the current view;
  any table name from `schema` (the file's stem, `trains_2` for a second
  import) works too, so joins across loaded files are possible.
- The SQL is Polars SQL: strings in single quotes, column names with spaces or
  capitals in double quotes.

```bash
tw ctl tab-switch --pid <pid> --tab-idx 0     # 0-based, in the order "tabs" lists them
tw ctl row-select --pid <pid> --row-idx 12    # 0-based (the TUI's go-to-line is 1-based); scrolls it into view
tw ctl rm-tab     --pid <pid> --tab-idx 2     # can close the last tab, leaving tabiew empty
tw ctl import csv --pid <pid> /abs/path.csv [--separator ';'] [--no-header]
```

- `import <format>` (csv, parquet, json, jsonl, arrow, avro, fwf, sqlite, excel,
  logfmt, html, markdown) loads a table into a new tab **without switching to
  it**, and replies with the table names it added. Pass an **absolute path**:
  the source goes to the instance as written, and a relative one resolves
  against tabiew's folder, not yours. `tw ctl import <format> --help`
  lists each format's options.
- There is **no command to pop a view or clear a filter**. The user steps back
  in the TUI; you can only add views, switch tabs or close tabs. To show a
  different cut of the original data, prefer `sql ... FROM <table>` in a new
  tab over stacking a contradicting filter.

## 4. Export for your own analysis

```bash
mkdir -p "$TMPDIR/tabiew"
tw ctl export csv --pid <pid> "$TMPDIR/tabiew/view.csv"   # also tsv, json, jsonl, parquet, arrow, avro, markdown
```

Writes the current view, with its filters, selection and ordering. Always
export into `$TMPDIR/tabiew/`, with a new file name: inside nono that is the
only place the guard (below) lets an export go, and nono's `TMPDIR` is
writable by you and readable by everyone. Copy the file elsewhere afterwards if
it should be kept. For anything beyond a few dozen rows, export and work on the
file (`nu`, `jq`) instead of pulling it through `rows`.

## 5. Open a new instance

Only when nothing is open, or the user asks for a fresh one. Inside tuios,
sandboxed or not (a sandboxed agent's split runs through the tuios gate and
starts tabiew in the sandbox too):

```bash
tuios split-window right --no-focus --name 'tw data.csv' --cwd '/abs/dir' -- tw '/abs/dir/data.csv'
```

- tw is the pane's own process here, so the `pid` of that window in
  `tuios list-windows --json` is the pid `tw ctl` takes, and quitting tabiew
  closes the pane.
- Several files: list them all (one tab each), or `--multiparts a.csv b.csv`
  to concatenate them. `-f <format>` overrides detection from the extension;
  `--separator ';'` for semicolon CSVs.
- If `split-window` answers `forbidden` (an older setup that drops the
  `admin` grant), or outside tuios: give the user
  `agent-sandbox tw '/abs/dir/data.csv'` to run, then attach with `tw ctl ps`.
  Started that way tabiew runs in the same nono profile as you (see below).

## Etiquette

- The user may be reading or working in the instance. Say what you changed
  ("filtered to delays over 5 minutes: 2 of 5 rows"), don't stack views
  silently, and close only tabs you opened.
- Don't capture the pane to check the result: `tabs` and `rows` report what it
  shows.

## Inside nono

Work with a tabiew started as `agent-sandbox tw <file>`: it reads its config
and theme, answers `tw ctl` from inside the sandbox, and does its `import` and
`export` under the same nono profile as you, so they reach no further than you
do. A plain `tw` runs outside the sandbox, and the rest of this section is
about that case.

`tw ctl` has no authentication, and the **target instance does the file work**:
`import` reads and `export` writes with tabiew's permissions, and the user's
tabiew runs outside the sandbox. Unchecked, that lets a sandboxed agent read or
write files nono denies it, or fetch URLs past its proxy. The
`tabiew-ctl-guard.py` hook therefore denies, inside nono only:

- `import` of a URL, of a relative path, or of a file you cannot read yourself;
- `export` anywhere but `$TMPDIR/tabiew/`, or onto an existing symlink or hard link;
- either one inside `$(...)`, backticks, `eval`, a subshell or a script file.

Write these as plain commands with literal paths (`"$TMPDIR/..."` is fine). A
denial is the boundary working: don't route around it. To show the user a file
outside your reach, give them the `tw ctl import` command to run.
`sql`, `filter`, `select` and `order` stay open: tabiew's SQL has no
file-reading table functions (`read_csv` is "not a supported table function").

## Errors and sandbox noise

- Failures print `{"error": "..."}` and exit 1. A SQL error names the parser
  problem (`Filter 'x >' failed: sql parser error: ...`); nothing changes in the
  TUI.
- `No reply received from <pid> within 2 seconds`: the pid is gone or not a
  tabiew. Run `tw ctl ps` again.
- `tw ctl` talks to the instance over iceoryx2 shared memory under
  `/private/tmp/iceoryx2` and `/private/tmp/tabiew_*`. tabiew swallows IPC
  errors, so a broken channel shows only as `tw ctl ps` printing `[]` while a
  tabiew is open. That happens when a process could not remove its segments
  on exit and left the service half-destroyed: report it to the user rather
  than clearing those files yourself. Keep `2>/dev/null` before piping to `jq`.
