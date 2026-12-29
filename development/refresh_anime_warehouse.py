"""Durable Anime Warehouse TEST refresh. No profile edits, no stream resources.
Daily seasonal discovery and tiered shuffle; weekly stable pools and ranked rows.
The reviewed seed is persisted separately from transient Actions artifacts.
"""
import argparse,collections,concurrent.futures,copy,datetime as dt,gzip,hashlib,json,math,os,re
from pathlib import Path
from zoneinfo import ZoneInfo
from complete_anime_discovery import tmdb,get_trending,is_safe_tv,metadata
from build_anime_discovery import date_of,rng_for
from rebalance_anime_rankings import rank_score,completion,daily,tiers,CLASSICS
from audit_genre_fit import classify,editorial_delta

# Reviewed recognition anchors from anime-community popularity and Crunchyroll awards.
# These are editorial signals, NOT measured streaming views.
QC_REVISION=3
# Second title-level review: explicit catalog-fit corrections, persistent on every weekly rebuild.
QC_DENY={k:set(v) for k,v in json.loads("{\"Action / Adventure\":[\"tv:65733\",\"tv:57911\",\"tv:2632\",\"tv:204635\",\"tv:118541\",\"tv:40424\"],\"Dark / Horror\":[\"tv:204635\"],\"Psychological & Mystery\":[\"tv:155292\"],\"Sports\":[\"tv:43032\"],\"Slice of Life\":[\"tv:39379\",\"tv:37437\"],\"Seinen Movies\":[\"movie:1059572\",\"movie:955666\",\"movie:239530\",\"movie:214553\",\"movie:460399\",\"movie:257346\",\"movie:114478\"]}").items()}
QC_CORE=json.loads("{\"Dark / Horror\":{\"tv:203704\":100,\"tv:93241\":100,\"tv:206799\":100},\"Comedy\":{\"tv:67676\":100,\"tv:44684\":100,\"tv:45859\":100,\"tv:79166\":100,\"tv:80539\":100},\"Psychological & Mystery\":{\"tv:30981\":100,\"tv:116727\":100,\"tv:91997\":100,\"tv:117933\":100,\"tv:42951\":100},\"Sports\":{\"tv:60811\":100,\"tv:82766\":100,\"tv:25117\":100,\"tv:60761\":100},\"Fantasy & Supernatural\":{\"tv:209867\":100,\"tv:207784\":100,\"tv:196950\":100},\"Action / Adventure\":{\"tv:114410\":100,\"tv:127532\":100,\"tv:88803\":100}}")
QC_MOVIE_EXCLUDE={"movie:20722"} # short film, not a feature
def apply_quality_review(d):
    for r in d["films"]:
        if r["id"]=="movie:81" and r["imdb"]=="tt0087544":r["title"]="Nausicaä of the Valley of the Wind"
    d["films"]=[r for r in d["films"] if r["id"] not in QC_MOVIE_EXCLUDE]
    for n,rels in d["genre_relevance"].items():
        for i in QC_DENY.get(n,set())|QC_MOVIE_EXCLUDE:rels.pop(i,None)
        rels.update(QC_CORE.get(n,{}))
    # Keep an explicit genre correction even when metadata discovery adds a title again.
def qc_score(n,r):
    return 5 if r["id"] in QC_CORE.get(n,{}) else 0

FAN_ANCHORS={"solo leveling","frieren: beyond journey's end","attack on titan","death note","fullmetal alchemist: brotherhood","one piece","jujutsu kaisen","demon slayer: kimetsu no yaiba","steins;gate","cowboy bebop","vinland saga","monster","mob psycho 100","haikyu!!","spy x family","chainsaw man","cyberpunk: edgerunners","the apothecary diaries","kaguya-sama: love is war","re:zero -starting life in another world-","code geass: lelouch of the rebellion","neon genesis evangelion","naruto","naruto shippūden","bleach","dragon ball z","one-punch man","my hero academia","gintama","berserk","samurai champloo","made in abyss","violet evergarden","the disastrous life of saiki k.","psycho-pass","dr. stone","dan da dan","bocchi the rock!","mushishi","mushi-shi","great teacher onizuka"}
MUST_DEMOTE={"why the hell are you here, teacher!?","to love ru","high school dxd","dragon ball super: beerus","dragon ball gt","sailor moon crystal"}
def recognition(r):
    t=r["title"].casefold()
    if t=="hunter x hunter" and r.get("year")==2011:return 9
    if t=="solo leveling":return 12
    if t in FAN_ANCHORS:return 7
    return 0
