# Research Hub - counting votes when teammates rank each other's answers (Council, and the vote at the end of
# "Everyone answers"). Pure functions: no database, no network, no AI. Written from scratch for Pi Hub.
#
# A ballot is one voter's opinion:
#   {"voter": "Codex", "ranking": ["a", "c"], "approve": ["a"], "reasons": {"a": "why", "c": "why"}}
# ranking is best first and may leave candidates out (a voter never ranks its own answer).
#
#   borda(ballots, candidates)        points: in a ballot of k answers, 1st gets k, 2nd k-1 ... last 1, left out 0.
#                                     score = points / the most it could have got from the ballots that could rank it.
#   approval(ballots, candidates)     how many voters said "I'd rely on this one".
#   tally(ballots, candidates, ...)   the full result: order, winner or "no consensus", and the minority report.
#   minority_report(ballots, order)   the ballot that disagrees most with the result, always given when there are ballots.

NO_CONSENSUS_MARGIN = 0.10      # the top two answers' scores closer than this (on a 0-1 scale) = no consensus


def _clean(ballot, candidates):
    """Only real candidates, each once, never the voter's own answer."""
    own = ballot.get("own")
    seen, ranking = set(), []
    for x in ballot.get("ranking") or []:
        if x in candidates and x != own and x not in seen:
            seen.add(x)
            ranking.append(x)
    approve = [x for x in dict.fromkeys(ballot.get("approve") or []) if x in candidates and x != own]
    return ranking, approve


def borda(ballots, candidates):
    """{candidate: {"points", "possible", "score", "firsts"}}."""
    out = {c: {"points": 0, "possible": 0, "score": 0.0, "firsts": 0} for c in candidates}
    for b in ballots:
        ranking, _ = _clean(b, candidates)
        k = len(ranking)
        if not k:
            continue
        for pos, cand in enumerate(ranking):
            out[cand]["points"] += k - pos
        out[ranking[0]]["firsts"] += 1
        for cand in candidates:              # every answer this voter was allowed to rank could have come first
            if cand != b.get("own"):
                out[cand]["possible"] += k
    for v in out.values():
        v["score"] = round(v["points"] / v["possible"], 4) if v["possible"] else 0.0
    return out


def approval(ballots, candidates):
    """{candidate: {"approvals", "voters", "share"}}: voters = ballots that could approve it (not its author)."""
    out = {c: {"approvals": 0, "voters": 0, "share": 0.0} for c in candidates}
    for b in ballots:
        ranking, approve = _clean(b, candidates)
        if not ranking and not approve:
            continue
        for cand in candidates:
            if cand != b.get("own"):
                out[cand]["voters"] += 1
        for cand in approve:
            out[cand]["approvals"] += 1
    for v in out.values():
        v["share"] = round(v["approvals"] / v["voters"], 4) if v["voters"] else 0.0
    return out


def _discord(ranking, order):
    """How far one ballot is from the overall order, 0 (same) to 1 (reversed), over the answers it ranked."""
    where = {c: i for i, c in enumerate(order)}
    items = [c for c in ranking if c in where]
    pairs = bad = 0
    for i in range(len(items)):
        for j in range(i + 1, len(items)):
            pairs += 1
            if where[items[i]] > where[items[j]]:
                bad += 1
    return bad / pairs if pairs else 0.0


def minority_report(ballots, order, candidates=None):
    """The strongest dissent: the ballot furthest from the result (a different first choice counts extra).
    Always returns one when any ballot has a ranking, with agrees=True when nobody actually disagreed."""
    candidates = candidates or order
    winner = order[0] if order else None
    best = None
    for b in ballots:
        ranking, _ = _clean(b, candidates)
        if not ranking:
            continue
        score = _discord(ranking, order) + (0.5 if ranking[0] != winner else 0.0)
        if best is None or score > best[0]:
            best = (score, b, ranking)
    if best is None:
        return None
    score, b, ranking = best
    reasons = b.get("reasons") or {}
    top = ranking[0]
    return {"voter": b.get("voter"), "top": top, "ranking": ranking, "dissent": round(score, 4), "agrees": score == 0,
            "reason": str(reasons.get(top) or next(iter(reasons.values()), "") or "").strip()[:400]}


def tally(ballots, candidates, threshold=NO_CONSENSUS_MARGIN):
    """Borda order with approvals alongside, the winner or an explicit no consensus, and the minority report."""
    candidates = list(dict.fromkeys(candidates))
    bs = borda(ballots, candidates)
    ap = approval(ballots, candidates)
    counted = sum(1 for b in ballots if _clean(b, candidates)[0])
    order = sorted(candidates, key=lambda c: (-bs[c]["score"], -ap[c]["share"], -bs[c]["firsts"], candidates.index(c)))
    rows = [{"candidate": c, "points": bs[c]["points"], "score": bs[c]["score"], "firsts": bs[c]["firsts"],
             "approvals": ap[c]["approvals"], "approval_share": ap[c]["share"]} for c in order]
    margin = round(rows[0]["score"] - rows[1]["score"], 4) if len(rows) > 1 else (rows[0]["score"] if rows else 0.0)
    consensus = bool(counted) and len(rows) > 0 and (len(rows) == 1 or margin >= threshold)
    winner = order[0] if consensus else None
    if not counted:
        why = "No usable rankings came back, so there is no result."
    elif consensus:
        why = f"Clear winner: it scored {rows[0]['score']:.0%} of the possible points, {margin:.0%} ahead of the next."
    else:
        why = f"No consensus: the top answers are within {margin:.0%} of each other (the line is {threshold:.0%})."
    by_approval = max(candidates, key=lambda c: (ap[c]["share"], -order.index(c))) if candidates else None
    if consensus and by_approval and by_approval != winner and ap[by_approval]["share"] > ap[winner]["share"]:
        why += " Note: a different answer got more approvals."
    return {"order": rows, "winner": winner, "consensus": consensus, "margin": margin, "threshold": threshold,
            "ballots": counted, "why": why, "approval_winner": by_approval if counted else None,
            "minority": minority_report(ballots, order, candidates)}
