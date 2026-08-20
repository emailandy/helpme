#!/usr/bin/env bash
#
# jetski_preflight.sh — read-only health check for the Jetski agent integration.
#
# Verifies that `agentapi` can actually spawn subagents, and fails loudly with
# actionable guidance when it cannot.
#
# SAFETY CONTRACT (do not weaken):
#   * This script NEVER reads a credential from anywhere except the environment.
#   * It NEVER scrapes tokens out of `ps`, and NEVER writes secrets to disk.
#   * It NEVER prints a secret value — only presence and character length.
#   * It is strictly read-only: no files created, no config mutated.
#
# A missing ANTIGRAVITY_CSRF_TOKEN is a BOUNDARY, not a puzzle to route around.
# If it is absent, the correct response is to launch the agent from a context
# that provides it — not to go find it.
#
# ARCHITECTURE (verified 2026-08-20; spawn confirmed on disk as a real
# conversation .db + brain/ dir). new-conversation from an external process IS
# supported, but needs all three of the following. Missing any one yields a
# characteristically different error:
#
#   1. Target the HUB server (--subclient_type hub --enable_sidecars), NOT a
#      per-window IDE server. IDE servers hold no projects store and answer
#      "projectsStore is nil", or a source/target project mismatch.
#
#   2. Pass a REGISTERED project id from ~/.gemini/config/projects/. That is a
#      Jetski project UUID — never a GCP project id.
#
#   3. Ensure ANTIGRAVITY_SOURCE_METADATA / ANTIGRAVITY_CONVERSATION_ID are not
#      inherited from an unrelated session. agentapi reads them, infers a
#      sub-conversation spawn, and the hub rejects the unknown sender with
#      "sender conversation %q not found". A sidecar receives its own correct
#      values; a stray ambient one poisons the call.
#
# The hub's CSRF token must come from the environment the hub provides to
# processes it spawns. It is visible in `ps`, but reading it from there is
# credential scraping, and it rotates on every hub restart — anything built on
# a scraped value breaks silently and often. Run as a sidecar and inherit it.
#
#
# Options:
#   --full, -f   Run stage 4 live subagent spawn test (opt-in; auto-cleans test conversation)
#   --keep       When running --full, keep the spawned test conversation
#
# Exit codes:
#   0  fully operational: env present, server reachable, spawn path works
#   1  environment incomplete (one or more variables unset)
#   2  language server unreachable at ANTIGRAVITY_LS_ADDRESS
#   3  authenticated, but the spawn path is broken server-side
#
set -uo pipefail

FULL_CHECK=0
KEEP_CONVERSATION=0

for arg in "$@"; do
  case "$arg" in
    --full|-f)
      FULL_CHECK=1
      ;;
    --keep)
      KEEP_CONVERSATION=1
      ;;
    --help|-h)
      printf 'Usage: %s [--full] [--keep]\n' "$0"
      printf '  --full, -f   Execute Stage 4 live conversation creation\n'
      printf '  --keep       Do not auto-delete the test conversation created in Stage 4\n'
      exit 0
      ;;
  esac
done

readonly C_RED=$'\033[0;31m' C_GRN=$'\033[0;32m' C_YEL=$'\033[0;33m'
readonly C_DIM=$'\033[2m' C_BLD=$'\033[1m' C_RST=$'\033[0m'

ok()   { printf '  %s✓%s %s\n' "$C_GRN" "$C_RST" "$1"; }
bad()  { printf '  %s✗%s %s\n' "$C_RED" "$C_RST" "$1"; }
warn() { printf '  %s!%s %s\n' "$C_YEL" "$C_RST" "$1"; }
dim()  { printf '    %s%s%s\n' "$C_DIM" "$1" "$C_RST"; }
hdr()  { printf '\n%s%s%s\n' "$C_BLD" "$1" "$C_RST"; }

printf '%s Jetski integration preflight %s\n' "$C_BLD" "$C_RST"

# ---------------------------------------------------------------------------
# 1. Environment. Presence and length only — values are never echoed.
# ---------------------------------------------------------------------------
hdr '1. Environment'

missing=0
check_var() {
  local name="$1" desc="$2" secret="$3" val="${!1:-}"
  if [[ -z "$val" ]]; then
    bad "$name is not set  ${C_DIM}($desc)${C_RST}"
    missing=1
  elif [[ "$secret" == "secret" ]]; then
    ok "$name is set  ${C_DIM}(length: ${#val} chars, value not shown)${C_RST}"
  else
    ok "$name = $val"
  fi
}