def must_rank(r,day):
    # The protected group reflects sustained acclaim and recognition, not age alone.
    return rank_score(r,day)+recognition(r)+(min(3,max(-3,(r.get("source_score") or r.get("quality") or 7.5)-7.5)*2))
def must_eligible(r):
    t=r["title"].casefold()
    if t in MUST_DEMOTE or excluded_title(r):return False
    return quality(r)>=7.5 or (recognition(r)>0 and quality(r)>=7.0) or (r["id"] in CLASSICS and quality(r)>=6.8)
TITLE_BLOCK={"chibi maruko-chan","crayon shin-chan","sazae-san","doraemon","anpanman","shimanjiro","shimajiro"}
KEYS=set("id title kind year imdb identity_verified japanese_candidate quality votes popularity genres tags source_score status last_air_date next_episode whole_series_episodes dub_availability original_language adjacent_fit adjacent_reason identity_method source_entries".split())
BAD_TAGS={"hentai","pornography","sexually explicit","erotic animation"}
RANKED=("Anime Movies","Pre-2000","2000–2016","2017–Present")
def save(path,d):
    path.parent.mkdir(parents=True,exist_ok=True)
    raw=(json.dumps(d,ensure_ascii=False,separators=(",",":"),sort_keys=False)+"\n").encode()
    path.write_bytes(gzip.compress(raw,mtime=0))
def load(path):
    return json.loads(gzip.decompress(path.read_bytes()) if path.suffix==".gz" else path.read_bytes())
def row_trim(r):
    r={k:v for k,v in r.items() if k in KEYS}
    nxt=r.get("next_episode")
    if nxt:r["next_episode"]={"air_date":nxt.get("air_date")}
    return r
def trim(d):
    for k in ("series","films","supplemental_series","trending_metadata"):
        d[k]=[row_trim(r) for r in d.get(k,[])]
    d["deferred"]=["Japanese audience ranking remains editorial and fixed; update manually with credible evidence.","New titles without sufficient genre evidence stay in broad discovery/era rows until reviewed."]
    return d
def allrows(d):
    return {r["id"]:r for k in ("series","films","supplemental_series","trending_metadata") for r in d.get(k,[])}
def quality(r):
    return float(r.get("quality") or 0)
def update_one(r,key):
    kind,n=r["id"].split(":")
    m=tmdb(kind+"/"+n,key,append_to_response="external_ids,keywords")
    if not m:return None
    if (m.get("external_ids") or {}).get("imdb_id")!=r["imdb"]:return None
    if m.get("adult") or 16 not in [g["id"] for g in m.get("genres",[])]:return None
    k=m.get("keywords") or {}
    tags={x.get("name","").casefold() for x in k.get("results",k.get("keywords",[]))}
    if tags&BAD_TAGS:return None
    votes=max(0,int(m.get("vote_count") or 0));rating=float(m.get("vote_average") or 0)
    patch={"quality":(votes*rating+75*6.8)/(votes+75) if votes else r.get("quality"),"votes":votes,"popularity":m.get("popularity") or 0}
    if kind=="tv":
        patch.update(status=m.get("status"),whole_series_episodes=m.get("number_of_episodes"),last_air_date=m.get("last_air_date"),next_episode=m.get("next_episode_to_air"))
        if patch["whole_series_episodes"] is None:patch["whole_series_episodes"]=r.get("whole_series_episodes")
    return row_trim({**r,**patch})
