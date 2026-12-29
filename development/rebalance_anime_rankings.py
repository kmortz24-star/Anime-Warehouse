"""Recognition-first Anime Warehouse revision, retaining verified genre eligibility.
Reputation is a transparent proxy, with a small editorial list of enduring classics.
Existing catalog IDs stay stable. Missing classics use TMDB find by IMDb ID.
"""
import argparse, collections, datetime as dt, json, math, os, re
from pathlib import Path
from zoneinfo import ZoneInfo
from rank_anime_draft import score as old_score
from build_anime_discovery import rng_for, shuffle_daily, recent_activity, date_of
from complete_anime_discovery import tmdb

# Editorial reputation, not a claimed objective survey. Match existing verified IDs.
# Keep franchise spinoffs out of the legacy boost unless independently notable.
CLASSICS={
"tv:1429","tv:37854","tv:13916","tv:31911","tv:65930","tv:85937","tv:95479",
"tv:30984","tv:62715","tv:12971","tv:12609","tv:12697","tv:46260","tv:31910",
"tv:30991","tv:890","tv:63926","tv:45790","tv:60863","tv:35935","tv:35610",
"tv:37863","tv:28136","tv:1063","tv:31724","tv:42509","tv:30669","tv:902",
"tv:31654","tv:9302","tv:60572","tv:3570","tv:35790","tv:12598","tv:26453",
"tv:1095","tv:30983","tv:57041","tv:45952","tv:42253","tv:40424",
"tv:21729","tv:21731","tv:21730","tv:61663","tv:24835","tv:85991",
"tv:61374","tv:45782","tv:46261","tv:73223","tv:62110","tv:42705",
"tv:23022","tv:30986","tv:54728","tv:65733","tv:57911","tv:5895",
"movie:129","movie:149","movie:8392","movie:4935","movie:12477","movie:16859",
"movie:12429","movie:372058","movie:378064","movie:4977","movie:568160","movie:15999"
}
# Genre fit adjustments for genuine, verified recognizable crossovers; no broad
# automatic promotion to unrelated genres. Use actual IDs from existing pool.
A="Action / Adventure"; F="Fantasy & Supernatural"; SH="Shonen"; SE="Seinen"
S="Sci-Fi"; H="Dark / Horror"; P="Psychological & Mystery"; K="Kids"; C="Comedy"
G={"tv:12971":{A:100,SH:100,F:89},"tv:60572":{K:100,A:86},
"tv:31654":{K:100},"tv:902":{K:91,F:90},"tv:3570":{F:100,K:86},
"tv:46260":{A:100,SH:100,F:93},"tv:31910":{A:100,SH:100,F:93},
"tv:30669":{A:100,F:100,SH:100},"tv:40424":{"Sports":100},
"tv:30983":{P:100,SH:100},"tv:21731":{S:100,A:95},"tv:21730":{S:100,A:95},
"tv:1095":{S:100,P:91,SE:90},"tv:54728":{K:100}}
# Explicit missing titles independently checked using IMDb -> TMDB -> external ID.
# Title/year comparison prevents injecting an incorrect result or sequel.
MISSING=[
("tt2098220","Hunter x Hunter",2011,"tv",{A:100,F:95,SH:100}),
("tt0434706","Monster",2004,"tv",{SE:100,P:100,H:82}),
("tt3358020","Parasyte -the maxim-",2014,"tv",{SE:100,H:100,S:93,A:88,P:88}),
("tt0113568","Ghost in the Shell",1995,"movie",{"Seinen Movies":100}),
("tt0156887","Perfect Blue",1997,"movie",{}),
("tt0107692","Ninja Scroll",1993,"movie",{}),
("tt0087544","Nausicaä of the Valley of the Wind",1984,"movie",{})
]
DUB={"english_dub_reported_all_mapped_parts":1.5,"english_dub_reported_some_parts":1.0,"partial_english_dub_reported":.5}
def norm(s):
    import unicodedata
    return "".join(c for c in unicodedata.normalize("NFKD",str(s).casefold()) if c.isascii() and c.isalnum())
