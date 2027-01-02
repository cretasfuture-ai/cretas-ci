#!/usr/bin/env bash
# Run from the Maven module. Both Java Gate and the independent JPA job
# compile all main and test sources with the same annotation-processor checks.
set -euo pipefail
MVN=$(bash "$GITHUB_WORKSPACE/scripts/ci/resolve-maven.sh")
bundle="$GITHUB_WORKSPACE/scripts/ci/java-class-bundle.py"
profile=()
if python3 "$bundle" split-test-compile; then
  profile=(-Pci-test-processors)
fi
"$MVN" -B test-compile -Dspring.profiles.active=test "${profile[@]}"
if (( ${#profile[@]} )); then
  python3 "$bundle" verify-test-inputs
fi