def batch_metadata(d,key,day):
    # A stable rotating 120-title batch covers the 2,400-title seed every ~21 days.
    rows=sorted(d["series"]+d["films"],key=lambda r:r["id"])
    cursor=int(d.get("refresh_state",{}).get("cursor",0))%len(rows)
    batch=[rows[(cursor+i)%len(rows)] for i in range(min(120,len(rows)))]
    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as ex:
        updated=list(ex.map(lambda r:update_one(r,key),batch))
    ok={r["id"]:r for r in updated if r}
    if len(ok)<len(batch)*.75:raise RuntimeError("Metadata refresh too incomplete; retain last successful publish")
    for k in ("series","films"):
        d[k]=[ok.get(r["id"],r) for r in d[k]]
    return (cursor+len(batch))%len(rows),len(ok)
def excluded_title(r):
    title=r["title"].casefold()
    return any(title==x or title.startswith(x+":") for x in TITLE_BLOCK)
def verified_new(r,key):
    if not r.get("identity_verified") or not re.fullmatch(r"tt\d+",r.get("imdb","")):return None
    if r.get("kind")!="tv" or not r.get("japanese_candidate") or r.get("votes",0)<25 or quality(r)<7.2:return None
    if excluded_title(r):return None
    m=tmdb(r["id"].replace(":","/"),key,append_to_response="external_ids,keywords")
    if not is_safe_tv(m) or "JP" not in (m.get("origin_country") or []) or (m.get("external_ids") or {}).get("imdb_id")!=r["imdb"]:return None
    tags=sorted({k.get("name","").casefold() for k in (m.get("keywords") or {}).get("results",[]) if k.get("name")})
    return row_trim({**metadata(m,True),"tags":tags})
def add_verified(d,recent,key):
    known={r["id"] for r in d["series"]+d["films"]}
    im={r["imdb"] for r in d["series"]+d["films"]}
    added=[]
    for r in recent:
        if r["id"] in known or r["imdb"] in im:continue
        r=verified_new(r,key)
        if not r:continue
        i=r["id"];t=set(r.get("tags",[]));g=set(r["genres"]);d["series"].append(r);known.add(i);im.add(r["imdb"]);added.append(r["title"])
        # Conservative enrollment. Never guess a demographic or infer Romance
        # from a minor romantic tag. Editorial rules retain precedence.
        candidates={}
        if 10759 in g:candidates["Action / Adventure"]=90
        if t&{"shounen","shonen","shōnen"}:candidates["Shonen"]=95
        if "seinen" in t:candidates["Seinen"]=95
        if t&{"isekai","reincarnated in another world"}:candidates["Isekai"]=95
        if 10765 in g and t&{"fantasy","dark fantasy","magic","supernatural","sword and sorcery"}:candidates["Fantasy & Supernatural"]=85
        if 10762 in g:candidates["Kids"]=95
        for n in ("Romance","Comedy","Sci-Fi","Dark / Horror","Psychological & Mystery","Slice of Life","Sports"):
            fit=classify(r,n,0)
            if fit>=90:candidates[n]=fit
        for n,fit in candidates.items():d["genre_relevance"][n][i]=fit
    return added
def add_recent_movies(d,key,day):
    # Weekly Japanese animated film discovery; skip recaps/compilations and
    # weakly supported candidates. No demographic assignment without evidence.
    start=day-dt.timedelta(days=365);found={}
    for page in range(1,7):
        result=tmdb("discover/movie",key,with_origin_country="JP",with_genres="16",
            include_adult="false",sort_by="vote_count.desc",**{"primary_release_date.gte":str(start),"primary_release_date.lte":str(day),"vote_count.gte":25,"page":page})
        if not result:break
        for m in result.get("results",[]):found[m["id"]]=m
        if page>=result.get("total_pages",0):break
    known={r["id"] for r in d["series"]+d["films"]};im={r["imdb"] for r in d["series"]+d["films"]}
    added=[]
    for n in sorted(found):
        if "movie:"+str(n) in known:continue
        m=tmdb("movie/"+str(n),key,append_to_response="external_ids,keywords")
        if not m or m.get("adult") or 16 not in [g["id"] for g in m.get("genres",[])]:continue
        if "JP" not in {x.get("iso_3166_1") for x in m.get("production_countries",[])} or m.get("original_language")!="ja":continue
        imdb=(m.get("external_ids") or {}).get("imdb_id") or "";v=max(0,int(m.get("vote_count") or 0));q=(v*float(m.get("vote_average") or 0)+75*6.8)/(v+75)
        if not re.fullmatch(r"tt[0-9]+",imdb) or imdb in im or q<7.2 or v<25 or not m.get("poster_path"):continue
        tags=sorted({x.get("name","").casefold() for x in (m.get("keywords") or {}).get("keywords",[]) if x.get("name")})
        if set(tags)&(BAD_TAGS|{"recap","compilation","compilation film","recap movie","anime compilation"}):continue
        release=date_of(m.get("release_date"))
        if not release or not start<=release<=day or (m.get("runtime") or 0)<45:continue
        r={"id":"movie:"+str(n),"title":m["title"],"kind":"movie","year":release.year,"imdb":imdb,"identity_verified":True,"japanese_candidate":True,"quality":q,"votes":v,"popularity":m.get("popularity") or 0,"genres":[g["id"] for g in m["genres"]],"tags":tags,"dub_availability":"unknown"}
        d["films"].append(r);im.add(imdb);added.append(r["title"])
        if "seinen" in tags:d["genre_relevance"]["Seinen Movies"][r["id"]]=95
    return added
