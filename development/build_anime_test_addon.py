"""Build a static catalog-only Anime Warehouse test add-on.
No streams, meta replacement, profile imports, or secret-bearing output.
"""
import argparse, collections, json, re
from pathlib import Path

LAYOUT=[
("new-trending","New & Trending"),("daily-shuffle","Daily Shuffle"),("must-watch","Must Watch"),
("japan-favorites","Japan Favorites"),("hidden-gems","Hidden Gems"),("under-100-episodes","Under 100 Episodes"),
("anime-movies","Anime Movies"),("seinen-movies","Seinen Movies"),("pre-2000","Pre-2000"),
("2000-2016","2000–2016"),("2017-present","2017–Present"),("shonen","Shonen"),("seinen","Seinen"),
("action-adventure","Action / Adventure"),("fantasy-supernatural","Fantasy & Supernatural"),
("isekai","Isekai"),("sci-fi","Sci-Fi"),("comedy","Comedy"),("dark-horror","Dark / Horror"),
("psychological-mystery","Psychological & Mystery"),("romance","Romance"),("slice-of-life","Slice of Life"),
("sports","Sports"),("kids","Kids"),("anime-adjacent","Anime Adjacent")]
MOVIES={"Anime Movies","Seinen Movies"}
POSTER="https://btttr.cc/poster-a/imdb/poster-default/{id}.jpg?tag=none&rs=IM"
LOGO="https://raw.githubusercontent.com/kmortz24-star/Anime-Warehouse/main/nuvio_anime_warehouse_discovery_hub.png"
PAGE=100
GENRES={16:"Animation",10759:"Action & Adventure",28:"Action",12:"Adventure",35:"Comedy",80:"Crime",18:"Drama",10751:"Family",14:"Fantasy",36:"History",27:"Horror",10762:"Kids",10402:"Music",9648:"Mystery",10749:"Romance",878:"Science Fiction",10765:"Sci-Fi & Fantasy",53:"Thriller",10768:"War & Politics",37:"Western"}

def write(path,data):
    path.parent.mkdir(parents=True,exist_ok=True)
    path.write_text(json.dumps(data,ensure_ascii=False,separators=(",",":"))+"\n",encoding="utf-8")
def meta(r,kind):
    imdb=r["imdb"]
    if not r.get("identity_verified") or not re.fullmatch(r"tt[0-9]+",imdb or ""):raise ValueError("Unverified or invalid catalog ID")
    if r["kind"]!=("movie" if kind=="movie" else "tv"):raise ValueError("Catalog type mismatch")
    obj={"id":imdb,"type":kind,"name":r["title"],"poster":POSTER.format(id=imdb),"posterShape":"poster"}
    if r.get("year"):obj["releaseInfo"]=str(r["year"])
    genres=[GENRES[g] for g in r.get("genres",[]) if g in GENRES]
    if genres:obj["genres"]=genres
    return obj

