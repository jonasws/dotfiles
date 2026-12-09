# Interactive-only configurations
if status is-interactive
    if command -q mise
        mise activate fish | source
    end

    # Ctrl-O: open the command line in nvim-lite, the sandboxed editor that
    # Claude Code and tuios use too. EDITOR stays the full Neovim.
    for mode in default insert
        bind --mode $mode ctrl-o 'VISUAL=$HOME/dotfiles/nvim-lite/nvim-lite edit_command_buffer'
    end

    # AWS completions
    complete --command aws --no-files --arguments '(begin; set --local --export COMP_SHELL fish; set --local --export COMP_LINE (commandline); aws_completer | sed \'s/ $//\'; end)'

    set -x OP_ACCOUNT capragroup.1password.eu

    # Initialize external tools
    if command -q starship
        # starship bakes the absolute path of the binary that ran init into the
        # prompt functions, and mise installs each version in its own directory,
        # so a shell opened before an upgrade kept calling a removed path. Call
        # it by name instead, so the prompt follows whatever PATH resolves.
        starship init fish --print-full-init | string replace --regex --all '^(\s*)\S+/starship prompt' '$1starship prompt' | source

        # Collapse each finished prompt to just the character in scrollback.
        function starship_transient_prompt_func
            starship module character $argv
        end
        enable_transience
        # The terminal title (the tuios pane name) is functions/fish_title.fish,
        # not starship: it runs on every prompt draw, and a starship call costs
        # 5-14 ms where builtins cost 0.3 ms.
    end

    if command -q zoxide
        zoxide init fish | source
    end

    # fnox: auto-load secrets as env vars per directory (prompt + cwd hooks).
    # Activate the global install, not whatever fnox is on PATH: mise activate
    # has already added the start folder's tools, and the hook keeps the path
    # of the binary that activated it, so a shell opened in a repo pinning an
    # old fnox would run that version for its whole life. The `latest` symlink
    # follows upgrades.
    set -l fnox_bin ~/.local/share/mise/installs/fnox/latest/fnox
    if test -x $fnox_bin
        $fnox_bin activate fish | source
    else if command -q fnox
        fnox activate fish | source
    end

    if command -q tv
        tv init fish | source

        # All AWS profiles whose name starts with `cn`, matching the
        # aws-profiles television cable channel. Used to validate a --profile
        # token parsed off the command line before querying AWS with it.
        function __aws_cn_profiles
            awk -F'[][]' '/^\[profile cn/ {sub(/^profile /, "", $2); print $2}' \
                (test -n "$AWS_CONFIG_FILE"; and echo $AWS_CONFIG_FILE; or echo ~/.aws/config) 2>/dev/null
        end

        function tv_autocomplete_with_aws_profiles
            set -l current_prompt (commandline --current-process)

            # awslogs: if a valid --profile value is already on the line,
            # complete against that profile's log groups; otherwise fall
            # through to the profile picker below.
            if string match -qr '(^|\s)awslogs\s' -- $current_prompt
                set -l profile (string replace -rf '.*--profile[=\s]+(\S+).*' '$1' -- $current_prompt)
                if test -n "$profile"; and not string match -qr -- '[-]-profile\s*$' $current_prompt; and contains -- $profile (__aws_cn_profiles)
                    printf "\n"
                    # Current token is the partial log-group name being typed
                    # (empty after a trailing space). Prefill the picker with
                    # it for fuzzy filtering; fetch all groups so mid-string
                    # fragments still match (server-side -p is prefix-anchored).
                    set -l prefix (commandline -t)
                    set -l result (awslogs groups --profile $profile 2>/dev/null \
                        | tv --inline --no-status-bar -i "$prefix" \
                            --preview-command "$HOME/dotfiles/utils/aws-log-group-preview.sh $profile {}" \
                            --preview-header "last activity ($profile)")
                    if test -n "$result"
                        commandline -t -- $result' '
                    else
                        commandline -t -- ''
                    end
                    printf "\033[A"
                    commandline -f repaint
                    return
                end
            end

            if string match -qr '(^|\s)(aws|awslogs)\s.*--profile\s*$' -- $current_prompt; or string match -qr '(^|\s)console\s*$' -- $current_prompt
                printf "\n"
                set -l result (tv aws-profiles --inline --no-status-bar)
                if test -n "$result"
                    commandline -t -- $result' '
                else
                    commandline -t -- ''
                end
                printf "\033[A"
                commandline -f repaint
            else
                tv_smart_autocomplete
            end
        end

        for mode in default insert
            bind --mode $mode ctrl-t tv_autocomplete_with_aws_profiles
        end
    end

    # atuin binds nothing itself: up, ctrl-p and k stay fish's own
    # up-or-search. ctrl-r is bound here, after `tv init`, which also claims it.
    if command -q atuin
        set -gx ATUIN_NOBIND true
        atuin init fish --disable-ai | source
        for mode in default insert
            bind --mode $mode ctrl-r _atuin_search
        end
    end

    # 1Password plugins
    if test -f ~/.config/op/plugins.sh
        source ~/.config/op/plugins.sh
    end

    # Fish completion for taws

    # Disable file completion by default
    complete -c taws -f

    # Dynamic profile completion
    complete -c taws -n "__fish_seen_subcommand_from -p --profile" -xa "(taws list-profiles 2>/dev/null)"
    complete -c taws -s p -l profile -d 'AWS profile to use' -xa "(taws list-profiles 2>/dev/null)"

    # Dynamic region completion  
    complete -c taws -n "__fish_seen_subcommand_from -r --region" -xa "(taws list-regions 2>/dev/null)"
    complete -c taws -s r -l region -d 'AWS region to use' -xa "(taws list-regions 2>/dev/null)"

    # Log level completion
    complete -c taws -l log-level -d 'Log level for debugging' -xa "off error warn info debug trace"

    # Other options
    complete -c taws -l readonly -d 'Run in read-only mode'
    complete -c taws -l endpoint-url -d 'Custom AWS endpoint URL'
    complete -c taws -s h -l help -d 'Print help'
    complete -c taws -s V -l version -d 'Print version'

    # Subcommands
    complete -c taws -n __fish_use_subcommand -a completion -d 'Generate shell completion scripts'
    complete -c taws -n __fish_use_subcommand -a help -d 'Print help for subcommand(s)'

    # Completion subcommand
    complete -c taws -n "__fish_seen_subcommand_from completion" -xa "bash zsh fish powershell elvish"

    herdr completion fish | source
end