def missing_check(d,key):
    added=[];unmatched=[];corrected=[]
    if not key:return added,unmatched,corrected
    allrows=d["series"]+d["films"]
    byimdb={r["imdb"]:r for r in allrows}
    for imdb,title,year,kind,genres in MISSING:
        if imdb in byimdb and norm(byimdb[imdb]["title"])==norm(title):continue
        f=tmdb("find/"+imdb,key,external_source="imdb_id")
        matches=(f or {}).get(kind+"_results",[])
        matches=[m for m in matches if (m.get("first_air_date") or m.get("release_date") or "")[:4]==str(year) and norm(m.get("name") or m.get("title"))==norm(title)]
        if len(matches)!=1:
            unmatched.append(title);continue
        m=tmdb(kind+"/"+str(matches[0]["id"]),key,append_to_response="external_ids")
        if not m or m.get("adult") or (m.get("external_ids") or {}).get("imdb_id")!=imdb or 16 not in [x["id"] for x in m.get("genres",[])]:
            unmatched.append(title);continue
        countries=set(m.get("origin_country") or [])|{x.get("iso_3166_1") for x in m.get("production_countries",[])}
        if "JP" not in countries:
            unmatched.append(title);continue
        ident=kind+":"+str(m["id"]);v=max(0,int(m.get("vote_count") or 0));q=(v*float(m.get("vote_average") or 0)+75*6.8)/(v+75)
        if imdb in byimdb:
            old=byimdb[imdb]
            if old["id"]!=ident:unmatched.append(title);continue
            old["title"]=m.get("title") or m.get("name");corrected.append(old["title"]);CLASSICS.add(ident);continue
        r={"id":ident,"title":m.get("name") or m.get("title"),"kind":kind,"year":year,
           "imdb":imdb,"identity_verified":True,"japanese_candidate":True,"quality":q,
           "votes":v,"popularity":m.get("popularity") or 0,"genres":[x["id"] for x in m.get("genres",[])],
           "tags":[],"source_score":None,"status":m.get("status"),"last_air_date":m.get("last_air_date"),
           "next_episode":m.get("next_episode_to_air"),"whole_series_episodes":m.get("number_of_episodes"),
           "dub_availability":"unknown","identity_method":"IMDb lookup and exact TMDB title/year/country verification"}
        if any(x["id"]==ident for x in allrows):unmatched.append(title);continue
        d["series" if kind=="tv" else "films"].append(r);allrows.append(r);byimdb[imdb]=r;CLASSICS.add(ident)
        for n,rel in genres.items():d["genre_relevance"][n][ident]=rel
        added.append(r["title"])
    return added,unmatched,corrected

def rank_score(r,day,rel=None):
    q=(r.get("quality") or 0)*10
    v=max(0,r.get("votes") or 0)
    pop=min(100,100*math.log1p(v)/math.log1p(10000))
    age=max(0,day.year-(r.get("year") or day.year))
    # Lasting reputation proxy: established audience + time and award evidence.
    # Explicit classics get a high reputation floor, independent of current buzz.
    tags=set(r.get("tags",[]))
    rep=.60*pop+.30*min(100,age/15*100)+.10*(100 if tags&{"award winning","awards","crunchyroll anime awards","newtype anime award"} else 0)
    if r["id"] in CLASSICS:rep=max(rep,98)
    terms=[(q,30),(pop,25),(rep,15)]
    if rel is not None:terms.append((rel,30))
    return sum(a*b for a,b in terms)/sum(b for _,b in terms)+DUB.get(r.get("dub_availability"),0)

def unique(ids,byid):
    seen=set();result=[]
    for i in ids:
        if i not in byid or byid[i]["imdb"] in seen:continue
        seen.add(byid[i]["imdb"]);result.append(i)
    return result

def completion(r,day):
    ep=r.get("whole_series_episodes");status=r.get("status")
    if type(ep)!=int or not 0<ep<120 or status=="Canceled":return None
    if ep>=100 and ((r.get("quality") or 0)<7.6 and r["id"] not in CLASSICS):return None
    if status=="Ended":return "ended"
    last=date_of(r.get("last_air_date"))
    if status in {"Returning Series","In Production","Pilot"} and last and (day-last).days>=730 and not r.get("next_episode"):
        return "inactive_2_years"
    return None