def build(d,site):
    root=site/"test";root.mkdir(parents=True,exist_ok=True)
    byid={}
    for r in d["series"]+d["films"]+d.get("supplemental_series",[])+d.get("trending_metadata",[]):
        if r["id"] in byid and byid[r["id"]]["imdb"]!=r["imdb"]:raise ValueError("Conflicting external IDs")
        byid[r["id"]]=r
    assert list(d["catalogs"])==[n for _,n in LAYOUT],"Unexpected row layout"
    manifest={"id":"com.kevin.animewarehouse.test","version":"0.1.0","name":"Anime Warehouse TEST",
              "description":"Test-only curated anime catalogs; uses existing metadata and stream add-ons. No streams supplied. Credits: TMDB, anime-offline-database, Fribb and MyDubList.",
              "logo":LOGO,"resources":["catalog"],"types":["series","movie"],"idPrefixes":["tt"],"catalogs":[]}
    audit={}
    for slug,name in LAYOUT:
        kind="movie" if name in MOVIES else "series"
        items=[];seen=set();duplicates=[]
        for i in d["catalogs"][name]:
            row=meta(byid[i],kind)
            if row["id"] in seen:
                duplicates.append({"title":row["name"],"imdb":row["id"]});continue
            seen.add(row["id"]);items.append(row)
        if not items:raise ValueError("Empty row: "+name)
        manifest["catalogs"].append({"type":kind,"id":slug,"name":name,"extra":[{"name":"skip","isRequired":False}]})
        base=root/"catalog"/kind
        write(base/(slug+".json"),{"metas":items[:PAGE]})
        # Stremio/Nuvio compatible static pagination: standard 100-item offsets.
        # Also serve 50-item offset requests for clients that use smaller steps.
        for skip in range(0,((len(items)+99)//100+1)*100,50):
            write(base/slug/("skip="+str(skip)+".json"),{"metas":items[skip:skip+PAGE]})
        actual=json.loads((base/(slug+".json")).read_text())["metas"]
        for skip in range(PAGE,len(items),PAGE):
            actual+=json.loads((base/slug/("skip="+str(skip)+".json")).read_text())["metas"]
        assert actual==items and len({m["id"] for m in actual})==len(actual)
        audit[name]={"count":len(items),"input":len(d["catalogs"][name]),"duplicate_imdb_omitted":duplicates,
                     "first_five":[{"title":m["name"],"id":m["id"]} for m in items[:5]]}
    write(root/"manifest.json",manifest)
    assert len(manifest["catalogs"])==25 and len({c["id"] for c in manifest["catalogs"]})==25
    assert all(c["count"]>0 for c in audit.values())
    # Known series and movie IDs are checked via the verified metadata, rather
    # than fabricated custom season/episode IDs. Actual Nuvio playback is untested.
    assert any(m["id"]=="tt0388629" for m in json.loads((root/"catalog/series/action-adventure.json").read_text())["metas"])
    credits={"TMDB":"This product uses the TMDB API but is not endorsed or certified by TMDB.",
             "TMDB_url":"https://www.themoviedb.org/",
             "anime_database":"https://github.com/athanasso/anime-offline-database",
             "upstream":"https://github.com/manami-project/anime-offline-database",
             "cross_references":"https://github.com/Fribb/anime-lists",
             "database_license":"https://opendatacommons.org/licenses/odbl/1-0/",
             "dub_data":d.get("dub_attribution",{}),
             "japan_source_reports":sorted({e["url"] for es in d.get("japan_evidence",{}).values() for e in es}),
             "note":"Editorial selection and ranking; catalog data available as JSON. This is a test snapshot, not a streaming service."}
    write(root/"credits.json",credits)
    write(root/"audit.json",{"status":"generated_test_snapshot","catalogs":audit,"deferred":d.get("deferred",[]),"manifest":manifest["id"]})
    (site/".nojekyll").touch()
    (site/"index.html").write_text('<!doctype html><meta charset="utf-8"><title>Anime Warehouse</title><h1>Anime Warehouse test</h1><p><a href="test/manifest.json">Test manifest</a> · <a href="test/credits.json">Credits</a> · <a href="test/audit.json">Catalog audit</a></p><p>This product uses the TMDB API but is not endorsed or certified by TMDB.</p>',encoding="utf-8")
    print(json.dumps({"rows":len(audit),"catalog_counts":{n:r["count"] for n,r in audit.items()},"deduplication":{n:r["duplicate_imdb_omitted"] for n,r in audit.items() if r["duplicate_imdb_omitted"]},"files":sum(p.is_file() for p in site.rglob("*"))},ensure_ascii=False,indent=2))
    print("PASS: 25 nonempty rows, IMDb IDs, correct content types, pagination reconstruction, separate test manifest")
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--source",type=Path,required=True);p.add_argument("--out",type=Path,default=Path("site"));a=p.parse_args()
    build(json.loads(a.source.read_text(encoding="utf-8")),a.out)
