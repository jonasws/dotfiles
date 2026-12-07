# Ctrl+hjkl in a Herdr app terminal moves to the pane beside it, as
# herdr-splits does in tuios. Neovim takes the same keys for its own windows
# (lazyvim util/herdr-app-splits.lua). herdr-core terminals set HC_TERMINAL_ID.
if status is-interactive; and set -q HC_TERMINAL_ID; and not set -q TUIOS_ENV; and not set -q REX_SESSION
    bind ctrl-h 'herdr-app do pane.go:left >/dev/null'
    bind ctrl-j 'herdr-app do pane.go:down >/dev/null'
    bind ctrl-k 'herdr-app do pane.go:up >/dev/null'
    bind ctrl-l 'herdr-app do pane.go:right >/dev/null'
end
