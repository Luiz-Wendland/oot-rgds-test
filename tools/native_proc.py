"""Read a complete capture from oot-runtime-proc.sh without counting shared RAM twice."""
from decimal import Decimal
from pathlib import Path
import re

HEADER = re.compile(r"rgds-proc-v1 ([1-9][0-9]*) ([1-9][0-9]*)")
ROW = re.compile(r"([0-9]+) ([0-9]+\.[0-9]+) ([a-zA-Z0-9_-]+) ([1-9][0-9]*) "
                 r"([0-9]+) ([0-9]+) ([0-9]+) ([0-9]+)")

def load(path: Path):
    with path.open() as f:
        header = HEADER.fullmatch(f.readline().strip())
        if not header:
            raise ValueError("invalid proc capture header")
        hz, page_bytes = map(int, header.groups())
        samples = []
        for line in f:
            line = line.strip()
            if line == f"done {len(samples)}":
                if f.read().strip():
                    raise ValueError("trailing data after proc capture")
                break
            m = ROW.fullmatch(line)
            if not m:
                raise ValueError("invalid proc capture row")
            index, stamp, role, pid, start, user, system, rss = m.groups()
            index, stamp = int(index), Decimal(stamp)
            identity = (pid, start)
            if index == len(samples) and index < 600:
                if samples and stamp <= samples[-1][0]:
                    raise ValueError("non-increasing proc timestamps")
                samples.append((stamp, {}))
            if not samples or index != len(samples) - 1:
                raise ValueError("noncontiguous proc rows")
            time, roles = samples[-1]
            if (stamp != time or role in roles or
                any(entry[0][0] == pid for entry in roles.values())):
                raise ValueError("duplicate role/PID or mismatched sample time")
            roles[role] = (identity, int(user), int(system), int(rss))
        else:
            raise ValueError("incomplete proc capture")
    if len(samples) < 2 or "game" not in samples[0][1]:
        raise ValueError("proc capture needs at least two samples and a game role")
    first, last = samples[0][1], samples[-1][1]
    elapsed = float(samples[-1][0] - samples[0][0])
    for prev, cur in zip(samples, samples[1:]):
        if first.keys() != cur[1].keys():
            raise ValueError("missing or extra proc roles")
        for role, (identity, user, system, _) in cur[1].items():
            old_id, old_user, old_system, _ = prev[1][role]
            if identity != old_id or user < old_user or system < old_system:
                raise ValueError(f"proc restart or counter regression: {role}")
    per_role = {}
    total_ticks = 0
    for role, (_, user0, sys0, _) in first.items():
        _, user1, sys1, _ = last[role]
        ticks = user1 - user0 + sys1 - sys0
        total_ticks += ticks
        per_role[role] = {
            "user_cpu_seconds": (user1 - user0) / hz,
            "system_cpu_seconds": (sys1 - sys0) / hz,
            "mean_cpu_cores": ticks / hz / elapsed,
            "peak_sampled_rss_bytes": page_bytes * max(s[1][role][3] for s in samples),
        }
    return {"samples": len(samples), "elapsed_seconds": elapsed,
            "mean_cpu_cores": total_ticks / hz / elapsed, "roles": per_role}
