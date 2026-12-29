"""Stage 2: create an inspectable ranking draft, not a live catalog.

Use the pinned candidate inventory. Source-only mode is an explicitly provisional
quality review; no TMDB identity, Japanese popularity or dub verification is implied.
When TMDB_API_KEY is configured, enrich candidates with title/type/ID verification,
episode totals, votes and genres. Keep ambiguous mappings out of ranked output.
"""
import argparse, collections, concurrent.futures, json, math, os, statistics, time
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import urlopen
from urllib.error import HTTPError, URLError
from build_anime_inventory import LAYOUT, TARGETS, RULES

def source_score(g):
    scores=[e["score"].get("median") for e in g["source_entries"] if isinstance(e.get("score"),dict)]
    scores=[s for s in scores if isinstance(s,(int,float)) and 0<s<=10]
    return statistics.median(scores) if scores else None

def request(path,key):
    url="https://api.themoviedb.org/3/"+path+"?"+urlencode({"api_key":key,"language":"en-US","append_to_response":"external_ids"})
    for attempt in range(5):
        try:
            with urlopen(url,timeout=25) as response:
                return json.load(response)
        except HTTPError as e:
            if e.code in (401,403):raise RuntimeError("TMDB authentication failed") from None
            if e.code==404:return None
            if e.code not in (429,500,502,503,504):raise RuntimeError("TMDB HTTP "+str(e.code)) from None
            time.sleep(max(2**attempt,min(60,int(e.headers.get("Retry-After","1"))) if e.headers.get("Retry-After","1").isdigit() else 1))
        except (URLError,TimeoutError,ValueError):
            time.sleep(2**attempt)
    raise RuntimeError("TMDB request failed after retries")

def title_year(g):
    years=[e["year"] for e in g["source_entries"] if isinstance(e.get("year"),int)]
    return min(years) if years else None

def verify(g,m):
    if not m or str(m.get("id"))!=g["tmdb_id"]:return False
    if 16 not in [x["id"] for x in m.get("genres",[])]:return False
    imdb=(m.get("external_ids") or {}).get("imdb_id") or m.get("imdb_id")
    # IMDb agreement is required when source has mappings. No guessing from conflicting titles.
    if g["imdb_candidates"] and imdb not in g["imdb_candidates"]:return False
    if not imdb:return False
    if not g["imdb_candidates"]:return False  # queue for later identity review
    return True

def enrich(g,m=None):
    s=source_score(g)
    year=title_year(g)
    tags=set(g["tags"])
    row={"id":g["tmdb_type"]+":"+g["tmdb_id"],"title":g["title_hint"],"kind":g["tmdb_type"],"year":year,
         "source_score":s,"quality":s,"popularity":None,"votes":None,"genres":[],"tags":sorted(tags),
         "imdb":g["imdb_candidates"][0] if len(g["imdb_candidates"])==1 else None,
         "identity_verified":False,"whole_series_episodes":None,"dub_availability":"unknown",
         "japanese_candidate":"japanese production" in tags and "chinese production" not in tags and "korean production" not in tags,
         "source_entries":len(g["source_entries"])}
    if m is None:return row
    if not verify(g,m):return None
    imdb=(m.get("external_ids") or {}).get("imdb_id") or m.get("imdb_id")
    votes=max(0,int(m.get("vote_count") or 0)); rating=float(m.get("vote_average") or 0)
    # Bayesian shrinkage avoids promoting low-vote outliers; unknown anime-site scores remain unknown.
    tmdb_q=(votes*rating+75*6.8)/(votes+75) if votes else None
    quality=0.55*s+0.45*tmdb_q if s is not None and tmdb_q is not None else s if tmdb_q is None else tmdb_q
    date=m.get("first_air_date") or m.get("release_date") or ""
    countries=set(m.get("origin_country") or [])|{x.get("iso_3166_1") for x in m.get("production_countries") or []}
    row.update(title=m.get("name") or m.get("title") or row["title"],imdb=imdb,identity_verified=True,
               year=int(date[:4]) if date[:4].isdigit() else year,quality=quality,popularity=max(0,float(m.get("popularity") or 0)),votes=votes,
               genres=[x["id"] for x in m.get("genres",[])],
               japanese_candidate="JP" in countries,
               whole_series_episodes=m.get("number_of_episodes") if row["kind"]=="tv" else None,
               status=m.get("status"),last_air_date=m.get("last_air_date"),next_episode=m.get("next_episode_to_air"),
               original_language=m.get("original_language"))
    return row

