#!/usr/bin/env bash
# Exercise the real release dispatch with isolated receipts and no network/deployment.
set -euo pipefail
cd "$(dirname "$0")/../.."
PROJECT_ROOT=$PWD
HEAD_SHA=$(git rev-parse HEAD)
tree=$(git rev-parse HEAD:web-admin)
mkdir -p tmp
RUN_LOG_DIR=$(mktemp -d "$PWD/tmp/click-release.XXXXXX")
REPORT_ROOT=$RUN_LOG_DIR
export HOME=$RUN_LOG_DIR USERPROFILE=$RUN_LOG_DIR
if command -v cygpath >/dev/null; then export USERPROFILE=$(cygpath -w "$RUN_LOG_DIR"); fi
FRONTLINE_LEDGER=$RUN_LOG_DIR/release-requests.md
EMERGENCY_SKIP_FRONTLINE_CLICK=false
source <(sed -n '/^record_manual_web_acceptance() {/,/^}/p; /^run_deploy_phase() {/,/^}/p' scripts/deploy/release-cretas.sh)
validate_or_build_java_once(){ :; }
validate_or_build_web_once(){ :; }
validate_or_build_both(){ :; }
ensure_exact_main_after_artifacts(){ guarded=yes; }
deploy_java(){ hit=java; }
deploy_web(){ hit=web; }
detect_parallel_risk(){ :; }
run_parallel_deploy(){ hit=parallel; }
run_sequential_deploy(){ hit=sequential; }
capture_verification(){ verified=$1; }
BUILD_MODE=test
PARALLEL_REJECTION=
PARALLEL_CONFIRM=
blocked(){
    hit=none
    if run_deploy_phase; then exit 1; fi
    [[ $hit = none ]]
}
# No browser launch or receipt verification is permitted during a release.
bash(){ touch "$RUN_LOG_DIR/unexpected-call"; return 1; }
for COMPONENTS in java web both none; do
    guarded=no verified=no hit=none WEB_ACCEPTANCE=not-requested
    run_deploy_phase
    [[ $guarded = yes && ! -e "$RUN_LOG_DIR/unexpected-call" ]]
    case $COMPONENTS in
        java) [[ $hit = java && $verified = backend && $WEB_ACCEPTANCE = not-requested ]] ;;
        web) [[ $hit = web && $verified = web-admin && $WEB_ACCEPTANCE = manual-pending ]] ;;
        *) [[ $hit = sequential && $verified = all && $WEB_ACCEPTANCE = manual-pending ]] ;;
    esac
done
grep -F "WEB_ACCEPTANCE=manual-pending HEAD=$HEAD_SHA web_tree=$tree" "$RUN_LOG_DIR/frontline-click.log"
COMPONENTS=both
PARALLEL_CONFIRM=YES-INDEPENDENT-SERVICES
run_deploy_phase
[[ $hit = parallel && $verified = all && $WEB_ACCEPTANCE = manual-pending ]]
saved=$HEAD_SHA
HEAD_SHA=invalid-revision
blocked
HEAD_SHA=$saved
EMERGENCY_SKIP_FRONTLINE_CLICK=true
FRONTLINE_REASON='offline audit check'
touch "$FRONTLINE_LEDGER"
run_deploy_phase
[[ $hit = parallel && $(wc -l <"$FRONTLINE_LEDGER") = 1 ]]
grep -F -- "--emergency-skip-frontline-click who=$(whoami) HEAD=$HEAD_SHA web_tree=$tree reason=$FRONTLINE_REASON" "$FRONTLINE_LEDGER"
FRONTLINE_LEDGER=$RUN_LOG_DIR
blocked
FRONTLINE_LEDGER=$RUN_LOG_DIR/release-requests.md
# Fail the actual append on an existing file (e.g. disk full).
printf(){
    if [[ ${2:-} == *--emergency-skip-frontline-click* ]]; then return 1; fi
    builtin printf "$@"
}
blocked
unset -f printf
[[ $(wc -l <"$FRONTLINE_LEDGER") = 1 ]]
echo 'PASS release dispatch, manual acceptance, audit and failed append'
