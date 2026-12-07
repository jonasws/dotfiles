-- nono's approval requests (nono/approvals/bridge.py) as a question in every
-- connected Rex app, the iOS app included. The bridge runs
-- `rex do nono_approval` beside `tuios ask-human` and takes the first answer.
-- A sandboxed agent cannot reach Rex's socket, so it can neither run this
-- action nor answer the question.

local ITEMS = {
  { id = 'once', title = 'Allow once', subtitle = 'This connection only' },
  { id = 'session', title = 'Allow this session', subtitle = 'Same host and port until the agent exits' },
  { id = 'deny', title = 'Deny' },
}

rex.action {
  name = 'nono_approval',
  title = 'nono: Ask About an Agent Request',
  args = { question = 'string', timeout = 'number' },
  run = function(_, args)
    local answer, why = rex.ui.pick {
      title = args.question or 'An agent in nono asks for access',
      placeholder = 'Allow or deny',
      items = ITEMS,
      timeout = args.timeout,
    }
    return { answer = answer, reason = why }
  end,
}
