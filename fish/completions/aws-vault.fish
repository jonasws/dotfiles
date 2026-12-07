# aws-vault's own arguments come from its hidden kingpin completion; after the
# `--` of `aws-vault exec <profile> --`, the wrapped command completes as itself.
# `command` skips the aws-vault wrapper function.

function __aws_vault_complete
    set -l args (commandline -xpc)[2..]
    # kingpin filters by the partial word itself, so pass it on when there is one.
    set -l current (commandline -ct)
    test -n "$current"; and set -a args $current
    command aws-vault --completion-bash $args
end

complete -c aws-vault -e
complete -c aws-vault -f -n 'not __after_dashdash' -a '(__aws_vault_complete)'
complete -c aws-vault -f -n __after_dashdash -a '(__complete_after_dashdash)'