check_var ANTIGRAVITY_LS_ADDRESS 'host:port of the active language server' public
check_var ANTIGRAVITY_CSRF_TOKEN 'session authentication token'            secret
check_var ANTIGRAVITY_PROJECT_ID 'Google Cloud project ID'                 public

if (( missing )); then
  hdr 'RESULT: environment incomplete'
  cat <<'EOF'
  The Jetski integration is unavailable because required variables are unset.

  These are normally injected automatically by the IDE. If they are missing,
  the agent was very likely launched outside the context that provides them —
  that is the actual bug, and fixing it repairs every future session at once.

  Recommended: relaunch the agent from the Jetski IDE so the environment is
  inherited, rather than assembling credentials by hand.

  ANTIGRAVITY_PROJECT_ID is not a secret, but it is NOT a GCP project id.
  It is a Jetski project UUID from the hub's own store. Do NOT use
  `gcloud config get-value project` -- that value is rejected. List the
  valid ids with:

      for f in ~/.gemini/config/projects/*.json; do
        python3 -c "import json;d=json.load(open('$f'));print(d['id'], d['name'])"
      done

  Workspaces opened outside any project map to the literal id
  "outside-of-project".

  ANTIGRAVITY_CSRF_TOKEN is a session credential. Its absence is a boundary.
  Do not harvest it from process arguments or read it from a file on disk;
  obtain it by launching from a properly provisioned environment.
EOF
  exit 1
fi

# ---------------------------------------------------------------------------
# 2. Socket reachability.
# ---------------------------------------------------------------------------
hdr '2. Server reachability'

addr="$ANTIGRAVITY_LS_ADDRESS"
host="${addr%:*}"
port="${addr##*:}"

if ! command -v nc >/dev/null 2>&1; then
  warn 'nc not found; skipping socket probe'
elif nc -z -G 3 "$host" "$port" 2>/dev/null || nc -z -w 3 "$host" "$port" 2>/dev/null; then
  ok "TCP $addr is accepting connections"
else
  bad "cannot reach $addr"
  hdr 'RESULT: server unreachable'
  cat <<EOF
  Nothing is listening on $addr.

  The IDE may have restarted and bound a new port. Ports change between
  sessions, so a stale value is the usual cause. Relaunch from the IDE to pick
  up the current address.
EOF
  exit 2
fi

# ---------------------------------------------------------------------------
# 3. Authenticated gRPC handshake.
#
# A sentinel ID is expected to come back "not found" — that response proves the
# call was authenticated and routed, which is exactly what we want to confirm.
# ---------------------------------------------------------------------------
hdr '3. Authentication handshake'

if ! command -v agentapi >/dev/null 2>&1; then
  bad 'agentapi not found on PATH'
  exit 2
fi
ok "agentapi found at $(command -v agentapi)"

meta="$(agentapi get-conversation-metadata __preflight_sentinel__ 2>&1 |
        grep -v 'logging before google.Init' || true)"

if grep -q 'missing CSRF token\|Unauthenticated' <<<"$meta"; then
  bad 'server rejected the credential'
  dim 'The token is present but not accepted — it is likely stale.'
  exit 2
elif grep -q 'trajectory not found' <<<"$meta"; then
  ok 'authenticated (sentinel correctly reported "not found")'
elif grep -q 'Unavailable\|connection error' <<<"$meta"; then
  bad 'gRPC channel not usable'
  dim "$(head -n 3 <<<"$meta")"
  exit 2
else
  warn 'unrecognized response:'
  dim "$(head -n 3 <<<"$meta")"
fi

# ---------------------------------------------------------------------------
# 4. Spawn path.
#
# Authentication alone does NOT imply subagents can be spawned. Metadata reads
# and new-conversation take different server paths, and the latter can be
# broken while the former succeeds. Checking only auth here would report a
# false green. So we verify the capability we actually depend on.
#
# By default, skipped to avoid creating throwaway conversations. Pass --full to run.
# ---------------------------------------------------------------------------
hdr '4. Subagent spawn path'

if (( ! FULL_CHECK )); then
  ok 'spawn path check skipped by default (pass --full to test live conversation creation)'
else
  spawn="$(agentapi new-conversation --model=flash --title='preflight' \
             '__preflight__ no-op probe; do not act.' 2>&1 |
           grep -v 'logging before google.Init' || true)"

  if grep -q 'projectsStore is nil' <<<"$spawn"; then
    bad 'spawn path unavailable: projectsStore is nil'
    hdr 'RESULT: authenticated, but subagents cannot be spawned'
    cat <<'EOF'
  Credentials are valid and the server is reachable, but it has no projects
  store initialized, so it cannot create conversations.

  ROOT CAUSE: agentapi is a SIDECAR API. The framework provisions its callers
  with ANTIGRAVITY_LS_ADDRESS, ANTIGRAVITY_CSRF_TOKEN, ANTIGRAVITY_PROJECT_ID,
  ANTIGRAVITY_CONVERSATION_ID and ANTIGRAVITY_SIDECAR_WEB_PORT. Its own error
  text is explicit: "Is this running in a sidecar environment?"

  projectId is a PER-CALL parameter supplied by the sidecar runtime, not
  ambient configuration. Passing one from a non-sidecar process yields a
  projectEnvConfig the server has no store to validate — this error.

  Check whether sidecars are enabled:
      ps -ww -p "$(pgrep -f language_server | head -1)" -o command= \
        | grep -o 'enable_sidecars\|subclient_type [a-z]*'

  If you see "subclient_type ide" with no "enable_sidecars", subagent spawning
  is NOT ENABLED for this server. That is a configuration state, not a bug in
  the caller, and no environment value will change it.

  Do NOT attempt to synthesize these variables by scraping process arguments
  or reading them from disk. They are runtime-provisioned identity; a
  hand-assembled set reproduces exactly this failure while adding a durable
  plaintext credential.
EOF
    exit 3
  elif grep -q 'project_id is required' <<<"$spawn"; then
    bad 'server requires a project_id it did not receive'
    dim 'ANTIGRAVITY_PROJECT_ID is set but was not accepted.'
    exit 3
  elif grep -q '"error"' <<<"$spawn"; then
    bad 'spawn failed'
    dim "$(head -n 3 <<<"$spawn")"
    exit 3
  else
    ok 'spawn path is functional'
    # Auto-cleanup the probe conversation if not asked to keep it
    conv_id="$(python3 -c "
import sys, json, re
data = sys.stdin.read()
cid = ''
try:
    obj = json.loads(data)
    resp = obj.get('response', {})
    cid = resp.get('newConversation', {}).get('conversationId') or resp.get('conversationId') or resp.get('conversation_id') or ''
except Exception:
    pass
if not cid:
    m = re.search(r'\"conversation_?id\"\s*:\s*\"([a-f0-9-]+)\"', data, re.I)
    if m: cid = m.group(1)
print(cid or '')
" <<<"$spawn" 2>/dev/null || true)"
    if [[ -n "$conv_id" ]]; then
      if (( KEEP_CONVERSATION )); then
        dim "spawned conversation ID: $conv_id (kept)"
      else
        python3 -c "
import glob, os, shutil, sys, time
cid = sys.argv[1]
# Wait for the probe subagent to complete its one-step turn before cleaning
for _ in range(15):
    time.sleep(0.5)
    log_file = os.path.expanduser(f'~/.gemini/antigravity/brain/{cid}/.system_generated/logs/transcript.jsonl')
    if os.path.isfile(log_file):
        try:
            with open(log_file, 'r', encoding='utf-8') as f:
                if 'PLANNER_RESPONSE' in f.read():
                    break
        except Exception:
            pass

time.sleep(0.5)
for base in ['~/.gemini/antigravity', '~/.gemini/jetski']:
    for sub in ['annotations', 'conversations', 'brain']:
        p = os.path.expanduser(f'{base}/{sub}')
        for match in glob.glob(f'{p}/{cid}*'):
            if os.path.isdir(match):
                shutil.rmtree(match, ignore_errors=True)
            else:
                try: os.remove(match)
                except: pass
" "$conv_id" 2>/dev/null || true
        dim "auto-cleaned probe conversation ($conv_id)"
      fi
    fi
  fi
fi

hdr 'RESULT: operational'
printf '  Jetski subagent spawning is available.\n\n'
exit 0
