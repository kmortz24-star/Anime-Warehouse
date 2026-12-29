"""Stage 4: discovery review from verified, refined pool. No publishing.
No new data inferred: Japan-specific popularity and English dub still require
separate sourced evidence. Recent-airing review is a snapshot, not live discovery.
"""
import argparse, collections, datetime as dt, hashlib, json, math, random
from pathlib import Path
from zoneinfo import ZoneInfo
from build_anime_inventory import TARGETS

def rng_for(label, date):
    return random.Random(int.from_bytes(hashlib.sha256(f"anime-warehouse-v1:{label}:{date}".encode()).digest()[:8],"big"))

def date_of(s):
    try:return dt.date.fromisoformat(s or "")
    except (TypeError,ValueError):return None

def shuffle_daily(eligible, date, target=200):
    # Small rows receive higher per-item representation but large rows still
    # contribute more titles. Overlap is not a multiplicative advantage.
    rng=rng_for("daily",date)
    weights={}
    for n,ids in eligible.items():
        if not ids:continue
        factor=.45 if n=="Kids" else 1.0
        w=factor/math.sqrt(len(ids))
        for i in ids:weights[i]=max(weights.get(i,0),w)
    # Weighted sampling without replacement using exponential race keys.
    keys=[(-math.log(max(rng.random(),1e-15))/weights[i],i) for i in sorted(weights)]
    chosen=[i for _,i in sorted(keys)[:target]]
    rng.shuffle(chosen)
    return chosen

def weekly(ids, label, date, target):
    start=date-dt.timedelta(days=date.weekday())
    ids=list(dict.fromkeys(ids))
    rng_for(label,start).shuffle(ids)
    return ids[:target]

def recent_activity(r,date):
    last=date_of(r.get("last_air_date"))
    nxt=date_of((r.get("next_episode") or {}).get("air_date"))
    age=(date-last).days if last else None
    # Only released series; no future-only premieres. Recently aired episodes
    # or a verified upcoming return within 14 days with an earlier aired episode.
    if r.get("whole_series_episodes",0) is None or r.get("whole_series_episodes",0)<=0:return None
    if last is None or age<0:return None
    days_until=(nxt-date).days if nxt else None
    if age<=84:
        recency=100 if age<=14 else 80 if age<=28 else 50 if age<=56 else 25
    elif r.get("status")=="Returning Series" and days_until is not None and 0<=days_until<=14:
        recency=75
    else:return None
    # Favor actual recent airings; popularity is a tie-breaker, not a substitute.
    pop=min(100,100*math.log1p(max(0,r.get("popularity") or 0))/math.log1p(100))
    q=(r.get("quality") or 0)*10
    return .65*recency+.20*q+.15*pop

def hidden_candidates(rows,must,kids,date):
    out=[]
    for r in rows:
        if r["id"] in must or r["id"] in kids:continue
        if not r.get("identity_verified"):continue
        if r.get("quality") is None or r["quality"]<7.4:continue
        if r.get("votes") is None or not 25<=r["votes"]<=250:continue
        last=date_of(r.get("last_air_date"))
        if last and (date-last).days<28:continue
        # Proxy for overlooked titles: high quality and moderate vote volume,
        # not a claim of objectively low awareness in all markets.
        q=r["quality"]*10
        obscurity=100*(1-math.log1p(r["votes"])/math.log1p(1000))
        score=.85*q+.15*obscurity
        out.append((score,r["id"]))
    return [i for _,i in sorted(out,key=lambda x:(-x[0],x[1]))[:300]]

