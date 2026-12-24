#!/usr/bin/env bash
# SPDX-License-Identifier: BSD-2-Clause-Patent
# Candidate, v0.15.0 reference display and board host tests only.
set -euo pipefail
ulimit -c 0
cd "$(dirname "$0")"
repo="$(cd .. && pwd)"
export PYTHONDONTWRITEBYTECODE=1 Y700_UPSTREAM="${Y700_UPSTREAM:-$repo/inputs/upstream-v015}"
temp="$(mktemp -d)"
trap 'rm -rf -- "$temp"' EXIT
python3 -Bu verify.py
c++ -std=c++20 -Wall -Wextra -Werror -O2 ../y700_refresh/test_refresh.cpp -o "$temp/regs"
"$temp/regs"
c++ -std=c++20 -Wall -Wextra -Werror -I../y700_refresh -O1 -fsanitize=address,undefined -fno-sanitize-recover=all -no-pie test_modes.cpp -o "$temp/modes"
"$temp/modes"
bash ../analysis_y700/turnipmetal-v015/verify.sh
python3 -Bu test_upstream.py
(cd candidate && sha256sum --check BOOT.BIN.sha256)
echo 'PASS all offline Y700 TurnipMetal checks'