def unique(ids,b):
    seen=set();out=[]
    for i in ids:
        if i in b and b[i]["imdb"] not in seen:out.append(i);seen.add(b[i]["imdb"])
    return out
def rank_rows(d,day):
    apply_quality_review(d)
    b={r["id"]:r for r in d["series"]+d["films"]}
    c=d["catalogs"];p=d["discovery_pools"]
    rank=lambda i:(-rank_score(b[i],day),b[i]["title"].casefold(),i)
    for n,rels in d["genre_relevance"].items():
        ids=[i for i in rels if i in b and rels[i]>=70]
        c[n]=unique(sorted(ids,key=lambda i:(-(rels[i]>=90),-(rank_score(b[i],day,rels[i])+editorial_delta(n,i)+qc_score(n,b[i])),-rels[i],b[i]["title"].casefold(),i)),b)
    c["Anime Movies"]=unique(sorted([r["id"] for r in d["films"]],key=rank),b)
    for n,f in [("Pre-2000",lambda y:y<2000),("2000–2016",lambda y:2000<=y<=2016),("2017–Present",lambda y:y>=2017)]:
        c[n]=unique(sorted([r["id"] for r in d["series"] if r.get("year") and f(r["year"])],key=rank),b)
    c["Under 100 Episodes"]=unique(sorted([r["id"] for r in d["series"] if completion(r,day)],key=rank),b)[:250]
    must=unique(sorted([r["id"] for r in d["series"] if must_eligible(r)],key=lambda i:(-must_rank(b[i],day),b[i]["title"].casefold(),i)),b)[:200]
    solo=[r["id"] for r in d["series"] if r["title"].casefold()=="solo leveling"]
    assert len(solo)==1 and solo[0] in must
    must.remove(solo[0]);must.insert(0,solo[0])
    p["must_watch"]=must
    blocked=set(must)|set(c["Kids"])
    def gemscore(i):
        r=b[i];v=r.get("votes") or 0
        return .85*quality(r)*10+.15*100*(1-math.log1p(v)/math.log1p(1000))
    gems=unique(sorted([r["id"] for r in d["series"] if r["id"] not in blocked and quality(r)>=7.4 and 25<=(r.get("votes") or 0)<=250 and (not date_of(r.get("last_air_date")) or (day-date_of(r["last_air_date"])).days>=28)],key=lambda i:(-gemscore(i),b[i]["title"].casefold(),i)),b)
    p["hidden_gems"]=gems
    eligible={}
    for n in d["shuffle_eligible"]:
        ids=c[n];f=.20 if len(ids)>=200 else .15 if len(ids)>=80 else .10
        eligible[n]=[i for i in ids[:math.floor(len(ids)*f)] if quality(b[i])>=7]
    p["daily_shuffle"]=eligible;d["shuffle_eligible"]=eligible
