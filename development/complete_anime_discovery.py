"""Development-only completion of Anime Warehouse discovery.
Consumes verified Japan draft and inventory. Uses TMDB for current seasonal
discovery and exact-title verification of an editorial adjacent list.
Dub source is positive evidence only; missing entries never establish sub-only.
"""
import argparse, collections, concurrent.futures, datetime as dt, hashlib, json, math, os, re, time
from pathlib import Path
from urllib.parse import urlencode, urlsplit
from urllib.request import urlopen
from urllib.error import HTTPError, URLError
from zoneinfo import ZoneInfo
from rank_anime_draft import score
from build_anime_discovery import shuffle_daily, weekly, recent_activity, hidden_candidates

DUB_URL="https://raw.githubusercontent.com/Joelis57/MyDubList/main/dubs/counts/dubbed_english.json"
DUB_CREDIT="Dub data © MyDubList - https://mydublist.com - (CC BY 4.0); matched by MAL ID; aggregated to TMDB series; ranking boost only."
# Editorial choices: non-Japanese anime-influenced / donghua / Korean animation.
# Each entry must match the TMDB name or original name and release year.
ADJACENT=[
("Avatar: The Last Airbender",2005,100),("The Legend of Korra",2012,98),
("Arcane",2021,100),("Castlevania",2017,100),("Castlevania: Nocturne",2023,98),
("Blue Eye Samurai",2023,100),("Blood of Zeus",2020,97),("Invincible",2021,90),
("The Boondocks",2005,96),("Samurai Jack",2001,94),("Teen Titans",2003,89),
("RWBY",2013,98),("Voltron: Legendary Defender",2016,94),("The Dragon Prince",2018,86),
("Wakfu",2008,95),("Code Lyoko",2003,89),("Oban Star-Racers",2006,95),
("DOTA: Dragon's Blood",2021,98),("Dragon Age: Absolution",2022,96),
("The Legend of Vox Machina",2022,86),("The Witcher: Nightmare of the Wolf",2021,95),
("Skull Island",2023,90),("Captain Laserhawk: A Blood Dragon Remix",2023,96),
("Onimusha",2023,95),("Seis Manos",2019,98),("Trese",2021,98),
("The Hollow",2018,85),("Kipo and the Age of Wonderbeasts",2020,85),
("The Midnight Gospel",2020,70),("Huntik: Secrets & Seekers",2009,85),
("Link Click",2021,100),("Scissor Seven",2018,100),("The King's Avatar",2017,100),
("Heaven Official's Blessing",2020,98),("The Founder of Diabolism",2018,100),
("Soul Land",2018,98),("Battle Through the Heavens",2017,98),
("A Will Eternal",2020,98),("Spare Me, Great Lord!",2021,95),
("The Daily Life of the Immortal King",2020,98),("Fog Hill of Five Elements",2020,100),
("The Outcast",2016,95),("To Be Hero",2016,90),("To Be Hero X",2025,98),
("Throne of Seal",2022,95),("Swallowed Star",2020,94),
("Perfect World",2021,95),("A Record of a Mortal's Journey to Immortality",2020,97),
("Lookism",2022,98),("The God of High School",2020,90),
("Tower of God",2020,90),("Tekken: Bloodline",2022,90),
("My Adventures with Superman",2023,91),("X-Men '97",2024,84),
("Primal",2019,86),("Pantheon",2022,84),("Motorcity",2012,84),
("Rise of the Teenage Mutant Ninja Turtles",2018,90),
("The Amazing Digital Circus",2023,77),("Murder Drones",2021,80)
]
# Some anime-adjacent candidates were animated in Japan. Exclude those verified
# as JP origin, even if based on a foreign work. Movie-only candidates likewise
# stay out of this series row.
def get(url):
    for attempt in range(4):
        try:
            with urlopen(url,timeout=30) as r:return r.read()
        except HTTPError as e:
            if e.code==404:return None
            if e.code in (401,403):raise RuntimeError("Source authentication/access failed") from None
            if e.code not in (429,500,502,503,504):raise RuntimeError("Source HTTP "+str(e.code)) from None
            time.sleep(min(30,2**attempt))
        except (URLError,TimeoutError):
            time.sleep(2**attempt)
    raise RuntimeError("Source failed after retries")
