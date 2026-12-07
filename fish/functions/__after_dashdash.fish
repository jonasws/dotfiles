function __after_dashdash \
    --description "True when the cursor is past a wrapper's `--` separator (fnox exec, aws-vault exec)"
    # Compared by token, so neither a quoted argument such as `'a -- b'` nor a
    # profile named `dev--admin` can pose as the separator: each is one token.
    # `-c` leaves out the token under the cursor, so a bare `--` still being
    # typed gets the wrapper's own flag completion: it could still become `--help`.
    contains -- -- (commandline -xpc)
end