def rotate(d,day):
    b=allrows(d);c=d["catalogs"];p=d["discovery_pools"]
    # The ordering of the strong candidate pool is frozen for a week, so metadata
    # changes do not turn the weekly protected selections into daily reshuffles.
    frozen=d["refresh_state"]["shuffle_rank"]
    order={i:j for j,i in enumerate(frozen)}
    rank=lambda i:(order.get(i,len(order)),i)
    c["Daily Shuffle"],pool=daily(d["shuffle_eligible"],rank,day)
    must=p["must_watch"];gems=p["hidden_gems"]
    # Mix 50 recognition anchors with 25 other strong candidates, rather
    # than pinning the same 50 to the first 50 slots every week.
    mrng=rng_for("must-watch-mixed-v2",day-dt.timedelta(days=day.weekday()))
    mid=list(must[50:100]);mrng.shuffle(mid)
    first=list(must[:50])+mid[:25];mrng.shuffle(first)
    c["Must Watch"]=first+mid[25:]+tiers(must[100:],"must-watch-lower-v2",day,[50,100])
    rng=rng_for("hidden-tiered",day-dt.timedelta(days=day.weekday()))
    top=gems[:30]+rng.sample(gems[30:100],min(20,len(gems[30:100])))
    rng.shuffle(top)
    rest=[i for i in gems if i not in set(top)];rng.shuffle(rest)
    c["Hidden Gems"]=top+rest[:150-len(top)]
    c["Japan Favorites"]=list(p["japan_favorites"])
    # Count/air-date corrections take effect immediately; no ongoing series
    # slips into Under 120 just because the weekly ranking has not run yet.
    base=[i for i in c["Under 100 Episodes"] if completion(b[i],day)]
    if len(base)<250:
        candidates=sorted((r["id"] for r in d["series"] if completion(r,day) and r["id"] not in base),key=lambda i:(-rank_score(b[i],day),i))
        base+=candidates[:250-len(base)]
        base.sort(key=lambda i:(-rank_score(b[i],day),b[i]["title"].casefold(),i))
    c["Under 100 Episodes"]=base
    assert set(c["Daily Shuffle"][:80])<=set(pool[:120])
    assert set(must[:50])<=set(c["Must Watch"][:75])
    assert set(gems[:30])<=set(c["Hidden Gems"][:50])
def validate(d,day):
    b=allrows(d);c=d["catalogs"]
    assert len(c)==25 and all(c.values())
    for n,ids in c.items():
        assert len(ids)==len(set(ids))==len({b[i]["imdb"] for i in ids}),n
    for n,num in {"Daily Shuffle":200,"Must Watch":200,"Hidden Gems":150,"Japan Favorites":110,"Under 100 Episodes":250}.items():assert len(c[n])==num,n
    assert 0<len(c["New & Trending"])<=70
    assert all(completion(b[i],day) for i in c["Under 100 Episodes"])
    assert not {"tv:60572","tv:62104"}&set(c["Romance"])
    assert c["Japan Favorites"]==d["discovery_pools"]["japan_favorites"]
    assert "tv:37854" in c["Action / Adventure"][:100]
    assert "tv:209867" in c["Fantasy & Supernatural"][:20]
    assert all(not (set(c[n])&ids) for n,ids in QC_DENY.items())
    assert not QC_MOVIE_EXCLUDE.intersection(c["Anime Movies"])
    assert any(b[i]["title"].casefold()=="solo leveling" for i in c["Must Watch"][:75])
    assert not any(b[i]["title"].casefold() in MUST_DEMOTE for i in c["Must Watch"])
