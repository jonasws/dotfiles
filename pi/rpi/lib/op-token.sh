# Sourced by anthropic-key, launch and verify. Puts mise's shims (fnox, op, ctx7)
# on PATH and exports the 1Password service account token as
# FNOX_OP_SERVICE_ACCOUNT_TOKEN, for fnox alone. The caller defines die().
#
# The token is a systemd credential bound to this host and user
# (systemd-creds --user); a plain 0400 token file is the fallback.

# pi runs commands with sh -c, which reads no rc file, so mise's activation
# may be missing.
PATH=${MISE_DATA_DIR:-$HOME/.local/share/mise}/shims:$HOME/.local/bin:$PATH
export PATH

# Inside pi, which launch starts behind fnox's proxy, these point at that
# proxy. A fnox daemon started from there would keep them, and lose its way to
# 1Password when that pi exits. fnox and op need no proxy.
unset HTTPS_PROXY HTTP_PROXY ALL_PROXY https_proxy http_proxy all_proxy \
  SSL_CERT_FILE NODE_EXTRA_CA_CERTS REQUESTS_CA_BUNDLE CURL_CA_BUNDLE DENO_CERT NODE_USE_ENV_PROXY

load_op_token() {
  _dir=${XDG_CONFIG_HOME:-$HOME/.config}/pi-anthropic
  command -v fnox >/dev/null || die "fnox not found (mise use -g fnox)"
  command -v op >/dev/null || die "op not found (mise use -g 1password)"
  _err=$(mktemp)
  if [ -r "$_dir/op-token.cred" ]; then
    command -v systemd-creds >/dev/null || { rm -f "$_err"; die "systemd-creds not found"; }
    _tok=$(systemd-creds decrypt --user --name=op-token "$_dir/op-token.cred" - 2>"$_err") \
      || { _m=$(cat "$_err"); rm -f "$_err"; die "systemd-creds decrypt failed: $_m"; }
  elif [ -r "$_dir/op-token" ]; then
    _tok=$(cat "$_dir/op-token")
  else
    rm -f "$_err"; die "no service account token in $_dir (see pi/rpi/README.md)"
  fi
  rm -f "$_err"
  case $_tok in
    ops_*) ;;
    *) die "the stored token does not start with ops_; store it again" ;;
  esac
  # fnox keys its daemon cache on this value: a new token starts empty.
  FNOX_OP_SERVICE_ACCOUNT_TOKEN=$_tok
  export FNOX_OP_SERVICE_ACCOUNT_TOKEN
  unset _tok _dir _err _m
}