def tmdb(path,key,**kw):
    query={"api_key":key,"language":"en-US",**kw}
    raw=get("https://api.themoviedb.org/3/"+path+"?"+urlencode(query))
    return json.loads(raw) if raw else None
def canonical(r):
    return re.sub(r"[^\w]+","",str(r).casefold())
def is_safe_tv(m):
    if not m or m.get("adult"):return False
    gs={g["id"] for g in m.get("genres",[])}
    kws={k.get("name","").casefold() for k in (m.get("keywords") or {}).get("results",[])}
    if kws&{"hentai","pornography","sexually explicit","erotic animation"}:return False
    return 16 in gs and bool((m.get("external_ids") or {}).get("imdb_id")) and bool(m.get("first_air_date"))
def metadata(m,jp):
    votes=max(0,int(m.get("vote_count") or 0))
    rating=float(m.get("vote_average") or 0)
    return {"id":f"tv:{m['id']}","title":m["name"],"kind":"tv","year":int(m["first_air_date"][:4]),
        "imdb":m["external_ids"]["imdb_id"],"quality":(votes*rating+75*6.8)/(votes+75) if votes else None,
        "votes":votes,"popularity":m.get("popularity") or 0,"genres":[g["id"] for g in m.get("genres",[])],
        "identity_verified":True,"identity_method":"TMDB external IMDb ID; editorial/title or recent JP metadata verification",
        "japanese_candidate":jp,"whole_series_episodes":m.get("number_of_episodes"),"status":m.get("status"),
        "last_air_date":m.get("last_air_date"),"next_episode":m.get("next_episode_to_air"),
        "original_language":m.get("original_language"),"dub_availability":"unknown",
        "poster_path":m.get("poster_path"),"overview":m.get("overview"),"tags":[]}
def adjacent_one(item,key):
    name,year,fit=item
    result=tmdb("search/tv",key,query=name,first_air_date_year=year,include_adult="false")
    if not result:return None
    candidates=[r for r in result.get("results",[]) if (r.get("first_air_date") or "")[:4]==str(year)
         and canonical(name) in {canonical(r.get("name")),canonical(r.get("original_name"))}]
    if len(candidates)!=1:return None
    m=tmdb("tv/"+str(candidates[0]["id"]),key,append_to_response="external_ids,keywords")
    if not is_safe_tv(m):return None
    countries=set(m.get("origin_country") or [])
    if not countries or "JP" in countries:return None
    row=metadata(m,False)
    if not row["quality"] or row["quality"]<6.8:return None
    row["adjacent_fit"]=fit
    row["adjacent_reason"]="Editorial non-Japanese anime-influenced animation/donghua candidate"
    return row
