function __fish_title_mise --argument-names cmdline \
    --description 'mise and the task a mise command line runs, else its subcommand'
    # `mise run build`, `mise r build` and the shorthand `mise build` all name
    # the task build; `mise run a ::: b` runs a and b. Words after the task are
    # its arguments, up to the next :::. Other subcommands show as themselves.
    set -l global -C --cd -E --env -j --jobs
    set -l run -o --output -s --shell --affected-base --affected-head --at \
        --at-setup --report-file --secrets --allow-env --allow-net --allow-read \
        --allow-write --allow-unix --task-cache --tag --timeout --lock-timeout
    set -l watch -g --glob -o --on-busy-update -s --signal --stop-signal \
        --stop-timeout -d --debounce --delay-run --project-origin -w --watch \
        -W --watch-non-recursive -F --watch-file -e --exts -f --filter \
        --filter-file -J --filter-prog -i --ignore --ignore-file --fs-events \
        --color --shell --emit-events-to --wrap-process

    set -l words (string split -n ' ' -- $cmdline)[2..]
    set -l verb
    set -l tasks
    set -l want_task 1
    set -l skip 0
    for word in $words
        if test $skip = 1
            set skip 0
            continue
        end
        test "$word" = --; and break
        if test "$word" = :::
            set want_task 1
            continue
        end
        if string match -q -- '-*' $word
            set -l takes $global
            test "$verb" = watch; and set -a takes $watch; or set -a takes $run
            contains -- $word $takes; and set skip 1
            continue
        end
        if test -z "$verb"; and test (count $tasks) = 0
            switch $word
                case run r
                    set verb run
                    continue
                case watch w
                    set verb watch
                    continue
                case tasks t
                    # `mise tasks run x`; any other `mise tasks ...` is not a run.
                    set verb tasks
                    continue
            end
        else if test "$verb" = tasks
            if contains -- $word run r
                set verb run
                continue
            end
            break
        end
        if test $want_task = 1
            set -a tasks $word
            set want_task 0
        end
    end

    if test "$verb" = tasks
        echo 'mise tasks'
    else if test "$verb" = watch
        string join ' ' -- mise watch (string join + -- $tasks)
    else
        string join ' ' -- mise (string join + -- $tasks)
    end
end