def build(d,date):
    rows=d["series"];byid={r["id"]:r for r in rows}
    c={n:list(ids) for n,ids in d["catalogs"].items()}
    must=c["Must Watch"]
    gems=hidden_candidates(rows,set(must),set(c["Kids"]),date)
    eligible={n:[i for i in ids if i in byid and byid[i].get("quality") is not None and byid[i]["quality"]>=7.0] for n,ids in d["shuffle_eligible"].items()}
    c["Daily Shuffle"]=shuffle_daily(eligible,date,TARGETS["Daily Shuffle"])
    c["Must Watch"]=weekly(must,"must-watch",date,TARGETS["Must Watch"])
    c["Hidden Gems"]=weekly(gems,"hidden-gems",date,TARGETS["Hidden Gems"])
    recent=[(recent_activity(r,date),r["id"]) for r in rows]
    recent=[(score,i) for score,i in recent if score is not None]
    recent.sort(key=lambda x:(-x[0],x[1]))
    c["New & Trending"]=[i for _,i in recent[:TARGETS["New & Trending"]]]
    pool=set().union(*(set(ids) for ids in eligible.values()))
    assert len(pool)>=TARGETS["Daily Shuffle"],"Quality-eligible shuffle pool insufficient; do not add filler"
    assert len(c["Daily Shuffle"])==TARGETS["Daily Shuffle"]
    assert set(c["Daily Shuffle"])<=pool
    assert len(c["Must Watch"])==TARGETS["Must Watch"]
    assert set(c["Hidden Gems"]).isdisjoint(must)
    assert len(c["Hidden Gems"])<=TARGETS["Hidden Gems"]
    assert all(len(ids)==len(set(ids)) for ids in c.values())
    samples=[shuffle_daily(eligible,date+dt.timedelta(days=i),TARGETS["Daily Shuffle"]) for i in range(28)]
    assert all(len(set(ids))==200 and set(ids)<=pool for ids in samples)
    assert len({tuple(ids) for ids in samples})==28
    assert samples[0]==shuffle_daily(eligible,date,200)
    for j in range(7):
        monday=date-dt.timedelta(days=date.weekday())
        assert weekly(gems,"hidden-gems",monday+j*dt.timedelta(days=1),150)==weekly(gems,"hidden-gems",monday,150)
    seen=set().union(*(set(x) for x in samples))
    overlap=sum(len(set(a)&set(b)) for a,b in zip(samples,samples[1:]))/(len(samples)-1)
    counts=collections.Counter(i for sample in samples for i in sample)
    audit={"review_date":str(date),"mode":"development_snapshot","row_counts":{n:len(ids) for n,ids in c.items()},
        "shuffle_unique_eligible_after_quality_floor":len(pool),"shuffle_genre_eligible_counts":{n:len(ids) for n,ids in eligible.items()},
        "shuffle_28day_distinct":len(seen),"shuffle_mean_adjacent_day_overlap":round(overlap,1),
        "shuffle_28day_min_appearances":min((counts[i] for i in pool),default=0),
        "shuffle_28day_max_appearances":max(counts.values(),default=0),
        "hidden_gems_pool":len(gems),"hidden_gems_rule":"quality >= 7.4, 25–250 TMDB votes, not Must Watch or Kids, no airing in last 28 days; proxy for under-recognition",
        "trending_snapshot_eligible":len(recent),"trending_target":TARGETS["New & Trending"],
        "top_examples":{n:[byid[i]["title"] for i in c[n][:12]] for n in ["Daily Shuffle","Must Watch","Hidden Gems","New & Trending"]},
        "deferred":["Japan Favorites: domestic evidence","Anime Adjacent: separately verified non-Japanese animation","Dub availability: documented evidence","New & Trending: fresh seasonal discovery beyond snapshot"],
        "note":"No profile or live catalog changed. Short rows stay short rather than receive stale or weak filler."}
    result={**d,"catalogs":c,"discovery_pools":{"daily_shuffle":eligible,"must_watch":must,"hidden_gems":gems},"deferred":audit["deferred"],"notes":d["notes"]+[audit["note"]]}
    return result,audit

def self_test():
    day=dt.date(2026,12,28)
    elig={"Action / Adventure":[f"tv:{i}" for i in range(250)],"Sci-Fi":[f"tv:{i}" for i in range(100,350)],"Kids":[f"tv:{i}" for i in range(400,415)]}
    a=shuffle_daily(elig,day);b=shuffle_daily(elig,day+dt.timedelta(days=1))
    assert len(a)==len(set(a))==200 and a==shuffle_daily(elig,day) and a!=b
    assert weekly(list(range(300)),"gems",day,150)==weekly(list(range(300)),"gems",day+dt.timedelta(days=6),150)
    r={"whole_series_episodes":12,"last_air_date":"2026-12-27","quality":8,"popularity":20}
    assert recent_activity(r,day) is not None
    assert recent_activity({**r,"last_air_date":"2025-01-01"},day) is None
    assert recent_activity({**r,"last_air_date":"2027-01-01"},day) is None
    print("PASS: deterministic unique daily sampling, weekly rotation, no stale or future-only trending filler")

def main():
    p=argparse.ArgumentParser();p.add_argument("--self-test",action="store_true");p.add_argument("--source",type=Path);p.add_argument("--out",type=Path,default=Path("discovery-review"));p.add_argument("--date",type=dt.date.fromisoformat);a=p.parse_args()
    if a.self_test:self_test();return
    if not a.source:p.error("--source required")
    day=a.date or dt.datetime.now(ZoneInfo("America/New_York")).date()
    result,audit=build(json.loads(a.source.read_text()),day)
    a.out.mkdir(parents=True,exist_ok=True)
    for name,obj in [("discovery-draft.json",result),("discovery-audit.json",audit)]:
        (a.out/name).write_text(json.dumps(obj,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    print(json.dumps(audit,ensure_ascii=False,indent=2))
if __name__=="__main__":main()