def get_trending(rows,key,day):
    start=day-dt.timedelta(days=84)
    found={}
    for sorting in ("popularity.desc","first_air_date.desc"):
        for page in range(1,9):
            result=tmdb("discover/tv",key,with_origin_country="JP",with_genres="16",without_genres="10762",
                include_adult="false",sort_by=sorting,**{"air_date.gte":str(start),"air_date.lte":str(day),"page":page})
            if not result:break
            for r in result.get("results",[]):found[r["id"]]=r
            if page>=result.get("total_pages",0):break
    byid={r["id"]:r for r in rows}
    def one(n):
        m=tmdb("tv/"+str(n),key,append_to_response="external_ids,keywords")
        if not is_safe_tv(m) or "JP" not in (m.get("origin_country") or []) or 10762 in [g["id"] for g in m["genres"]]:return None
        last=(m.get("last_episode_to_air") or {}).get("air_date")
        if not last:return None
        try:
            age=(day-dt.date.fromisoformat(last)).days
        except ValueError:return None
        if not 0<=age<=84:return None
        if not m.get("number_of_episodes") or not m.get("poster_path"):return None
        if m.get("original_language")!="ja":return None
        # No fabricated source IDs; supplement uses actual TMDB/IMDb mapping.
        r=metadata(m,True);r["last_air_date"]=last
        if r["id"] in byid:
            prior=byid[r["id"]]
            if r["imdb"]!=prior["imdb"]:return None
            r={**prior,**{k:r[k] for k in ("last_air_date","next_episode","status","popularity","poster_path","overview")}}
        if (r.get("votes") or 0)<3:return None
        return r
    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as ex:
        candidates=[r for r in ex.map(one,sorted(found)) if r]
    # Deduplicate IMDb identity as well as TMDB ID.
    unique={}
    for r in candidates:
        val=recent_activity(r,day)
        if val is None:continue
        imdb=r["imdb"]
        if imdb not in unique or val>unique[imdb][0]:unique[imdb]=(val,r)
    ranked=[r for _,r in sorted(unique.values(),key=lambda x:(-x[0],x[1]["title"].casefold(),x[1]["id"]))]
    return ranked[:70],len(found),len(ranked)

def dub_index(inv,data):
    positive={k for k,v in data.items() if k.isdigit() and isinstance(v,int) and v>=2}
    partial={str(x) for x in data.get("partial",[])}
    assert len(positive)>1000,"Unexpected dub dataset shape or coverage"
    index={}
    for g in inv["data"]:
        parts=[]
        for e in g["source_entries"]:
            ids=set()
            for u in e.get("sources") or []:
                p=urlsplit(u)
                if p.netloc.lower().removeprefix("www.")=="myanimelist.net":
                    match=re.match(r"/anime/(\d+)(?:/|$)",p.path)
                    if match:ids.add(match[1])
            # Conflicting season mappings are unknown.
            parts.append(next(iter(ids)) if len(ids)==1 else None)
        hits=[x for x in parts if x in positive and x not in partial]
        some_partial=any(x in partial for x in parts)
        if hits:
            status="english_dub_reported_all_mapped_parts" if all(x in positive and x not in partial for x in parts) else "english_dub_reported_some_parts"
        elif some_partial:status="partial_english_dub_reported"
        else:status="unknown"
        index[g["tmdb_type"]+":"+g["tmdb_id"]]=status
    return index
def bonus(r):
    status=r.get("dub_availability")
    return 1.5 if status=="english_dub_reported_all_mapped_parts" else 1.0 if status=="english_dub_reported_some_parts" else .5 if status=="partial_english_dub_reported" else 0
def apply(d,index,day):
    rows=d["series"]+d["films"];byid={r["id"]:r for r in rows}
    for r in rows:r["dub_availability"]=index.get(r["id"],"unknown")
    c=d["catalogs"];japan_before=list(c["Japan Favorites"])
    def rank(ids,rels=None):
        return sorted(ids,key=lambda i:(-(score(byid[i],rels[i] if rels else None)+bonus(byid[i])),byid[i]["title"].casefold(),i))
    for n in d["genre_relevance"]:c[n]=rank(c[n],d["genre_relevance"][n])
    for n in ("Anime Movies","Pre-2000","2000–2016","2017–Present"):c[n]=rank(c[n])
    must=rank([r["id"] for r in d["series"] if r["quality"] is not None and r["quality"]>=7.5])[:200]
    c["Must Watch"]=weekly(must,"must-watch",day,200)
    under=rank([r["id"] for r in d["series"] if isinstance(r["whole_series_episodes"],int) and 0<r["whole_series_episodes"]<100])[:250]
    c["Under 100 Episodes"]=under
    eligible={}
    for n in d["shuffle_eligible"]:
        ids=c[n];f=.20 if len(ids)>=200 else .15 if len(ids)>=80 else .10
        eligible[n]=[i for i in ids[:math.floor(len(ids)*f)] if byid[i]["quality"]>=7]
    c["Daily Shuffle"]=shuffle_daily(eligible,day,200)
    gems=hidden_candidates(d["series"],set(must),set(c["Kids"]),day)
    c["Hidden Gems"]=weekly(gems,"hidden-gems",day,150)
    d["shuffle_eligible"]=eligible
    d["discovery_pools"].update(daily_shuffle=eligible,must_watch=must,hidden_gems=gems)
    assert c["Japan Favorites"]==japan_before
    assert len(c["Daily Shuffle"])==200 and len(c["Must Watch"])==200 and len(c["Under 100 Episodes"])==250
    assert len(c["Hidden Gems"])==150
    return collections.Counter(r["dub_availability"] for r in rows)