def refresh(d,day,key,offline=False):
    d=trim(d);c=d["catalogs"];state=d.setdefault("refresh_state",{})
    before={n:list(v) for n,v in c.items()};japan=list(d["discovery_pools"]["japan_favorites"])
    monday=str(day-dt.timedelta(days=day.weekday()))
    week_changed=state.get("week")!=monday
    qc_changed=state.get("qc_revision")!=QC_REVISION
    week_changed=week_changed or qc_changed
    added=[];added_movies=[];updated=0;discovered=None
    if not offline:
        if not key:raise RuntimeError("TMDB_API_KEY required")
        if state.get("metadata_day")!=str(day):
            state["cursor"],updated=batch_metadata(d,key,day);state["metadata_day"]=str(day)
        recent,discovered,eligible=get_trending(d["series"],key,day)
        recent=[row_trim(r) for r in recent if not excluded_title(r)]
        if len(recent)<10:raise RuntimeError("Seasonal discovery unusually small; preserve previous deployment")
        if week_changed:
            added=add_verified(d,recent,key)
            added_movies=add_recent_movies(d,key,day)
        known={r["id"] for r in d["series"]+d["films"]}
        adj=set(c["Anime Adjacent"])
        d["supplemental_series"]=[r for r in d["supplemental_series"] if r["id"] in adj]
        d["trending_metadata"]=recent
        c["New & Trending"]=[r["id"] for r in recent]
    if week_changed:
        # First bootstrap retains exact reviewed fixed rows, unless newly
        # verified additions need enrollment. Subsequent weeks re-rank.
        if state.get("week") or added or added_movies:rank_rows(d,day)
        b=allrows(d)
        pool=set().union(*map(set,d["shuffle_eligible"].values()))
        state["shuffle_rank"]=sorted(pool,key=lambda i:(-rank_score(b[i],day),b[i]["title"].casefold(),i))
        state["week"]=monday
        state["qc_revision"]=QC_REVISION
    rotate(d,day)
    assert c["Japan Favorites"]==japan
    if not week_changed:
        assert all(c[n]==before[n] for n in c if n not in {"New & Trending","Daily Shuffle","Under 100 Episodes"}), "Non-daily row changed within week"
    validate(d,day);state["last_refresh"]=str(day)
    audit={"date":str(day),"weekly_rebuild":week_changed,"metadata_updated":updated,"new_verified_series":added,"new_verified_movies":added_movies,"seasonal_candidates":discovered,"counts":{n:len(v) for n,v in c.items()},"master":{"series":len(d["series"]),"films":len(d["films"])},"offline":offline,"japan_fixed":110}
    return d,audit
def main():
    p=argparse.ArgumentParser();p.add_argument("--source",type=Path,required=True);p.add_argument("--state",type=Path,required=True);p.add_argument("--out",type=Path,required=True);p.add_argument("--date",type=dt.date.fromisoformat);p.add_argument("--offline",action="store_true");a=p.parse_args()
    day=a.date or dt.datetime.now(ZoneInfo("America/New_York")).date()
    d,audit=refresh(load(a.source),day,os.environ.get("TMDB_API_KEY",""),a.offline)
    a.out.mkdir(parents=True,exist_ok=True)
    (a.out/"refresh-draft.json").write_text(json.dumps(d,ensure_ascii=False,separators=(",",":"))+"\n")
    (a.out/"refresh-audit.json").write_text(json.dumps(audit,ensure_ascii=False,indent=2)+"\n")
    # Validate deterministic same-day and next-day rotation on a copy. Weekly
    # pool/genre checks run whenever a new week is built.
    trial=copy.deepcopy(d);rotate(trial,day);assert trial["catalogs"]==d["catalogs"]
    next_day=day+dt.timedelta(days=1);trial=copy.deepcopy(d);rotate(trial,next_day)
    assert trial["catalogs"]["Daily Shuffle"]!=d["catalogs"]["Daily Shuffle"]
    if next_day.weekday()!=0:assert all(trial["catalogs"][n]==d["catalogs"][n] for n in ("Must Watch","Hidden Gems","Japan Favorites"))
    b=allrows(d)
    review={n:[{"title":b[i]["title"],"id":i,"year":b[i].get("year"),"quality":b[i].get("quality"),"votes":b[i].get("votes"),"fit":d["genre_relevance"].get(n,{}).get(i)} for i in ids] for n,ids in d["catalogs"].items()}
    (a.out/"category-review.json").write_text(json.dumps(review,ensure_ascii=False,separators=(",",":"))+"\n")
    save(a.state,d)
    print(json.dumps(audit,ensure_ascii=False,indent=2))
    print("PASS: stable IDs, fixed Japan, tiered discovery, completed/inactive eligibility, deterministic rotation")
if __name__=="__main__":main()