def relevance(r,name):
    t=set(r["tags"]);g=set(r["genres"])
    def has(*x):return bool(t.intersection(x))
    # Broad fantasy/supernatural tag alone is deliberately insufficient.
    if name=="Fantasy & Supernatural":
        if has("isekai","reincarnation into another world"):return 0
        if has("high fantasy","dark fantasy","sword and sorcery","fantasy world","mythology") and has("fantasy","supernatural"):return 100
        if has("fantasy","supernatural") and has("magic","demons","spirits","youkai","yokai","witches","monsters","ghosts") and (10765 in g or 14 in g):return 75
        return 0
    if name=="Isekai":return 100 if has("isekai","reincarnation into another world") else 0
    if name=="Sci-Fi":
        if has("sci-fi","science fiction","science-fiction","sci fi") and has("cyberpunk","mecha","space opera","space travel","time travel","dystopian","robots","artificial intelligence","futuristic"):return 100
        return 70 if has("sci-fi","science fiction","science-fiction","sci fi") and (10765 in g or 878 in g) else 0
    if name=="Action / Adventure":return 100 if has("action") and has("adventure") else 75 if has("action","adventure") else 0
    if name=="Shonen":return 100 if has("shonen","shounen") else 0
    if name in ("Seinen","Seinen Movies"):return 100 if has("seinen") else 0
    if name=="Comedy":return 100 if has("comedy") and 35 in g else 70 if has("comedy","parody","gag humor") else 0
    if name=="Dark / Horror":return 100 if has("horror","psychological horror") and has("violence","gore","survival","ghosts","monsters","body horror") else 75 if has("horror","psychological horror") else 0
    if name=="Psychological & Mystery":return 100 if has("psychological") and has("mystery","thriller") else 75 if has("psychological","mystery","thriller") else 0
    if name=="Romance":return 100 if has("romance") and has("love triangle","romantic comedy","romantic drama","relationship","couple","dating") else 70 if has("romance") else 0
    if name=="Slice of Life":return 100 if has("slice of life") and has("daily life","iyashikei","family life","school life") and not has("action","adventure") else 70 if has("slice of life","iyashikei") and not has("action","adventure") else 0
    if name=="Sports":return 100 if has("sports","sport") else 0
    if name=="Kids":return 100 if has("kids","children","kodomo") or 10762 in g else 0
    return 0

def score(r,rel=None):
    # The approved four-component formula is not claimed complete without reputation evidence.
    # In source-only mode, compare by the available quality and relevance evidence.
    if r["quality"] is None:return -1
    quality=r["quality"]*10
    pop=min(100,100*math.log1p(r["votes"])/math.log1p(10000)) if r["votes"] is not None else None
    terms=[(quality,30)]
    if rel is not None:terms.append((rel,45))
    if pop is not None:terms.append((pop,15))
    return round(sum(x*w for x,w in terms)/sum(w for _,w in terms),3)