def run(source,inventory,out,day):
    key=os.environ.get("TMDB_API_KEY","")
    if not key:raise RuntimeError("TMDB_API_KEY is required")
    d=json.loads(source.read_text());inv=json.loads(inventory.read_text())
    raw=get(DUB_URL)
    if raw is None:raise RuntimeError("Dub dataset unavailable")
    index=dub_index(inv,json.loads(raw))
    counts=apply(d,index,day)
    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as ex:
        adj=[r for r in ex.map(lambda item:adjacent_one(item,key),ADJACENT) if r]
    adj=sorted({r["imdb"]:r for r in adj}.values(),key=lambda r:(-(.45*r["adjacent_fit"]+.55*score(r)),r["title"].casefold()))
    recent,discovered,eligible=get_trending(d["series"],key,day)
    known={r["id"] for r in d["series"]+d["films"]}
    d["supplemental_series"]=[r for r in recent+adj if r["id"] not in known]
    # Retain fresh metadata for existing trending series.
    d["trending_metadata"]=recent
    d["catalogs"]["Anime Adjacent"]=[r["id"] for r in adj]
    d["catalogs"]["New & Trending"]=[r["id"] for r in recent]
    d["dub_attribution"]={"credit":DUB_CREDIT,"source":DUB_URL,"license":"https://creativecommons.org/licenses/by/4.0/","sha256":hashlib.sha256(raw).hexdigest(),"changes":"MAL-to-TMDB group join; positive evidence and small ranking boost, absent neutral"}
    d["deferred"]=["Explicit sub-only penalties: no authoritative negative evidence; absence stays unknown",
                   "Persistent live refresh and playback validation before deployment","Lasting reputation component and franchise/metadata quality review"]
    assert len(d["catalogs"])==25
    assert all(len(ids)==len(set(ids)) for ids in d["catalogs"].values())
    assert all(not r["japanese_candidate"] for r in adj)
    assert len(adj)>=15,"Adjacent verification too small; review exact matches"
    assert len(recent)>0
    audit={"date":str(day),"mode":"development_only","dub_counts":dict(counts),"dub_attribution":d["dub_attribution"],
           "adjacent_verified":len(adj),"adjacent_candidates":len(ADJACENT),"adjacent_titles":[r["title"] for r in adj],
           "trending_discovered":discovered,"trending_eligible":eligible,"trending_displayed":len(recent),
           "trending_outside_master":sum(r["id"] not in known for r in recent),"trending_top_15":[r["title"] for r in recent[:15]],
           "row_counts":{n:len(ids) for n,ids in d["catalogs"].items()},"deferred":d["deferred"]}
    out.mkdir(parents=True,exist_ok=True)
    for name,obj in [("complete-draft.json",d),("completion-audit.json",audit)]:
        (out/name).write_text(json.dumps(obj,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    print(json.dumps(audit,ensure_ascii=False,indent=2))
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--source",type=Path,required=True);p.add_argument("--inventory",type=Path,required=True);p.add_argument("--out",type=Path,default=Path("complete-review"));p.add_argument("--date",type=dt.date.fromisoformat);a=p.parse_args()
    run(a.source,a.inventory,a.out,a.date or dt.datetime.now(ZoneInfo("America/New_York")).date())
