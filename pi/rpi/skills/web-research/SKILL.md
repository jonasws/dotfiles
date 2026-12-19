---
name: web-research
description: Look up current library documentation with ctx7 (Context7) and search or read the web with exa (Exa). Use before writing code against a library API, when a fact may be newer than your training data, or to read a URL.
---

# Web research

Two shell commands, both already authenticated. Never ask for, print or set
their API keys: `CONTEXT7_API_KEY` and `EXA_API_KEY` inside them are
placeholders, and the real keys are added outside your process. Each command
can reach only its own service.

## Library documentation: `ctx7`

Prefer this over web search for anything about a library, framework, SDK or CLI.

```sh
ctx7 search "how to stream a response from a route" --library Next.js
ctx7 library prisma "relations"          # find a library ID
ctx7 docs /vercel/next.js "middleware"   # docs for a known ID
ctx7 code /tokio-rs/tokio JoinHandle -c  # search the library's source
```

Add `--library-version X` for the version the project uses (from its lockfile).

## Web: `exa`

```sh
exa search "fnox credential proxy rules"          # 5 results with highlights
exa search -n 10 --text "Raspberry Pi 5 PCIe gen 3 stability"
exa search -t deep "compare X and Y as of this year"
exa fetch https://example.com/page                # page text as markdown
```

Write queries as a description of the page you want, not keywords. Cite the
URLs you used. `exa search` costs money per call: search once, then `exa fetch`
the best results rather than repeating searches.
