import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "model"))
import rate

P = dict(margin_cap=4, ridge_lambda=1.0, event_weight=1.0, min_games=1, national_threshold=0.8, stability_variants=[])

def g(h, a, hs, as_, neutral=True):
    return dict(home=h, away=a, hs=hs, as_=as_, neutral=neutral, date="2026-09-01")

def test_stronger_team_rates_higher():
    games = [g("A", "B", 2, 0), g("B", "C", 2, 0), g("A", "C", 3, 0)]
    r, _ = rate.solve(games, 4, 1.0, 1.0)
    assert r["A"] > r["B"] > r["C"]

def test_margin_cap():
    r1, _ = rate.solve([g("A", "B", 9, 0)], 4, 1.0, 1.0)
    r2, _ = rate.solve([g("A", "B", 4, 0)], 4, 1.0, 1.0)
    assert abs(r1["A"] - r2["A"]) < 1e-9

def test_strength_of_schedule():
    # X and Y both win by 1, but X beat the stronger opponent.
    games = [g("S", "W", 3, 0), g("S", "W", 3, 0), g("X", "S", 1, 0), g("Y", "W", 1, 0)]
    r, _ = rate.solve(games, 4, 1.0, 1.0)
    assert r["X"] > r["Y"]

def test_disconnected_table_ranks_by_group():
    games = [g("A", "B", 1, 0), g("C", "D", 1, 0)]
    res = rate.rate_table(games, P)
    assert res["national"] is False and res["groups"] == 2
    assert sorted(t["rank"] for t in res["table"]) == [1, 1, 2, 2]

def test_clean_team():
    assert rate.clean_team("  Bay Area Surf - ECNL G10 ") == "Bay Area Surf ECNL G10"

def test_name_key_merges_formats_not_words():
    k = rate.name_key
    assert k("Baltimore Celtic ECNL RL B2013/14") == k("Baltimore Celtic ECNL RL B2013/2014")
    assert k("Match Fit Surf ECNL RL G2012/13") == k("Matchfit Surf ECNL RL G2012/13")
    assert k("LA Breakers ECNL G2009-2010") == k("LA Breakers ECNL G2009/10")
    assert k("SUSA FC ACADEMY ECNL RL B2013/14") != k("SUSA FC ECNL RL B2013/14")
    assert k("Wake FC N1 B 2013 Academy South (NC)") != k("Wake FC N1 B 2013 South (NC)")

def test_canonical_names_picks_most_used():
    games = [g("Capital FC G2012/13", "B", 1, 0), g("Capital FC G2012/13", "C", 1, 0), g("Capital FC G2012/2013", "D", 1, 0)]
    canon, merges = rate.canonical_names(games)
    assert canon["Capital FC G2012/2013"] == "Capital FC G2012/13" and len(merges) == 1

def test_club_key_strips_league_and_years():
    assert rate.club_key("Solar SC ECNL B2010/11") == rate.club_key("SOLAR SC ECNL RL G2013/14") == "solarsc"

def test_bridge_ranks_every_team_in_one_list():
    # two conferences that never met; club strength from another age says East is stronger
    games = [g("EastA ECNL B10", "EastB ECNL B10", 1, 0), g("EastB ECNL B10", "EastC ECNL B10", 1, 0),
             g("WestA ECNL B10", "WestB ECNL B10", 1, 0), g("WestB ECNL B10", "WestC ECNL B10", 1, 0)]
    ref = {"easta": 2.0, "eastb": 1.5, "eastc": 1.0, "westa": -1.0, "westb": -1.5, "westc": -2.0}
    out = rate.rate_table(games, dict(P, bridge_min_links=3), force_national=True, ref=ref)
    assert out["national"] and len(out["table"]) == 6 and "bridge" in out
    order = [r["team"].split()[0] for r in out["table"]]
    assert order[:3] == ["EastA", "EastB", "EastC"]
    assert all(r.get("link") == "bridged" for r in out["table"] if r["team"].startswith("West"))

def test_unlinked_group_is_flagged():
    games = [g("A1 ECNL B10", "A2 ECNL B10", 1, 0), g("Z1 ECNL B10", "Z2 ECNL B10", 1, 0)]
    out = rate.rate_table(games, dict(P, bridge_min_links=3), force_national=True, ref={})
    assert {r.get("link") for r in out["table"] if r["group"] != 0} == {"unlinked"}

def test_tie_band_breaks_on_goal_difference():
    r = {"A": 0.51, "B": 0.55, "C": 0.30}
    tb = {"A": (2.0, 3.0, 1.0, 4), "B": (1.0, 2.0, 1.0, 4), "C": (5.0, 5.0, 0.0, 4)}
    ranks = rate.rank_order(r, ["A", "B", "C"], {}, True, tb, 0.1)
    assert ranks == {"A": 1, "B": 2, "C": 3}   # A and B share a band, A has better GD; C is a lower band

def test_club_key_strips_team_numbers():
    assert rate.club_key("AC Brea (2)") == rate.club_key("AC Brea") == rate.club_key("AC Brea 2")

