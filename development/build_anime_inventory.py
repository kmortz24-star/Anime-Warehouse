"""Anime Warehouse - stage 1: reproducible candidate inventory, NOT a published addon.

Source: athanasso/anime-offline-database, release 2026-52, derived from
manami-project/anime-offline-database and Fribb/anime-lists.
Database: ODbL 1.0. Preserve attribution and license for derived data.
No stream configuration, profile JSON, or live catalog is modified.
"""
import argparse, collections, hashlib, json, re, tempfile
from pathlib import Path
from urllib.parse import urlsplit

SOURCE="https://github.com/athanasso/anime-offline-database/releases/tag/2026-52"
LAYOUT=["New & Trending","Daily Shuffle","Must Watch","Japan Favorites","Hidden Gems","Under 100 Episodes","Anime Movies","Seinen Movies","Pre-2000","2000–2016","2017–Present","Shonen","Seinen","Action / Adventure","Fantasy & Supernatural","Isekai","Sci-Fi","Comedy","Dark / Horror","Psychological & Mystery","Romance","Slice of Life","Sports","Kids","Anime Adjacent"]
TARGETS={"New & Trending":70,"Daily Shuffle":200,"Must Watch":200,"Japan Favorites":100,"Hidden Gems":150,"Under 100 Episodes":250}
RULES={"series_target":2000,"movie_target":400,"weights":{"genre_relevance":45,"quality":30,"popularity":15,"lasting_reputation":10},"shuffle":{"large_pool_top_percent":20,"medium_pool_top_percent":[15,20],"small_pool_top_percent":[10,15],"unique":True,"no_filler":True},"dub":{"confirmed_english":"small boost","confirmed_sub_only_high_quality":"retain","confirmed_sub_only_lower_quality":"demote or omit","unknown":"neutral","Japan Favorites":"minimal penalty"},"fantasy":"strict primary or substantial secondary relevance, not minor magic; prioritize dedicated isekai row","episodes":"require verified whole-series count; unknown not eligible","new_trending":"include returning seasons","franchise":"one series card per verified TMDB series; standalone films only, deprioritize recap films","rotations":{"New & Trending":"daily","Daily Shuffle":"daily","Must Watch":"weekly","Japan Favorites":"weekly","Hidden Gems":"weekly","Under 100 Episodes":"ranked"}}
ADULT={"hentai","pornography","adult animation pornography","explicit sex","sexual content explicit","erotica"}
SERIES_TYPES={"TV","ONA","OVA"}
GENRE_HINTS={
"Shonen":{"shounen","shonen"},"Seinen":{"seinen"},"Seinen Movies":{"seinen"},"Action / Adventure":{"action","adventure"},"Fantasy & Supernatural":{"fantasy","supernatural","high fantasy","dark fantasy"},"Isekai":{"isekai","reincarnation into another world"},"Sci-Fi":{"sci-fi","science fiction","cyberpunk","mecha","space opera"},"Comedy":{"comedy","parody","gag humor"},"Dark / Horror":{"horror","psychological horror"},"Psychological & Mystery":{"psychological","mystery","thriller"},"Romance":{"romance"},"Slice of Life":{"slice of life","iyashikei"},"Sports":{"sports","sport"},"Kids":{"kids","children","kodomo"}}
def norm(s):
    return re.sub(r"\s+"," ",str(s).strip().casefold().replace("_"," "))
def ids(entry):
    tmdb=set(); imdb=set()
    for u in entry.get("sources") or []:
        if not isinstance(u,str):continue
        p=urlsplit(u)
        host=p.netloc.lower().removeprefix("www.")
        if host=="themoviedb.org":
            m=re.fullmatch(r"/(tv|movie)/(\d+)/?",p.path)
            if m:tmdb.add((m[1],m[2]))
        elif host=="imdb.com":
            m=re.fullmatch(r"/title/(tt\d+)/?",p.path)
            if m:imdb.add(m[1])
    return tmdb,imdb
