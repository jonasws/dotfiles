---
name: norsk-expert
description: Start the local Norwegian language expert, Pi running NB's Borealis 2 model on this laptop, in a tuios pane beside the conversation, or ask it once for a rewrite. Use when the user asks to "fire up the Norwegian language expert", "norsk-ekspert", "the Borealis model", or wants an email or text in Norwegian (or English) worded, polished or proofread by the local model rather than by you.
---

# Norwegian language expert

`norsk-expert` (in `~/.local/bin`, from `~/dotfiles/bin/norsk-expert`) starts
`llama-server` with Borealis 2 on port 8091, runs Pi against it with the read, edit and write tools in the drafts folder
(`~/Documents/utkast`),
and stops the server when Pi exits. Both run in the `liflig-norsk` nono profile:
no network but that localhost port, so text given to it stays on the laptop.
The model takes about 13 GB of the laptop's
32 GB while loaded. After 3 minutes without a request the server frees it and
loads it again on the next one (about 2 s), so an open but idle pane costs
little. Only one instance runs at a time: a second launch refuses while port
8091 is busy.

## First: are you in the agent sandbox?

`echo $NONO_CAP_FILE`. Set means you run inside nono, and neither form below
works: nono cannot nest, so the launcher refuses, and the sandbox cannot read
tuios's config, so `tuios actions run norsk-expert` fails too. That is the
setup, not a fault: don't try other routes. Hand it to the user instead:

1. Finish the text yourself first, in your reply, so the user has the draft
   to paste. The expert cannot read your repo, and you cannot write its
   drafts folder (`~/Documents/utkast`).
2. Ask: `tuios ask-human 'Open the Norwegian language expert (tools menu, N) to polish the draft?' -o yes -o no`.
3. On yes, tell the user which text to paste and what to ask it for, in one
   line they can copy, such as `Forbedre denne e-posten (formell tone): ...`.

Unset: start it yourself, as below.

## Open it in a pane

The user can open it from the tuios tools menu (`N`, "Norwegian language
expert"). From a conversation outside the sandbox:

```sh
tuios start-agent norsk-expert --name norsk-expert --focus --grants none \
  --cwd "$HOME" --ready-timeout 180000 [--prompt 'TEXT']
```

- `--prompt` types a first message once Pi is ready, such as
  `Forbedre denne e-posten: ...`. Pass the user's draft as it is.
- Loading the model takes a while before Pi shows; the generous
  `--ready-timeout` covers that.
- An idle pane frees the model on its own; closing it ends the server too.
  For a single question, the one-shot form below needs no pane at all.

## One question, no pane

```sh
norsk-expert -p 'Forbedre denne e-posten: ...'
```

It loads the model, prints the answer and stops the server. Expect the load
time on every call.

## When it fails

- `port 8091 is already serving a model`: an expert is open already. Use that
  pane (`tuios list-agents`) instead of starting another.
- `llama-server exited` with a cache error: the model isn't downloaded. Tell
  the user to run `llama-server -hf NbAiLab/borealis2-26b-a4b-preview-gguf:Q3_K_M --no-mmproj`
  once; the launcher never downloads, so it can't start a multi-GB fetch.
- The log is `~/.local/state/norsk-expert/llama-server.log`.
