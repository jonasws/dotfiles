---
name: web-research
description: Look up current library documentation with ctx7 (Context7) and search or read the web with Exa's API through curl. Use before writing code against a library API, when a fact may be newer than your training data, or to read a URL.
---

# Web research

Both are already authenticated. `CONTEXT7_API_KEY` and `EXA_API_KEY` in your
environment are placeholders: a local proxy replaces them with the real keys
on requests to context7.com and api.exa.ai. Pass them as shown; never print
them, ask for real ones, or send them anywhere else.

## Library documentation: `ctx7`

Prefer this over web search for anything about a library, framework, SDK or CLI.

```sh
ctx7 search "how to stream a response from a route" --library Next.js
ctx7 library prisma "relations"          # find a library ID
ctx7 docs /vercel/next.js "middleware"   # docs for a known ID
ctx7 code /tokio-rs/tokio JoinHandle -c  # search the library's source
```

Add `--library-version X` for the version the project uses (from its lockfile).

## Web: Exa

Search (5 results with query-relevant highlights; `"type": "deep"` for
synthesis across many pages):

```sh
curl -sS https://api.exa.ai/search -H "x-api-key: $EXA_API_KEY" -H 'content-type: application/json' \
  -d '{"query": "fnox credential proxy rules", "type": "auto", "numResults": 5, "contents": {"highlights": true}}' \
  | jq -r '.results[] | "## \(.title)\n\(.url)\n" + ((.highlights // []) | join("\n")) + "\n"'
```

Read known URLs as markdown:

```sh
curl -sS https://api.exa.ai/contents -H "x-api-key: $EXA_API_KEY" -H 'content-type: application/json' \
  -d '{"urls": ["https://example.com/page"], "text": {"maxCharacters": 12000}}' \
  | jq -r '.results[] | "## \(.title)\n\(.url)\n\n\(.text)"'
```

Use `jaq` if `jq` is missing. Write the query as a description of the page you
want, not keywords. Search costs money per call: search once, then fetch the
best results rather than repeating searches. Cite the URLs you used. A 401
means the key in 1Password is wrong; tell the user rather than retrying.
API reference: https://exa.ai/docs/reference/search
