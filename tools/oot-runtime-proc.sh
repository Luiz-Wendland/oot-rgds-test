#!/bin/sh
# BananaOS/Linux: no Python, no privileges above those needed to read these PIDs.
set -eu
die() { echo "runtime proc: $*" >&2; exit 2; }
[ "$#" -ge 3 ] || die "usage: $0 SAMPLES INTERVAL_SECONDS ROLE:PID [ROLE:PID ...]"
count=$1 interval=$2
shift 2
case $count in ''|*[!0-9]*) die "invalid sample count";; esac
case $interval in ''|*[!0-9]*) die "invalid interval";; esac
[ "$count" -ge 2 ] && [ "$count" -le 600 ] || die "sample count must be 2-600"
[ "$interval" -ge 1 ] && [ "$interval" -le 60 ] || die "interval must be 1-60 seconds"
hz=$(getconf CLK_TCK) || die "cannot read kernel ticks per second"
pages=$(getconf PAGESIZE) || die "cannot read page size"
roles=' ' pids=' '
for arg do
    role=${arg%%:*}; pid=${arg#*:}
    case $role in ''|*[!a-zA-Z0-9_-]*) die "invalid role: $role";; esac
    case $pid in ''|0*|*[!0-9]*) die "invalid PID: $pid";; esac
    case $pids in *" $pid "*) die "duplicate PID: $pid";; esac
    case $roles in *" $role "*) die "duplicate role: $role";; esac
    roles="$roles$role "; pids="$pids$pid "
done
printf 'rgds-proc-v1 %s %s\n' "$hz" "$pages"
i=0
while [ "$i" -lt "$count" ]; do
    read -r uptime _ < /proc/uptime || die "cannot read uptime"
    for arg do
        role=${arg%%:*}; pid=${arg#*:}
        # comm can contain spaces and closing parentheses; remove through the last ') '.
        row=$(LC_ALL=C awk '
          { line = line (NR > 1 ? "\n" : "") $0 }
          END {
            if (!sub(/^[0-9]+ \(.*\) /, "", line)) exit 2
            n = split(line, f, " ")
            if (n < 22 || f[1] ~ /^[ZXx]$/ ||
                f[12] !~ /^[0-9]+$/ || f[13] !~ /^[0-9]+$/ ||
                f[20] !~ /^[0-9]+$/ || f[22] !~ /^[0-9]+$/) exit 2
            print f[20], f[12], f[13], f[22]
          }' "/proc/$pid/stat") || die "cannot sample $role ($pid)"
        printf '%d %s %s %s %s\n' "$i" "$uptime" "$role" "$pid" "$row"
    done
    i=$((i + 1))
    if [ "$i" -lt "$count" ]; then sleep "$interval"; fi
done
printf 'done %s\n' "$count"
