"""Sliding 15-puzzle: exact minimum moves via A* with additive
pattern-database heuristics (see README.md).  The heuristic never
overshoots, and search stops only when the solved board is opened,
so each answer is proven optimal."""

import base64
import lzma
import os
import sys

GROUPS1 = ((9, 6, 5, 2, 1), (12, 8, 7, 4, 3), (15, 14, 13, 11, 10))
GROUPS2 = ((3, 6, 2, 5, 1), (15, 14, 10, 13, 9), (12, 8, 4, 11, 7))
TRANSPOSE = tuple((p % 4) * 4 + p // 4 for p in range(16))
WEIGHTS = (32760, 2184, 156, 12, 1)  # Lehmer weights
# Pack = ((rank * 16) << 20) | nibble_positions; lookup table[(pack >> 20)
# + blank]. Horizontal slide in slot s: pack += HCOEF[s] * (new - old).
HCOEF = tuple((WEIGHTS[s] * 16 << 20) + (1 << (4 * s)) for s in range(5))

NEIGHBORS = tuple(
    tuple(p + d for d, ok in ((-4, p > 3), (4, p < 12), (-1, p % 4),
                              (1, p % 4 < 3)) if ok)
    for p in range(16))
MD = [[abs(p // 4 - (t - 1) // 4) + abs(p % 4 - (t - 1) % 4)
       if t else 0 for p in range(16)] for t in range(16)]
MD_DELTA = [MD[t][b] - MD[t][nb] for t in range(16)
            for b in range(16) for nb in range(16)]
TILE_INFO = [None] + [  # per tile: (group, slot) in each division
    tuple(x for groups in (GROUPS1, GROUPS2)
          for gi, tiles in enumerate(groups) if t in tiles
          for x in (gi, tiles.index(t)))
    for t in range(1, 16)]


def vertical_delta(pack, slot, old, new):
    """Pack change when the tile in `slot` slides vertically old -> new."""
    idx = pack & 0xFFFFF
    lo = old if old < new else new
    hi = new if old < new else old
    dq = new - old
    delta = 0
    for j in range(5):
        if j == slot:
            continue
        p = (idx >> (4 * j)) & 15
        if lo < p < hi:
            if j < slot:
                dq -= 1 if new > old else -1
            else:
                delta -= WEIGHTS[j] if new < old else -WEIGHTS[j]
    delta += WEIGHTS[slot] * dq
    return (delta * 16 << 20) + ((new - old) << (4 * slot))


def initial_packs(pos, groups, transposed):
    packs = []
    for tiles in groups:
        if transposed:
            ps = [TRANSPOSE[pos[t]] for t in tiles]
        else:
            ps = [pos[t] for t in tiles]
        rank = 0
        idx = 0
        for i in range(5):
            q = ps[i]
            for j in range(i):
                if ps[j] < ps[i]:
                    q -= 1
            rank += q * WEIGHTS[i]
            idx |= ps[i] << (4 * i)
        packs.append((rank * 16 << 20) | idx)
    return packs


def solve(board, tables):
    pos = [0] * 16
    for p, t in enumerate(board):
        pos[t] = p
    blank = pos[0]
    manh = 0
    for t in range(1, 16):
        manh += MD[t][pos[t]]
    if manh == 0:
        return 0
    p0, p1, p2 = initial_packs(pos, GROUPS1, False)
    q0, q1, q2 = initial_packs(pos, GROUPS2, True)
    t0, t1, t2 = tables
    tb = TRANSPOSE[blank]
    h1 = manh + 2 * (t0[(p0 >> 20) + blank] + t1[(p1 >> 20) + blank]
                     + t2[(p2 >> 20) + blank])
    h2 = manh + 2 * (t0[(q0 >> 20) + tb] + t1[(q1 >> 20) + tb]
                     + t2[(q2 >> 20) + tb])
    h = h1 if h1 > h2 else h2
    key = 0
    for p, t in enumerate(board):
        key |= t << (4 * p)
    buckets = [dict() for _ in range(160)]
    buckets[h][0] = [(key, blank, -1, manh, p0, p1, p2, q0, q1, q2)]
    best = {key: 0}
    best_get = best.get
    neighbors, tile_info = NEIGHBORS, TILE_INFO
    hcoef, md_delta, transpose = HCOEF, MD_DELTA, TRANSPOSE
    vdelta = vertical_delta
    f = h
    cur_g = 0
    while f < 160:
        stack = buckets[f].get(cur_g)
        if not stack:
            cur_g -= 1
            if cur_g < 0:
                f += 1
                cur_g = max(buckets[f]) if f < 160 and buckets[f] else -1
            continue
        key, blank, prev, manh, p0, p1, p2, q0, q1, q2 = stack.pop()
        g = cur_g
        if g > best_get(key, 99):
            continue
        if f == g:
            return g
        ng = g + 1
        for nb in neighbors[blank]:
            if nb == prev:
                continue
            t = (key >> (4 * nb)) & 15
            nkey = key + (t << (4 * blank)) - (t << (4 * nb))
            if ng >= best_get(nkey, 99):
                continue
            nmanh = manh + md_delta[t * 256 + blank * 16 + nb]
            gi, si, gj, sj = tile_info[t]
            d = blank - nb
            if d == 1 or d == -1:  # horizontal; vertical when transposed
                dp = hcoef[si] * d
                old2 = transpose[nb]
                new2 = transpose[blank]
                if gj == 0:
                    nq0 = q0 + vdelta(q0, sj, old2, new2)
                    nq1, nq2 = q1, q2
                elif gj == 1:
                    nq0 = q0
                    nq1 = q1 + vdelta(q1, sj, old2, new2)
                    nq2 = q2
                else:
                    nq0, nq1 = q0, q1
                    nq2 = q2 + vdelta(q2, sj, old2, new2)
            else:  # vertical; horizontal when transposed
                dp = None
                dq = hcoef[sj] * (transpose[blank] - transpose[nb])
                if gj == 0:
                    nq0, nq1, nq2 = q0 + dq, q1, q2
                elif gj == 1:
                    nq0, nq1, nq2 = q0, q1 + dq, q2
                else:
                    nq0, nq1, nq2 = q0, q1, q2 + dq
            if gi == 0:
                np0 = p0 + (dp if dp is not None else vdelta(p0, si, nb, blank))
                np1, np2 = p1, p2
            elif gi == 1:
                np0 = p0
                np1 = p1 + (dp if dp is not None else vdelta(p1, si, nb, blank))
                np2 = p2
            else:
                np0, np1 = p0, p1
                np2 = p2 + (dp if dp is not None else vdelta(p2, si, nb, blank))
            nh1 = nmanh + 2 * (t0[(np0 >> 20) + nb] + t1[(np1 >> 20) + nb]
                               + t2[(np2 >> 20) + nb])
            tnb = transpose[nb]
            nh2 = nmanh + 2 * (t0[(nq0 >> 20) + tnb] + t1[(nq1 >> 20) + tnb]
                               + t2[(nq2 >> 20) + tnb])
            nh = nh1 if nh1 > nh2 else nh2
            best[nkey] = ng
            nf = ng + nh
            bf = buckets[nf]
            node = (nkey, nb, blank, nmanh, np0, np1, np2, nq0, nq1, nq2)
            st = bf.get(ng)
            if st is None:
                bf[ng] = [node]
            else:
                st.append(node)
            if nf == f and ng > cur_g:
                cur_g = ng
    return -1


def load_tables():
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "table.txt")
    with open(path, "rb") as fh:
        raw = lzma.decompress(base64.b64decode(fh.read()))
    size = 524160 * 16
    return (raw[0:size], raw[size:2 * size], raw[2 * size:3 * size])


def main():
    input_dir = os.environ.get("MAKEFUN_INPUT_DIR", "/input")
    output_dir = os.environ.get("MAKEFUN_OUTPUT_DIR", "/output")
    names = []
    try:
        names = sorted(n for n in os.listdir(input_dir) if n.endswith(".in"))
    except OSError:
        names = []
    if names:
        with open(os.path.join(input_dir, names[0]), "rb") as fh:
            data = fh.read()
    else:
        data = sys.stdin.buffer.read()
    nums = list(map(int, data.split()))
    boards = [nums[i:i + 16] for i in range(0, len(nums) - 15, 16)]
    if any(any(board) and board != list(range(1, 16)) + [0]
           for board in boards):
        tables = load_tables()
        answers = [solve(board, tables) for board in boards]
    else:
        answers = [0] * len(boards)
    out = "".join("%d\n" % a for a in answers).encode()
    if names:
        os.makedirs(output_dir, exist_ok=True)
        out_name = names[0][:-3] + ".out"
        with open(os.path.join(output_dir, out_name), "wb") as fh:
            fh.write(out)
    else:
        sys.stdout.buffer.write(out)


if __name__ == "__main__":
    main()
