-- nono's approval requests (nono/approvals/bridge.py) as a question in every
-- connected Rex app, the iOS app included. The bridge runs
-- `rex do nono_approval` beside `tuios ask-human` and takes the first answer.
-- A sandboxed agent cannot reach Rex's socket, so it can neither run this
-- action nor answer the question.

local ITEMS = {
  { id = 'once', title = 'Allow once', subtitle = 'This connection only' },
  { id = 'session', title = 'Allow this session', subtitle = 'Same host and port until the agent exits' },
  { id = 'deny', title = 'Deny' },
  { id = 'deny_session', title = 'Deny this session', subtitle = 'Same host and port until the agent exits' },
}

-- The bridge names the answers a request may get: a credential route's own
-- endpoint approval offers only once and deny.
local function offered(ids)
  if not ids then
    return ITEMS
  end
  local wanted, items = {}, {}
  for _, id in ipairs(ids) do
    wanted[id] = true
  end
  for _, item in ipairs(ITEMS) do
    if wanted[item.id] then
      table.insert(items, item)
    end
  end
  return items
end

rex.action {
  name = 'nono_approval',
  title = 'nono: Ask About an Agent Request',
  args = { question = 'string', timeout = 'number', options = 'array?' },
  run = function(_, args)
    local answer, why = rex.ui.pick {
      title = args.question or 'An agent in nono asks for access',
      placeholder = 'Allow or deny',
      items = offered(args.options),
      timeout = args.timeout,
    }
    return { answer = answer, reason = why }
  end,
}
