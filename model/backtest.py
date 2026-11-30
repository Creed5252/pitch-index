"""Weekly predictive check of the Pitch Index (decision 0011).

For every weekly cutoff of the season, rate each table on the games before the cutoff, then
predict the next seven days of games between teams that had already played. A predicted margin
becomes win/draw/loss chances through rate.result_probs; its two numbers (the draw zone and the
spread) are fitted only on earlier weeks, so every week is scored on games the model never saw.

Writes runs/<week>/backtest.json: one row per scored week (log loss, accuracy, Brier score, and the
same for a no-ratings baseline that only knows how often home wins, draws and away wins happen),
the latest week, and the result-model numbers fitted on everything so far.

Usage: python model/backtest.py --week 2026-11-23 [--ledger PATH] [--out DIR]
"""
import argparse, collections, datetime as dt, json, os
import numpy as np
import rate

DAY = dt.timedelta(days=1)


def ncdf(x):
    """Standard normal CDF, vectorized (Abramowitz-Stegun 7.1.26 erf, error under 1.5e-7)."""
    z = np.abs(x) / np.sqrt(2)
    t = 1 / (1 + 0.3275911 * z)
    poly = t * (0.254829592 + t * (-0.284496736 + t * (1.421413741 + t * (-1.453152027 + t * 1.061405429))))
    erf = 1 - poly * np.exp(-z * z)
    return 0.5 * (1 + np.sign(x) * erf)


def probs(m, dhw, scale):
    pw = 1 - ncdf((dhw - m) / scale)
    pl = ncdf((-dhw - m) / scale)
    return np.stack([pw, np.clip(1 - pw - pl, 1e-12, 1), pl], axis=-1)


def outcome(hs, as_):
    return 0 if hs > as_ else 1 if hs == as_ else 2


def fit_result_model(m, o):
    """Maximum-likelihood draw zone and spread on (predicted margin, outcome) pairs."""
    def ll(d, s):
        p = probs(m[None, None, :], d[:, :, None], s[:, :, None])
        return np.log(np.clip(np.take_along_axis(p, o[None, None, :, None], -1)[..., 0], 1e-12, 1)).sum(-1)
    d, s = np.meshgrid(np.arange(0.05, 1.51, 0.1), np.arange(0.5, 4.01, 0.1), indexing="ij")
    i = np.unravel_index(np.argmax(ll(d, s)), d.shape)
    d0, s0 = d[i], s[i]
    d, s = np.meshgrid(np.arange(max(d0 - 0.1, 0.01), d0 + 0.101, 0.01), np.arange(max(s0 - 0.1, 0.1), s0 + 0.101, 0.01), indexing="ij")
    i = np.unravel_index(np.argmax(ll(d, s)), d.shape)
    return round(float(d[i]), 3), round(float(s[i]), 3)


def score(p, o):
    n = len(o)
    pick = p[np.arange(n), o]
    onehot = np.eye(3)[o]
    return dict(games=n, log_loss=round(float(-np.log(np.clip(pick, 1e-12, 1)).mean()), 4),
                accuracy=round(float((p.argmax(1) == o).mean()), 4),
                brier=round(float(((p - onehot) ** 2).sum(1).mean()), 4))


def predictions(games, p, cutoffs):
    """(cutoff, predicted margin, outcome) for every game in the week after each cutoff whose two
    teams both played before the cutoff in the same table."""
    by_table = collections.defaultdict(list)
    for g in games:
        by_table[g["table"]].append(g)
    out = []
    for c in cutoffs:
        c_s, e_s = c.isoformat(), (c + 7 * DAY).isoformat()
        for tg in by_table.values():
            train = [g for g in tg if g["date"] < c_s]
            test = [g for g in tg if c_s <= g["date"] < e_s]
            if not train or not test:
                continue
            r, hfa = rate.solve(train, p["margin_cap"], p["ridge_lambda"], p["event_weight"])
            for g in test:
                if g["home"] in r and g["away"] in r:
                    m = r[g["home"]] - r[g["away"]] + (0 if g["neutral"] else hfa)
                    out.append((c_s, m, outcome(g["hs"], g["as_"])))
    return out


def run(games, p, week):
    bt = p.get("backtest", {})
    first = dt.date.fromisoformat(bt.get("first_cutoff", "2026-09-07"))
    end = dt.date.fromisoformat(week)
    cutoffs = []
    c = first
    while c + 7 * DAY <= end:
        cutoffs.append(c); c += 7 * DAY
    pred = predictions(games, p, cutoffs)
    weeks = []
    for c in cutoffs:
        c_s = c.isoformat()
        prior = [x for x in pred if x[0] < c_s]
        cur = [x for x in pred if x[0] == c_s]
        if len(prior) < bt.get("min_fit_games", 500) or not cur:
            continue
        pm, po = np.array([x[1] for x in prior]), np.array([x[2] for x in prior])
        d, s = fit_result_model(pm, po)
        m, o = np.array([x[1] for x in cur]), np.array([x[2] for x in cur])
        base = np.bincount(po, minlength=3) / len(po)
        row = dict(week_of=c_s, result_model=dict(draw_halfwidth=d, scale=s),
                   model=score(probs(m, d, s), o), baseline=score(np.tile(base, (len(o), 1)), o))
        weeks.append(row)
    allm, allo = np.array([x[1] for x in pred]), np.array([x[2] for x in pred])
    d, s = fit_result_model(allm, allo) if len(pred) else (None, None)
    return dict(week=week, methodology=p["version"], scored_weeks=len(weeks),
                latest=weeks[-1] if weeks else None, weeks=weeks,
                season_to_date=dict(
                    model=dict(games=int(sum(w["model"]["games"] for w in weeks)),
                               log_loss=round(float(np.average([w["model"]["log_loss"] for w in weeks], weights=[w["model"]["games"] for w in weeks])), 4) if weeks else None,
                               accuracy=round(float(np.average([w["model"]["accuracy"] for w in weeks], weights=[w["model"]["games"] for w in weeks])), 4) if weeks else None),
                    baseline_log_loss=round(float(np.average([w["baseline"]["log_loss"] for w in weeks], weights=[w["baseline"]["games"] for w in weeks])), 4) if weeks else None),
                result_model_fit=dict(draw_halfwidth=d, scale=s, games=len(pred)))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--week", required=True); ap.add_argument("--ledger"); ap.add_argument("--out")
    a = ap.parse_args()
    p = rate.load_params()
    ledger = a.ledger or os.path.join(rate.ROOT, "runs", a.week, "ledger.csv")
    out = a.out or os.path.join(rate.ROOT, "runs", a.week)
    games = [g for g in rate.read_ledger(ledger, rate.load_aliases()) if p["season_start"] <= g["date"] < a.week]
    canon, _ = rate.canonical_names(games)
    for g in games:
        g["home"], g["away"] = canon[g["home"]], canon[g["away"]]
    res = run(games, p, a.week)
    os.makedirs(out, exist_ok=True)
    json.dump(res, open(os.path.join(out, "backtest.json"), "w"), indent=1)
    for w in res["weeks"]:
        print(f'{w["week_of"]}  games={w["model"]["games"]:5d}  log loss {w["model"]["log_loss"]:.3f} (baseline {w["baseline"]["log_loss"]:.3f})  accuracy {w["model"]["accuracy"]:.1%}')
    print("result model fit:", res["result_model_fit"])


if __name__ == "__main__":
    main()