def parse(root):
    if not isinstance(root,dict) or not isinstance(root.get("data"),list):
        raise ValueError("Unexpected source schema")
    counts=collections.Counter(); groups={}; rejects=[]
    for a in root["data"]:
        counts["source_entries"]+=1
        if not isinstance(a,dict) or not a.get("title"):
            counts["invalid"]+=1;continue
        tags={norm(t) for t in a.get("tags") or [] if isinstance(t,str)}
        if tags&ADULT:
            counts["adult_excluded"]+=1;continue
        typ=str(a.get("type","")).upper()
        if typ=="MOVIE":kind="movie"
        elif typ in SERIES_TYPES:kind="tv"
        else:
            counts["other_format"]+=1;continue
        tmdb,imdb=ids(a)
        relevant={x for x in tmdb if x[0]==kind}
        if len(relevant)!=1:
            counts["missing_or_ambiguous_tmdb"]+=1
            if len(rejects)<500:rejects.append({"title":a["title"],"type":typ,"tmdb_candidates":sorted(tmdb),"imdb_candidates":sorted(imdb)})
            continue
        k=next(iter(relevant))
        g=groups.setdefault(k,{"tmdb_type":k[0],"tmdb_id":k[1],"imdb_candidates":set(),"source_entries":[],"tags":set()})
        g["imdb_candidates"].update(imdb)
        g["tags"].update(tags)
        season=a.get("animeSeason") or {}
        g["source_entries"].append({"title":a["title"],"format":typ,"year":season.get("year"),"season":season.get("season"),"episodes":a.get("episodes"),"status":a.get("status"),"score":a.get("score"),"sources":a.get("sources") or []})
        counts["mapped_source_entries"]+=1
    result=[]
    for k,g in sorted(groups.items(),key=lambda kv:(kv[0][0],int(kv[0][1]))):
        entries=g["source_entries"]
        entries.sort(key=lambda a:(a["year"] if isinstance(a["year"],int) else 9999,a["title"]))
        g["title_hint"]=entries[0]["title"]
        g["imdb_candidates"]=sorted(g["imdb_candidates"])
        g["tags"]=sorted(g["tags"])
        g["genre_hints"]=[name for name,tagset in GENRE_HINTS.items() if set(g["tags"])&tagset and (name!="Seinen Movies" or g["tmdb_type"]=="movie")]
        # Season counts may overlap; never infer whole-series count by adding these.
        g["whole_series_episodes"]=None
        g["dub_availability"]="unknown"
        g["tmdb_identity_verified"]=False
        result.append(g)
        counts["unique_"+k[0]]+=1
    return result,dict(counts),rejects
def write(path,value):
    path.write_text(json.dumps(value,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
def build(source,out):
    raw=source.read_bytes();root=json.loads(raw)
    rows,counts,rejects=parse(root)
    if counts.get("source_entries",0)<10000 or counts.get("unique_tv",0)<500 or counts.get("unique_movie",0)<100:
        raise RuntimeError("Source inventory is unexpectedly small; review before continuing")
    out.mkdir(parents=True,exist_ok=True)
    attribution={"source":SOURCE,"upstream":"https://github.com/manami-project/anime-offline-database","mapping":"https://github.com/Fribb/anime-lists","license":"https://opendatacommons.org/licenses/odbl/1-0/","source_sha256":hashlib.sha256(raw).hexdigest(),"original_license":root.get("license"),"original_last_update":root.get("lastUpdate")}
    write(out/"candidate-inventory.json",{"attribution":attribution,"data":rows})
    hints=collections.Counter(name for g in rows for name in g["genre_hints"])
    write(out/"inventory-audit.json",{"attribution":attribution,"counts":counts,"genre_hint_counts":dict(hints),"layout":LAYOUT,"targets":TARGETS,"rules":RULES,"missing_or_ambiguous_examples":rejects,"status":"unranked candidate inventory; TMDB verification, dub research, Japanese audience evidence, franchise review and relevance scoring required"})
    print(json.dumps(counts,indent=2));print("No catalog deployment.")
def self_test():
    def entry(title,kind,tmdb,imdb,tags,year,eps):
        return {"title":title,"type":kind,"tags":tags,"episodes":eps,"animeSeason":{"year":year},"sources":[f"https://www.themoviedb.org/{tmdb}",f"https://www.imdb.com/title/{imdb}"]}
    fixtures={"data":[entry("Series", "TV","tv/1","tt1",["action"],2010,12),entry("Series 2","TV","tv/1","tt2",["fantasy"],2012,24),entry("Film","MOVIE","movie/1","tt3",["seinen"],2020,1),entry("Exclude","MOVIE","movie/2","tt4",["hentai"],2020,1),{"title":"No IDs","type":"TV","tags":[]}]}
    rows,c,rejects=parse(fixtures)
    assert len(rows)==2 and c["adult_excluded"]==1 and c["missing_or_ambiguous_tmdb"]==1
    tv=next(r for r in rows if r["tmdb_type"]=="tv")
    assert len(tv["source_entries"])==2 and tv["whole_series_episodes"] is None
    assert tv["imdb_candidates"]==["tt1","tt2"] and not tv["tmdb_identity_verified"]
    assert len(LAYOUT)==25 and len(set(LAYOUT))==25 and TARGETS["Daily Shuffle"]==200
    print("PASS: inventory grouping, format separation, adult tag filter, ambiguous IDs, episode uncertainty, 25-row layout")
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--self-test",action="store_true");p.add_argument("--source",type=Path);p.add_argument("--out",type=Path,default=Path("anime-audit"));a=p.parse_args()
    if a.self_test:self_test()
    else:
        if a.source is None:p.error("--source required")
        build(a.source,a.out)