def tiers(ids,label,day,groups):
    monday=day-dt.timedelta(days=day.weekday())
    rng=rng_for(label,monday)
    out=[];start=0
    for end in groups:
        a=list(ids[start:end]);rng.shuffle(a);out+=a;start=end
    return out

def daily(eligible,rank,day):
    pool=sorted(set().union(*map(set,eligible.values())),key=rank)
    if len(pool)<200:raise ValueError("Not enough eligible titles")
    rng=rng_for("recognition-daily-v2",day)
    first=rng.sample(pool[:40],25)
    strong=[i for i in pool[:120] if i not in first]
    second=rng.sample(strong,55)
    selected=set(first+second)
    filtered={n:[i for i in ids if i not in selected] for n,ids in eligible.items()}
    remaining=shuffle_daily(filtered,day,120)
    result=first+second+remaining
    assert len(result)==len(set(result))==200 and set(result[:80])<=set(pool[:120])
    return result,pool

def build(d,day,key=""):
    c=d["catalogs"];before={n:list(ids) for n,ids in c.items()}
    added,unmatched,corrected=missing_check(d,key)
    rows=d["series"]+d["films"]+d.get("supplemental_series",[])
    byid={r["id"]:r for r in rows}
    series=d["series"];films=d["films"]
    def rank(i):return (-rank_score(byid[i],day),byid[i]["title"].casefold(),i)
    def ranked(ids):return unique(sorted(ids,key=rank),byid)
    for i,rs in G.items():
        if i not in byid:continue
        for n,rel in rs.items():d["genre_relevance"][n][i]=rel
    for n,rels in d["genre_relevance"].items():
        c[n]=unique(sorted((i for i,rel in rels.items() if rel>=70 and i in byid),key=lambda i:(-rank_score(byid[i],day,rels[i]),-rels[i],byid[i]["title"].casefold(),i)),byid)
    c["Anime Movies"]=ranked([r["id"] for r in films])
    for n,fn in [("Pre-2000",lambda y:y<2000),("2000–2016",lambda y:2000<=y<=2016),("2017–Present",lambda y:y>=2017)]:
        c[n]=ranked([r["id"] for r in series if r.get("year") and fn(r["year"])])
    # Top 200 base ranking, allowing established favorites with modest ratings.
    must=ranked([r["id"] for r in series if (r.get("quality") or 0)>=7.5 or (r["id"] in CLASSICS and (r.get("quality") or 0)>=6.8)])[:200]
    c["Must Watch"]=tiers(must,"must-watch-tiered",day,[50,100,150,200])
    japan=unique(d["discovery_pools"]["japan_favorites"],byid)
    c["Japan Favorites"]=japan[:]  # original domestic evidence ordering, never shuffle
    assert len(japan)==110
    complete={r["id"]:completion(r,day) for r in series}
    under=ranked([i for i,s in complete.items() if s])[:250]
    c["Under 100 Episodes"]=under # retain stable internal key / catalog slug
    # Weekly hidden gems: quality & modest popularity, not the mainstream ranking.
    must_set=set(must);kids=set(c["Kids"])
    def hidden_score(i):
        r=byid[i];v=r["votes"]
        return .85*r["quality"]*10+.15*100*(1-math.log1p(v)/math.log1p(1000))+DUB.get(r.get("dub_availability"),0)
    gems=unique(sorted((r["id"] for r in series if r["id"] not in must_set|kids and (r.get("quality") or 0)>=7.4 and 25<=(r.get("votes") or 0)<=250 and (not date_of(r.get("last_air_date")) or (day-date_of(r["last_air_date"])).days>=28)),key=lambda i:(-hidden_score(i),byid[i]["title"].casefold(),i)),byid)
    # All 30 best stay inside top 50; 20 more rotate among ranks 31–100.
    rng=rng_for("hidden-tiered",day-dt.timedelta(days=day.weekday()))
    top=gems[:30]+rng.sample(gems[30:100],min(20,len(gems[30:100])))
    rng.shuffle(top)
    other=[i for i in gems if i not in set(top)];rng.shuffle(other)
    c["Hidden Gems"]=top+other[:150-len(top)]
    eligible={}
    for n in d["shuffle_eligible"]:
        ids=c[n];f=.20 if len(ids)>=200 else .15 if len(ids)>=80 else .10
        eligible[n]=[i for i in ids[:math.floor(len(ids)*f)] if byid[i]["quality"]>=7]
    c["Daily Shuffle"],pool=daily(eligible,rank,day)
    d["shuffle_eligible"]=eligible
    d["discovery_pools"].update(daily_shuffle=eligible,must_watch=must,hidden_gems=gems,japan_favorites=japan)
    assert set(c["Must Watch"][:50])==set(must[:50])
    assert set(gems[:30])<=set(c["Hidden Gems"][:50])
    assert all(complete[i] for i in under) and len(under)==250
    assert all(len(ids)==len(set(ids)) and len({byid[i]["imdb"] for i in ids})==len(ids) for ids in c.values())
    assert len(c["Daily Shuffle"])==200 and len(c["Hidden Gems"])==150 and len(c["Must Watch"])==200 and len(c)==25
    samples=[daily(eligible,rank,day+dt.timedelta(days=j))[0] for j in range(28)]
    assert len(set(tuple(x) for x in samples))==28
    assert all(len(set(x))==200 and set(x[:80])<=set(pool[:120]) for x in samples)
    def pos(n,i,cat):return cat[n].index(i)+1 if i in cat[n] else None
    checks={"tv:12971":[A,SH,"Pre-2000","Must Watch"],"tv:60572":[K,"Pre-2000"],"tv:37854":[A,F],"tv:209867":[F],"tv:31910":[A,SH],"tv:30991":[S],"tv:13916":[P,"Must Watch"]}
    audit={"date":str(day),"series":len(series),"movies":len(films),"added_verified_classics":added,"unmatched_classics":unmatched,"corrected_titles":corrected,
        "weights":{"genre":30,"quality":30,"popularity":25,"reputation_proxy":15},
        "rank_changes":{byid[i]["title"]:{n:{"before":pos(n,i,before),"after":pos(n,i,c),"base":must.index(i)+1 if n=="Must Watch" and i in must else None} for n in ns} for i,ns in checks.items() if i in byid},
        "japan_fixed":len(japan),"completed_status":dict(collections.Counter(complete[i] for i in under)),
        "100_to_119_selected":[{"title":byid[i]["title"],"episodes":byid[i]["whole_series_episodes"]} for i in under if byid[i]["whole_series_episodes"]>=100],
        "shuffle_pool":len(pool),"shuffle_distinct_28_days":len(set().union(*map(set,samples))),
        "top_12":{n:[byid[i]["title"] for i in c[n][:12]] for n in [A,F,SH,SE,S,C,K,P,H,"Sports","Anime Movies","Pre-2000","Must Watch","Japan Favorites","Under 100 Episodes"]},
        "counts":{n:len(ids) for n,ids in c.items()}}
    d["ranking_revision"]="recognition_v2"
    d["notes"].append("Fixed genre and era rankings; reputation is age/vote/award proxy plus editorial classics. Protected discovery tiers. Japan fixed. Under 120 includes ended and inactive 2-year fallback, 100–119 only worthwhile.")
    return d,audit

if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--source",type=Path,required=True);p.add_argument("--out",type=Path,required=True);p.add_argument("--date",type=dt.date.fromisoformat);a=p.parse_args()
    day=a.date or dt.datetime.now(ZoneInfo("America/New_York")).date()
    d,audit=build(json.loads(a.source.read_text()),day,os.environ.get("TMDB_API_KEY",""))
    a.out.mkdir(parents=True,exist_ok=True)
    for name,obj in [("rebalanced-draft.json",d),("ranking-revision-audit.json",audit)]:
        (a.out/name).write_text(json.dumps(obj,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    print(json.dumps(audit,ensure_ascii=False,indent=2))
    print("PASS: fixed Japan ranking, protected discovery tiers, completed/inactive under 120, unique IDs and 28-day shuffle")