def test_regions_from_conference_and_event():
    games = [dict(home="W1", away="W2", hs=1, as_=0, neutral=False, conf_home="PACNW", conf_away="PACNW", date="2026-09-01"),
             dict(home="W1", away="X", hs=1, as_=0, neutral=True, event="ev W", date="2026-09-01")]
    p = dict(P, regions={"EA": {"conferences": {"West": ["PACNW"], "East": ["Texas"]}, "events": {"ev W": "West"}}})
    out = rate.rate_table(games, p, league="EA")
    assert {r["team"]: r.get("region") for r in out["table"]} == {"W1": "West", "W2": "West", "X": "West"}
    assert out["regions"] == ["West"]

def test_region_team_override_splits_a_conference():
    games = [dict(home="Atletico Dallas", away="CF10 Houston FC", hs=1, as_=0, neutral=False, conf_home="Texas", conf_away="Texas", date="2026-09-01")]
    p = dict(P, regions={"EA": {"conferences": {"East": ["Texas"]},
                                "team_overrides": [{"conference": "Texas", "pattern": "(?i)\\b(dallas|dfw|el paso)\\b", "region": "West"}]}})
    out = rate.rate_table(games, p, league="EA")
    assert {r["team"]: r.get("region") for r in out["table"]} == {"Atletico Dallas": "West", "CF10 Houston FC": "East"}

def test_club_key_strips_aspire_tag():
    assert rate.club_key("Wake FC Aspire 12/13") == rate.club_key("Wake FC GA 12/13") == "wakefc"


# 1.6.0 (decision 0011): leave-one-out SoS, rating standard errors, result probabilities

def test_loo_matches_a_full_refit():
    games = [g("A", "B", 3, 0), g("B", "C", 1, 1), g("C", "D", 2, 1), g("A", "D", 1, 0), g("A", "B", 2, 2, neutral=False)]
    _, _, _, _, loo = rate.fit_detail(games, 6, 1.0, 1.0)
    refit, _ = rate.solve([x for x in games if "A" not in (x["home"], x["away"])], 6, 1.0, 1.0)
    assert abs(loo[("A", "B")] - refit["B"]) < 1e-9 and abs(loo[("A", "D")] - refit["D"]) < 1e-9

def test_loo_sos_does_not_reward_losing_to_the_opponent():
    # X and Y play the same schedule except one result vs S: X beats S, Y loses to S.
    base = [g("S", "W", 2, 0), g("S", "W", 1, 0), g("W", "V", 1, 0), g("S", "V", 2, 1)]
    win = rate.rate_table(base + [g("X", "S", 2, 0), g("X", "V", 1, 0)], P)
    lose = rate.rate_table(base + [g("X", "S", 0, 2), g("X", "V", 1, 0)], P)
    sos = lambda out, key: next(r[key] for r in out["table"] if r["team"] == "X")
    assert sos(win, "sos_full") < sos(lose, "sos_full")          # the old SoS leaned on X's own result
    assert abs(sos(win, "sos") - sos(lose, "sos")) < 1e-9         # the new one does not

def test_fewer_games_wider_error_and_band():
    games = [g("A", "B", 1, 0), g("B", "C", 1, 0), g("C", "A", 0, 1)] * 4 + [g("A", "N", 2, 0)]
    out = rate.rate_table(games, dict(P, provisional_se_ratio=0.6))
    row = {r["team"]: r for r in out["table"]}
    assert row["N"]["rating_se"] > row["B"]["rating_se"]
    assert row["N"]["rank_band"][1] - row["N"]["rank_band"][0] >= row["B"]["rank_band"][1] - row["B"]["rank_band"][0]
    assert row["N"].get("provisional") and not row["B"].get("provisional")
    assert all(r["rank_band"][0] <= r["rank"] <= r["rank_band"][1] for r in out["table"])

def test_result_probs():
    pw, pd, pl = rate.result_probs(0.0, 0.5, 1.5)
    assert abs(pw - pl) < 1e-12 and abs(pw + pd + pl - 1) < 1e-12
    pw2, _, pl2 = rate.result_probs(1.0, 0.5, 1.5)
    assert pw2 > pw and pl2 < pl

def test_backtest_beats_baseline_on_a_clear_ladder():
    import datetime as dt, backtest
    teams = ["T%d" % i for i in range(8)]
    games, d0 = [], dt.date(2026, 8, 3)
    for wk in range(10):
        for i in range(8):
            for j in range(i + 1, 8):
                if (i + j + wk) % 3 == 0:
                    margin = (j - i) // 2
                    games.append(dict(table="L Boys U14", home=teams[i], away=teams[j], hs=margin, as_=0,
                                      neutral=True, date=(d0 + dt.timedelta(days=7 * wk + 1)).isoformat()))
    p = dict(margin_cap=6, ridge_lambda=1.0, event_weight=1.0, version="t",
             backtest=dict(first_cutoff="2026-08-17", min_fit_games=20))
    res = backtest.run(games, p, "2026-10-12")
    assert res["scored_weeks"] >= 3
    assert res["season_to_date"]["model"]["log_loss"] < res["season_to_date"]["baseline_log_loss"]