def draft(rows):
    viable=[r for r in rows if r["quality"] is not None and r["imdb"]]
    series=[r for r in viable if r["kind"]=="tv" and r["japanese_candidate"]]
    films=[r for r in viable if r["kind"]=="movie" and r["japanese_candidate"]]
    sort=lambda rr:sorted(rr,key=lambda r:(-score(r),r["title"].casefold(),r["id"]))
    # Pool targets are ceilings for the initial review, not guarantees or quality floors.
    series=sort(series)[:2000];films=sort(films)[:400]
    catalog={n:[] for n in LAYOUT}
    catalog["Anime Movies"]=[r["id"] for r in films]
    for n in ["Pre-2000","2000–2016","2017–Present"]:
        def in_era(r):
            y=r["year"]
            return y is not None and (y<2000 if n=="Pre-2000" else 2000<=y<=2016 if n=="2000–2016" else y>=2017)
        catalog[n]=[r["id"] for r in series if in_era(r)]
    genre_names=LAYOUT[11:24]+["Seinen Movies"]
    genre_scores={}
    for n in genre_names:
        base=films if n=="Seinen Movies" else series
        selected=[(r,relevance(r,n)) for r in base if relevance(r,n)>=70]
        ranked=sorted(selected,key=lambda pair:(-score(pair[0],pair[1]),pair[0]["title"].casefold(),pair[0]["id"]))
        catalog[n]=[r["id"] for r,_ in ranked]
        genre_scores[n]={r["id"]:rel for r,rel in ranked}
    # Discovery rows are draft candidate queues, not published schedules.
    catalog["Must Watch"]=[r["id"] for r in series if r["quality"]>=7.5][:200]
    catalog["Under 100 Episodes"]=[r["id"] for r in series if r["identity_verified"] and isinstance(r["whole_series_episodes"],int) and 0<r["whole_series_episodes"]<100][:250]
    # Candidate eligibility is 20%/15%/10% according to the genre pool size.
    # Thresholds are provisional until pool counts have been reviewed.
    shuffle={}
    for n in LAYOUT[11:24]:
        ranked=catalog[n]
        fraction=.20 if len(ranked)>=200 else .15 if len(ranked)>=80 else .10
        shuffle[n]=ranked[:math.floor(len(ranked)*fraction)]
    # Japan Favorites, trending, hidden gems and adjacent remain unfilled until the needed evidence exists.
    return {"catalogs":catalog,"shuffle_eligible":shuffle,"genre_relevance":genre_scores,
            "series":series,"films":films,"deferred":["New & Trending","Daily Shuffle final sample","Japan Favorites","Hidden Gems","Anime Adjacent"],
            "notes":["Draft, no live deployment","Quality and relevance scoring incomplete; lasting reputation and dub evidence not yet available","Fantasy eligibility is conservative; manual review required","Under 100 episode count requires verified TMDB metadata; ongoing shows may eventually exceed 100","No arbitrary filler to reach targets"]}

def run(source,out):
    data=json.loads(source.read_text(encoding="utf-8"))
    groups=data["data"];key=os.environ.get("TMDB_API_KEY","")
    out.mkdir(parents=True,exist_ok=True)
    def one(g):
        if not key:return enrich(g)
        m=request(g["tmdb_type"]+"/"+g["tmdb_id"],key)
        return enrich(g,m) if m is not None else None
    if key:
        with concurrent.futures.ThreadPoolExecutor(max_workers=4) as ex:
            rows=[r for r in ex.map(one,groups) if r is not None]
    else:rows=[one(g) for g in groups]
    result=draft(rows); names={r["id"]:r["title"] for r in rows}
    audit={"mode":"verified_tmdb_draft" if key else "source_only_draft","input":len(groups),"retained_metadata":len(rows),
           "source_scored":sum(r["source_score"] is not None for r in rows),
           "series_pool":len(result["series"]),"movie_pool":len(result["films"]),
           "row_counts":{n:len(ids) for n,ids in result["catalogs"].items()},
           "top_examples":{n:[names[i] for i in ids[:10]] for n,ids in result["catalogs"].items()},
           "shuffle_unique_eligible":len(set(i for ids in result["shuffle_eligible"].values() for i in ids)),
           "deferred":result["deferred"],"notes":result["notes"],"attribution":data["attribution"]}
    for name,obj in [("ranking-draft.json",result),("ranking-audit.json",audit)]:
        (out/name).write_text(json.dumps(obj,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    print(json.dumps(audit,ensure_ascii=False,indent=2))
def self_test():
    base={"id":"tv:1","kind":"tv","title":"Fixture","year":2020,"quality":8.0,"imdb":"tt123","japanese_candidate":True,"genres":[10765],"tags":["fantasy"],"votes":100,"identity_verified":True,"whole_series_episodes":24}
    assert relevance(base,"Fantasy & Supernatural")==0
    assert relevance({**base,"tags":["fantasy","high fantasy"]},"Fantasy & Supernatural")==100
    assert relevance({**base,"tags":["fantasy","high fantasy","isekai"]},"Fantasy & Supernatural")==0
    assert relevance({**base,"tags":["sci-fi","mecha"]},"Sci-Fi")==100
    result=draft([base])
    assert result["catalogs"]["Under 100 Episodes"]==["tv:1"]
    assert len(result["catalogs"])==25
    assert not result["catalogs"]["Japan Favorites"]
    assert not result["catalogs"]["Fantasy & Supernatural"]
    print("PASS: strict genre gate, episode verification, no fabricated Japan list, 25-row draft")
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--self-test",action="store_true");p.add_argument("--source",type=Path);p.add_argument("--out",type=Path,default=Path("ranking-audit"));a=p.parse_args()
    if a.self_test:self_test()
    else:
        if a.source is None:p.error("--source required")
        run(a.source,a.out)
