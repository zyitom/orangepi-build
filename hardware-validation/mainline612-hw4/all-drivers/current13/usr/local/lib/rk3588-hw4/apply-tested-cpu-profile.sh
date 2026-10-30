#!/bin/bash
# Restore the tested maximum frequencies after the distribution CPU setup.
# Keep governors, minimum frequencies, thermal controls and voltage unchanged.
set -euo pipefail
/usr/local/lib/rk3588-hw4/matches-tested-cpu-profile.sh
for item in 0:1800000 4:1200000 6:1200000; do
 policy=${item%:*}
 cap=${item#*:}
 dir=/sys/devices/system/cpu/cpufreq/policy$policy
 [ "$(cat "$dir/scaling_min_freq")" -le "$cap" ]
done
for item in 0:1800000 4:1200000 6:1200000; do
 policy=${item%:*}
 cap=${item#*:}
 dir=/sys/devices/system/cpu/cpufreq/policy$policy
 printf '%s\n' "$cap" > "$dir/scaling_max_freq"
 # Thermal cooling can impose a lower effective maximum; never undo it.
 [ "$(cat "$dir/scaling_max_freq")" -le "$cap" ]
 printf 'policy%s tested cap=%s effective_max=%s governor=%s\n' "$policy" "$cap" "$(cat "$dir/scaling_max_freq")" "$(cat "$dir/scaling_governor")"
done
