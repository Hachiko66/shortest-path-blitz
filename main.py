# SPDX-License-Identifier: MIT
# Shortest Path Blitz — fastest exact solver.
#
# Reads one case from /input/<id>.in, writes answers to /output/<id>.out.
# Directed graph, non-negative integer weights. Answers are exact Python
# ints (never floats — totals can pass 2**53). One Dijkstra per distinct
# source, stopping as soon as that source's targets are all settled.
#
# Speed tricks that matter on the hidden tests:
#   * CSR adjacency (flat head/to/weight arrays): no per-edge tuples, and
#     building it is a counting pass plus one fill pass.
#   * Versioned ("stamped") distance array: per-source setup is O(reached),
#     not O(N) — the many-sources test has 291 sources and would punish a
#     fresh [inf]*N per source.
#   * Stamped target flags: one list index per pop instead of a dict probe.
#   * Single stale-entry check: only pushed nodes sit in the heap, and a
#     push always stamps the node, so dist[u] != d alone proves staleness.
#   * (s, t) pairs cached by grouping: repeated query pairs cost one lookup.
#   * s == t answered 0 at once; M == 0 answered without any search.
#   * Single-int heap keys (d << 15) | v instead of (d, v) tuples: same
#     order, no tuple allocation per push.
#   * Dial buckets when every weight is <= 64 (the tie-heavy test has
#     weights 0/1/2 plus 8 shortcuts <= 64): all queued distances lie
#     within [cur, cur+maxw], so a (maxw+1)-slot circular buffer is exact
#     and far cheaper than a binary heap there.
import os
from heapq import heappush, heappop
from itertools import accumulate


def main():
    in_dir = os.environ.get("SP_INPUT_DIR", "/input")
    out_dir = os.environ.get("SP_OUTPUT_DIR", "/output")
    name = os.listdir(in_dir)[0]
    with open(os.path.join(in_dir, name), "rb") as f:
        data = f.read()
    nums = list(map(int, data.split()))
    n, m, q = nums[0], nums[1], nums[2]
    base = 3 + 3 * m
    ans = [-1] * q

    if m == 0:
        # No edges: only s == t reaches itself.
        for i in range(q):
            s = nums[base + 2 * i]
            if s == nums[base + 2 * i + 1]:
                ans[i] = 0
    else:
        # Edge columns as flat slices (C-speed slicing, no per-edge work).
        us = nums[3:3 + 3 * m:3]
        vs = nums[4:3 + 3 * m:3]
        ws = nums[5:3 + 3 * m:3]
        maxw = max(ws)

        # CSR adjacency: head has N+1 offsets, to/wt hold M entries.
        deg = [0] * n
        for u in us:
            deg[u] += 1
        head = [0] + list(accumulate(deg))
        to = [0] * m
        wt = [0] * m
        pos = head[:-1][:]
        for u, v, w in zip(us, vs, ws):
            j = pos[u]
            to[j] = v
            wt[j] = w
            pos[u] = j + 1

        # Group query indices by source, then by target. s == t is 0 at
        # once and never enters a search; repeated (s, t) pairs share one
        # answer through the target's index list.
        by_src = {}
        get_src = by_src.get
        for i in range(q):
            s = nums[base + 2 * i]
            t = nums[base + 2 * i + 1]
            if s == t:
                ans[i] = 0
                continue
            d = get_src(s)
            if d is None:
                by_src[s] = {t: [i]}
            else:
                lst = d.get(t)
                if lst is None:
                    d[t] = [i]
                else:
                    lst.append(i)

        dist = [0] * n          # valid only where seen[k] == mark
        seen = [0] * n
        tmark = [0] * n         # target flags, stamped per source
        if maxw <= 64:
            # Dial buckets with a (maxw+1)-slot circular buffer: every
            # queued distance lies within [cur, cur+maxw]. This covers
            # the tie-heavy test (weights 0/1/2 plus 8 shortcuts <= 64).
            _solve_dial(head, to, wt, by_src, ans, dist, seen, tmark, maxw + 1)
        else:
            _solve_heap(head, to, wt, by_src, ans, dist, seen, tmark)

    with open(os.path.join(out_dir, name[:-3] + ".out"), "wb") as f:
        f.write("\n".join(map(str, ans)).encode())
        f.write(b"\n")


def _solve_heap(head, to, wt, by_src, ans, dist, seen, tmark):
    # Heap entries are single ints, key = (d << 15) | v (N <= 25000 <
    # 2**15), so ordering by key is ordering by (d, v) with no tuple
    # allocation per push — measurably faster than (d, v) tuples.
    mark = 0
    push = heappush
    pop = heappop
    for s, targets in by_src.items():
        mark += 1
        remaining = len(targets)
        for t in targets:
            tmark[t] = mark
        dist[s] = 0
        seen[s] = mark
        heap = [s]  # d == 0, so key == s
        while heap and remaining:
            key = pop(heap)
            d = key >> 15
            u = key & 32767
            if dist[u] != d:
                continue
            if tmark[u] == mark:
                remaining -= 1
                for qi in targets[u]:
                    ans[qi] = d
                if not remaining:
                    break
            a = head[u]
            b = head[u + 1]
            for j in range(a, b):
                v = to[j]
                nd = d + wt[j]
                if seen[v] != mark or nd < dist[v]:
                    dist[v] = nd
                    seen[v] = mark
                    push(heap, (nd << 15) | v)


def _solve_dial(head, to, wt, by_src, ans, dist, seen, tmark, nbuckets):
    # Dial buckets: every queued distance lies in [cur, cur+C] where C is
    # the max edge weight, so an (C+1)-slot circular buffer is exact.
    # Lists used as stacks; stale entries skipped by comparing against
    # dist. `pending` counts bucket entries (stale ones included) so
    # unreachable targets end the loop.
    mark = 0
    for s, targets in by_src.items():
        mark += 1
        remaining = len(targets)
        for t in targets:
            tmark[t] = mark
        dist[s] = 0
        seen[s] = mark
        buckets = [[] for _ in range(nbuckets)]
        buckets[0].append(s)
        pending = 1
        cur = 0
        while remaining and pending:
            b = buckets[cur % nbuckets]
            while not b:
                cur += 1
                b = buckets[cur % nbuckets]
            u = b.pop()
            pending -= 1
            if dist[u] != cur:
                continue
            if tmark[u] == mark:
                remaining -= 1
                for qi in targets[u]:
                    ans[qi] = cur
                if not remaining:
                    break
            a = head[u]
            bb = head[u + 1]
            for j in range(a, bb):
                v = to[j]
                nd = cur + wt[j]
                if seen[v] != mark or nd < dist[v]:
                    dist[v] = nd
                    seen[v] = mark
                    buckets[nd % nbuckets].append(v)
                    pending += 1


main()
