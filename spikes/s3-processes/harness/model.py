"""The made-up program and the made-up analysis, written a second time.

This is the oracle: it shares no code with the Blood program it judges. The rules
are the ones described in README.md.
"""
import collections
import random
import struct

F_EXITS, F_LEAF, F_POISON = 1, 2, 4
ALL = 0x0FFFFFFF
UNKNOWN = 255
CONFLICT = 254
NR_UNKNOWN, NR_YES, NR_NO = 0, 1, 2
S_LIMIT, S_QUAR = 256, 512
C_SET_SEED, C_ADD_CALL, C_DEL_CALL, C_SET_FLAGS, C_RENAME, C_TOUCH_ALL = 1, 2, 3, 4, 5, 6
MAX_CALLS = 64
INDEX_MAGIC = 0x58493353
LOG_MAGIC = 0x4C335953
M32 = 0xFFFFFFFF


# ---- the program -----------------------------------------------------------

def generate(n=35000, circle=5000, seed=1, gateways=0.01, poison=0, back=0.2, chords=0.02, poison_ring=0):
    """Records are [seed, flags | own_args << 8, own_clobber, ncalls, callee, info, ...].

    A circle of `circle` functions call each other: a ring in an order unrelated
    to their numbers, some calls back the other way, and a few shortcuts. Only a
    share `gateways` of them call anything outside the circle, so facts have to
    travel a long way round. Everything else is acyclic apart from a few hundred
    small circles.
    """
    rng = random.Random(seed)
    ids = list(range(n))
    rng.shuffle(ids)
    ring = ids[:circle]
    rest = ids[circle:]
    low = rest[: int(len(rest) * 0.7)]     # may be called by the circle
    high = rest[len(low):]                 # may call the circle
    recs = [None] * n

    def info():
        mask = ALL if rng.random() < 0.9 else (rng.getrandbits(28) | rng.getrandbits(28))
        return rng.randrange(7) | (mask << 4)

    def record(calls, leaf_share=0.1, exit_share=0.005):
        flags = 0
        if rng.random() < exit_share:
            flags |= F_EXITS
        if not calls or rng.random() < leaf_share * 0.3:
            flags |= F_LEAF if rng.random() < 0.5 else 0
        own = rng.choice((0, 0, 0, 0, 1, 2, 3, 4, 6))
        clob = 0
        if rng.random() < 0.15:
            clob = 1 << rng.randrange(28)
        r = [rng.getrandbits(32), flags | (own << 8), clob, len(calls)]
        for c in calls:
            r += [c, info()]
        return r

    # acyclic low layer: call only earlier ones in the list
    for i, f in enumerate(low):
        k = rng.choice((0, 0, 1, 2, 3, 4, 5)) if i > 20 else 0
        recs[f] = record([low[rng.randrange(i)] for _ in range(k)])
    # the circle
    for i, f in enumerate(ring):
        calls = [ring[(i + 1) % circle]] if circle > 1 else [f]
        if rng.random() < back and circle > 1:
            calls.append(ring[(i - 1) % circle])
        if rng.random() < chords:
            calls.append(ring[rng.randrange(circle)])
        if low and rng.random() < gateways:
            calls += [low[rng.randrange(len(low))] for _ in range(rng.randrange(1, 3))]
        rng.shuffle(calls)
        recs[f] = record(calls, leaf_share=0.0, exit_share=0.001)
    # high layer: earlier high ones, the low layer and the circle
    for i, f in enumerate(high):
        calls = []
        for _ in range(rng.choice((0, 1, 2, 3, 4, 5, 6))):
            roll = rng.random()
            if roll < 0.45 and i:
                calls.append(high[rng.randrange(i)])
            elif roll < 0.9 and low:
                calls.append(low[rng.randrange(len(low))])
            elif ring:
                calls.append(ring[rng.randrange(circle)])
        recs[f] = record(calls)
    # small circles and self recursion in the high layer. The edges stay inside a
    # window of neighbours that nothing below calls, so no other circle forms.
    i = 0
    while i + 8 < len(high):
        if rng.random() < 0.05:
            size = rng.choice((1, 2, 2, 3, 5, 8))
            win = high[i:i + size]
            for j, f in enumerate(win):
                nxt = win[(j + 1) % size]
                r = recs[f]
                if r[3] < MAX_CALLS:
                    r[3] += 1
                    r += [nxt, info()]
            i += size
        i += 1
    # functions that always crash whoever analyses them
    for f in low[len(low) // 2:][:poison]:
        recs[f][1] |= F_POISON
    for k in range(poison_ring):
        recs[ring[(k + 1) * circle // (poison_ring + 2)]][1] |= F_POISON
    return recs, ring


def against_the_order(n=5000):
    """The worst circle for rounds in a fixed order: each function calls the one
    before and then the one after, and there is a single fact, at the far end."""
    ring = list(range(n))
    recs = []
    for i in ring:
        calls = [(i - 1) % n, (i + 1) % n]
        if i == n - 1:
            calls.append(n)                 # the only function outside the circle
        r = [i + 1, 0, 0, len(calls)]
        for c in calls:
            r += [c, ALL << 4]
        recs.append(r)
    recs.append([7, F_LEAF, 5, 0])
    return recs, ring


def write_index(path, recs):
    out = [struct.pack("<II", INDEX_MAGIC, len(recs))]
    for r in recs:
        out.append(struct.pack("<%dI" % (len(r) + 1), len(r), *r))
    with open(path, "wb") as f:
        f.write(b"".join(out))


# ---- commands and the log --------------------------------------------------

def fnv(words):
    h = 2166136261
    for w in words:
        h = ((h ^ w) * 16777619) & M32
    return h


def apply(recs, kind, func, a1, a2):
    if kind in (C_TOUCH_ALL, C_RENAME) or func >= len(recs):
        return
    r = recs[func]
    if kind == C_SET_SEED:
        r[0] = a1
    elif kind == C_SET_FLAGS:
        r[1] = a1 & 0x00000F07
    elif kind == C_ADD_CALL:
        if a1 < len(recs) and r[3] < MAX_CALLS:
            r[3] += 1
            r += [a1, a2]
    elif kind == C_DEL_CALL:
        if r[3] > 0:
            k = a1 % r[3]
            del r[4 + 2 * k: 6 + 2 * k]
            r[3] -= 1


def read_log(path):
    """Every complete record, in order, and the length of the good part."""
    with open(path, "rb") as f:
        data = f.read()
    out, at = [], 0
    while at + 32 <= len(data):
        w = struct.unpack_from("<8I", data, at)
        if w[0] != LOG_MAGIC or w[7] != fnv(w[:7]):
            break
        out.append({"client": w[1], "seq": w[2], "kind": w[3], "func": w[4], "a1": w[5], "a2": w[6]})
        at += 32
    return out, at


def replay(recs, log):
    recs = [list(r) for r in recs]
    for c in log:
        apply(recs, c["kind"], c["func"], c["a1"], c["a2"])
    return recs


# ---- the analysis ----------------------------------------------------------

def mix(a, b):
    x = ((a ^ 0x9E3779B9) * 2654435761) & M32
    y = ((x ^ b) * 2246822519) & M32
    return y ^ (y >> 15)


def components(recs):
    """Groups that call each other, each one after every group it calls."""
    n = len(recs)
    index = [-1] * n
    low = [0] * n
    on = [False] * n
    stack, out = [], []
    count = 0
    for root in range(n):
        if index[root] != -1:
            continue
        work = [(root, 0)]
        index[root] = low[root] = count
        count += 1
        stack.append(root)
        on[root] = True
        while work:
            v, e = work[-1]
            r = recs[v]
            if e < r[3]:
                work[-1] = (v, e + 1)
                w = r[4 + 2 * e]
                if index[w] == -1:
                    index[w] = low[w] = count
                    count += 1
                    stack.append(w)
                    on[w] = True
                    work.append((w, 0))
                elif on[w]:
                    low[v] = min(low[v], index[w])
                continue
            work.pop()
            if work:
                u = work[-1][0]
                low[u] = min(low[u], low[v])
            if low[v] == index[v]:
                members = []
                while True:
                    w = stack.pop()
                    on[w] = False
                    members.append(w)
                    if w == v:
                        break
                members.sort()
                out.append(members)
    return out


def post_order(recs, members):
    inside = set(members)
    seen, order = set(), []
    for root in members:
        if root in seen:
            continue
        seen.add(root)
        work = [(root, 0)]
        while work:
            v, e = work[-1]
            r = recs[v]
            if e < r[3]:
                work[-1] = (v, e + 1)
                w = r[4 + 2 * e]
                if w in inside and w not in seen:
                    seen.add(w)
                    work.append((w, 0))
                continue
            work.pop()
            order.append(v)
    return order


# Every answer only moves up: unknown, then a value, then conflict. Each new one
# is the join of the old one and what the callees say now, so there is one least
# solution whatever the order.

def is_conflict(ty):
    return ty & 3 == 2


def conflict_ty(own):
    return (mix(own, 3) & 0xFFFFFFFC) | 2


def join_args(a, b):
    if a == UNKNOWN:
        return b
    if b == UNKNOWN or a == b:
        return a
    return CONFLICT


def flow(rec, old, sums, first_wins=False):
    """old and every answer is a tuple (clobbered, args, type, noreturn)."""
    packed, own_clob, ncalls = rec[1], rec[2], rec[3]
    flags, own = packed & 255, (packed >> 8) & 15
    calls = [(sums[rec[4 + 2 * i]], rec[5 + 2 * i]) for i in range(ncalls)]
    clob, nargs, ty, nr = old
    clob |= own_clob
    for s, info in calls:
        clob |= s[0] & (info >> 4)
    if not calls:
        nargs = min(own, 8)
    elif not (first_wins and nargs != UNKNOWN):
        for s, info in calls:
            if s[1] == UNKNOWN:
                continue
            derived = CONFLICT if s[1] == CONFLICT else min(max(own, max(s[1] - (info & 15), 0)), 8)
            nargs = join_args(nargs, derived)
            if first_wins:
                break
    if nr == NR_UNKNOWN:
        if flags & F_EXITS:
            nr = NR_YES
        elif not calls:
            nr = NR_NO
        else:
            nr = calls[0][0][3] & 3
    return (clob, nargs, ty, nr)


def typed(rec, old, sums, digest):
    flags, ncalls = rec[1] & 255, rec[3]
    clob, nargs, ty, nr = old
    if flags & F_LEAF:
        ty = mix(digest, 1) | 1
    elif not ncalls:
        ty = mix(digest, 2) | 1
    else:
        for i in range(ncalls):
            t = sums[rec[4 + 2 * i]][2]
            if t == 0:
                continue
            derived = conflict_ty(digest) if is_conflict(t) else mix(digest, t) | 1
            if ty == 0:
                ty = derived
            elif ty != derived:
                ty = conflict_ty(digest)
    return (clob, nargs, ty, nr)


def fixpoint(recs, members, sums, fixed, step, solver, limit, rng):
    """Apply step to the members until nothing changes.
    Returns (most evaluations of one member, evaluations, limit hit)."""
    order = [m for m in post_order(recs, members) if m not in fixed]
    if solver == "asc":
        order = sorted(order)
    evals = 0
    if solver in ("post", "asc"):
        rounds, changed = 0, True
        while changed:
            if rounds >= limit:
                return rounds, evals, True
            rounds += 1
            changed = False
            for m in order:
                new = step(m)
                evals += 1
                if new != sums[m]:
                    sums[m] = new
                    changed = True
        return rounds, evals, False
    inside = set(order)
    users = {m: [] for m in order}
    for m in order:
        for c in recs[m][4::2]:
            if c in inside:
                users[c].append(m)
    queue = collections.deque(order)
    if solver == "lifo":
        queue.reverse()
    queued, count, most = set(order), collections.Counter(), 0
    while queue:
        if solver == "lifo":
            m = queue.pop()
        elif solver == "random":
            i = rng.randrange(len(queue))
            queue[i], queue[-1] = queue[-1], queue[i]
            m = queue.pop()
        else:
            m = queue.popleft()
        queued.discard(m)
        if count[m] >= limit:
            return most, evals, True
        count[m] += 1
        most = max(most, count[m])
        evals += 1
        new = step(m)
        if new != sums[m]:
            sums[m] = new
            for u in users[m]:
                if u not in queued:
                    queued.add(u)
                    queue.append(u)
    return most, evals, False


def solve_group(recs, members, sums, solver="worklist", limit=4096, first_wins=False, rng=None):
    """Write the answers for one group into sums.
    Returns (most evaluations of one member, evaluations, limit hit)."""
    inside = set(members)
    poisoned = {m for m in members if recs[m][1] & F_POISON}
    # in a group of one the function and the group are the same thing
    for m in members:
        sums[m] = (ALL, 8, M32, NR_NO | S_QUAR) if m in poisoned else (0, UNKNOWN, 0, NR_UNKNOWN)
    if len(poisoned) == len(members):
        return 0, 0, False
    rng = rng or random.Random(members[0])
    r1, e1, h1 = fixpoint(recs, members, sums, poisoned,
                          lambda m: flow(recs[m], sums[m], sums, first_wins), solver, limit, rng)
    digest = {}
    for m in members:
        if m in poisoned:
            continue
        args = []
        for c in recs[m][4::2]:
            a = sums[c][1]
            args.append(8 if a == UNKNOWN and c in inside else a)
        digest[m] = mix(fnv(recs[m]), fnv(args))
    r2, e2, h2 = fixpoint(recs, members, sums, poisoned,
                          lambda m: typed(recs[m], sums[m], sums, digest[m]), solver, limit, rng)
    hit = h1 or h2
    for m in members:
        if m in poisoned:
            continue
        clob, nargs, ty, nr = sums[m]
        if nargs == UNKNOWN:
            nargs = 8
        if ty == 0:
            ty = M32
        if nr & 3 == NR_UNKNOWN:
            nr = NR_NO
        sums[m] = (ALL, 8, M32, NR_NO | S_LIMIT) if hit else (clob, nargs, ty, nr)
    return max(r1, r2), e1 + e2, hit


def analyse(recs, solver="worklist", limit=4096, stats=None, first_wins=False, seed=0):
    sums = [None] * len(recs)
    rng = random.Random(seed)
    for members in components(recs):
        r, e, h = solve_group(recs, members, sums, solver, limit, first_wins, rng)
        if stats is not None and len(members) > stats.get("size", 0):
            stats.update(size=len(members), rounds=r, evals=e, limit_hit=h, members=members)
    return sums


def result_bytes(sums):
    return struct.pack("<I", len(sums)) + b"".join(struct.pack("<4I", *s) for s in sums)
