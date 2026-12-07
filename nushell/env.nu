# env.nu
#
# Installed by:
# version = "0.101.0"
#
# Previously, environment variables were typically configured in `env.nu`.
# In general, most configuration can and should be performed in `config.nu`
# or one of the autoload directories.
#
# This file is generated for backwards compatibility for now.
# It is loaded before config.nu and login.nu
#
# See https://www.nushell.sh/book/configuration.html
#
# Also see `help config env` for more options.
#
# You can remove these comments if you want or leave
# them for future reference.
use std  "path add"
path add /opt/homebrew/bin
path add /run/current-system/sw/bin

mkdir ~/.cache/starship
starship init nu | save -f ~/.cache/starship/init.nu
zoxide init nushell | save -f ~/.zoxide.nu


# aws-vault keeps capra-auth's keys and sessions in 1Password (Employee vault).
# aws/config spells these out for credential_process; they are for running
# aws-vault yourself. fish exports the same values, but set them here too so
# nushell run as a non-fish-child still works.
$env.AWS_VAULT_BACKEND = 'op-desktop'
$env.AWS_VAULT_OP_DESKTOP_ACCOUNT_ID = 'RBL3T522ZJH47BTH74GEGJ6EHY'
$env.AWS_VAULT_OP_VAULT_ID = 'l5sgbtzajqpankpzkes6oybzeu'

# Opt out of CLI telemetry that honours the convention (twg posts to
# as.atlassian.com unless it is set).
$env.DO_NOT_TRACK = '1'
# The CDK CLI ignores DO_NOT_TRACK, and inside nono its telemetry call hangs on exit.
$env.CDK_DISABLE_CLI_TELEMETRY = 'true'
$env.AWS_VAULT_PARALLEL_SAFE = 'true'

$env.CARAPACE_BRIDGES = 'zsh,fish,bash,inshellisense' # optional
mkdir ~/.cache/carapace
carapace _carapace nushell | save --force ~/.cache/carapace/init.nu
#
# let mise_path = $nu.default-config-dir | path join mise.nu
# ^mise activate nu | save $mise_path --force
