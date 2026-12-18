#!/usr/bin/env -S nu -n --no-std-lib

# agent-sessions adapter for every harness atuin captures threads of: Claude
# Code, codex, opencode, pi and the rest (`atuin threads import --help` lists
# them). It is the only adapter. See ../README.md.
#
# Its records carry the thread's own harness id, not this file's stem, so keys
# still match tuios panes, and agent-sessions.nu sends it every key whose
# harness has no adapter file. A harness that gets an adapter file of its own
# again is left out here, so no session is listed twice.
#
# Only threads captured on this machine are listed, without subagents, which
# cannot be resumed. `atuin resume` starts a session: it knows each harness's
# command, writes a deleted transcript back out from atuin's copy, and runs the
# agent in the session's directory. It refuses when the transcript has moved
# past what atuin captured, and says why in the pane.

const HERE = path self .

def own-adapters []: nothing -> list<string> {
    ls $HERE | where type == file | get name
    | where {|p| not ($p | path basename | str starts-with ".") }
    | each {|p| $p | path parse | get stem }
    | where {|h| $h != "atuin" }
}

def ndjson []: string -> list<record> {
    lines | where {|l| $l starts-with "{" } | each {|l| try { $l | from json } catch { null } } | compact
}

def threads []: nothing -> list<record> {
    if (which atuin | is-empty) { return [] }
    let r = (do -i { ^atuin threads list --this-host --exclude-subagents --style ndjson } | complete)
    if $r.exit_code != 0 { return [] }
    let skip = (own-adapters)
    $r.stdout | ndjson | where {|t| $t.harness? != null and $t.harness not-in $skip }
}

def one-line []: any -> string { default "" | into string | str replace --all --regex '\s+' ' ' | str trim }

def ms [ts: any]: nothing -> any {
    if $ts == null { null } else { $ts | into datetime | into int | $in // 1_000_000 }
}

# atuin keeps the directory a thread was last in, which wanders into
# subdirectories when the agent cds. The checkout (or worktree) it holds names
# the repository and is where a resume starts, so map each directory to its git
# top level, one git call per distinct directory. A directory that is gone or
# outside git stays as it is.
def roots [cwds: list<string>]: nothing -> list<record> {
    $cwds | uniq | where {|c| $c != "" } | each {|c|
        let r = (do -i { ^git -C $c rev-parse --show-toplevel } | complete)
        {cwd: $c, root: (if $r.exit_code == 0 { $r.stdout | str trim } else { $c })}
    }
}

def with-root [roots: list<record>]: record -> record {
    let t = $in
    let cwd = ($t.cwd? | default "")
    let hit = ($roots | where cwd == $cwd)
    $t | upsert cwd (if ($hit | is-empty) { $cwd } else { $hit.0.root })
}

def record-of [t: record]: nothing -> record {
    let prompt = ($t.preview? | one-line)
    let title = ($t.title? | one-line)
    let created = (ms ($t.started_at? | default null))
    {
        harness: $t.harness
        id: $t.session_id
        title: (if $title != "" { $title } else { $prompt | str substring 0..<80 })
        first_prompt: $prompt
        cwd: ($t.cwd? | default "")
        branch: ($t.git_branch? | default "")
        created: $created
        updated: (ms ($t.updated_at? | default null) | default $created)
        size: null
        transcript: ""
        # By atuin id: unique across harnesses, where an agent's own id is a
        # prefix atuin could match in another harness.
        resume: [atuin resume $t.atuin_id]
        fork: [atuin resume $t.atuin_id --fork]
    }
}

def find-thread [id: string]: nothing -> record {
    let hit = (threads | where {|t| $t.session_id == $id or $t.atuin_id == $id })
    if ($hit | is-empty) {
        print --stderr $"atuin: no thread ($id)"
        exit 1
    }
    $hit.0
}

# Text a harness injects into a user turn, rather than what the person typed.
def noise [text: string]: nothing -> bool {
    $text =~ '^\s*<(system-reminder|local-command|command-|task-notification|agent-message)'
}

def tool-of [b: record]: nothing -> record {
    let raw = ($b.input? | default {})
    let input = if ($raw | describe) == "string" { try { $raw | from json } catch { {} } } else { $raw }
    let input = if ($input | describe) =~ '^record' { $input } else { {} }
    let file = ([$input.file_path? $input.path?] | where {|f| ($f | describe) == "string" } | get -o 0)
    let hint = ([description file_path path command pattern query url prompt]
        | each {|k| $input | get -o $k } | where {|v| $v != null } | get -o 0 | default "" | one-line)
    {name: ($b.name? | default "?"), hint: ($hint | str substring 0..<120)}
    | if $file == null { $in } else { $in | insert file $file }
}

def turn [m: record]: nothing -> any {
    let content = ($m.content? | default [])
    let blocks = if ($content | describe) == "string" { [{type: text, text: $content}] } else { $content }
    let text = ($blocks | where {|b| $b.type? == "text" } | each {|b| $b.text? | default "" }
        | where {|t| ($t | str trim) != "" and not (noise $t) } | str join "\n")
    let tools = ($blocks | where {|b| $b.type? in [tool_call tool_use] } | each {|b| tool-of $b })
    if $text == "" and ($tools | is-empty) { return null }
    {role: $m.role, text: $text, tools: $tools}
    | if ($m.timestamp? | default null) == null { $in } else { $in | insert at $m.timestamp }
}

def main [] { print "usage: atuin.nu list | info <id> | messages <id>" }

def "main list" [] {
    let ts = (threads)
    let rs = (roots ($ts | each {|t| $t.cwd? | default "" }))
    $ts | each {|t| record-of ($t | with-root $rs) | to json --raw } | to text
}

def "main info" [id: string] {
    let t = (find-thread $id)
    record-of ($t | with-root (roots [($t.cwd? | default "")])) | to json --raw
}

def "main messages" [id: string] {
    let t = (find-thread $id)
    let r = (do -i { ^atuin threads show $t.atuin_id --style ndjson } | complete)
    if $r.exit_code != 0 {
        print --stderr $"atuin: cannot read thread ($id): ($r.stderr | str trim)"
        exit 1
    }
    $r.stdout | ndjson
    | where {|m| $m.kind? == "message" and $m.role? in [user assistant] }
    | each {|m| turn $m } | compact
    | each {|m| $m | to json --raw } | to text
}
