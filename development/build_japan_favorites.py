"""Japan Favorites: evidence-backed editorial pool, not an official national top 100.
All title IDs below were cross-checked against the verified 2,000 series pool.
Source ranks are inputs, not comparable view counts; no worldwide rating or dub
penalty is used for eligibility. Retain attribution and separate source metrics.
"""
import argparse, collections, datetime as dt, json, math
from pathlib import Path
from zoneinfo import ZoneInfo
from build_anime_discovery import rng_for

# (label, year, metric, url, weight, [rank, verified TMDB series ID]).
# NHK is a self-selected historical vote, not a representative sample.
# ABEMA/U-NEXT represent subscribers/viewers of those particular services.
# Multiple seasons of a single series contribute only the best rank in a list.
SOURCES=[
("GEM 2026 favorite anime brands",2026,"peak monthly estimated fans, Jan–Nov","https://www.gem-standard.com/columns/2013?lang=en",1.2,[(1,220542),(2,30983),(3,209867),(4,194916),(5,95479)]),
("GEM 2026 rising brands",2026,"increase in peak monthly estimated fans","https://www.gem-standard.com/columns/2013?lang=en",.65,[(1,209867),(2,194916),(3,95479),(4,82684),(5,260463)]),
("ABEMA 2026 total plays",2026,"total plays","https://prtimes.com/main/html/rd/p/000004466.000064643.html",1.0,[(1,30983),(2,95479),(3,220542),(4,209867),(5,82684)]),
("ABEMA 2026 ages 10–19",2026,"average plays per episode by age","https://prtimes.com/main/html/rd/p/000004466.000064643.html",.65,[(1,95479),(2,209867),(3,278043),(4,203737),(5,287591)]),
("ABEMA 2026 ages 20–29",2026,"average plays per episode by age","https://prtimes.com/main/html/rd/p/000004466.000064643.html",.65,[(1,95479),(2,282946),(3,209867),(4,281161),(5,298994)]),
("ABEMA 2026 ages 30+",2026,"average plays per episode by age","https://prtimes.com/main/html/rd/p/000004466.000064643.html",.65,[(1,288589),(2,281161),(3,282946),(4,298994)]),
("ABEMA 2026 comments",2026,"average comments per episode; not viewers","https://prtimes.com/main/html/rd/p/000004466.000064643.html",.5,[(2,209867),(4,890),(5,296286)]),
("ABEMA 2025 total plays",2025,"total plays","https://prtimes.com/main/html/rd/p/000002719.000064643.html",1.0,[(1,9537),(2,220542)]),
("ABEMA 2025 episode plays",2025,"average plays per episode","https://prtimes.com/main/html/rd/p/000002719.000064643.html",.7,[(1,220542),(3,276204),(4,276253),(5,270474)]),
("U-NEXT 2026",2026,"viewers","https://www.unext.co.jp/ja/press-room/ranking2026-2026-12-14",1.0,[(1,95479),(2,194916),(3,209867),(4,82684),(5,220542),(6,312474),(7,260463),(8,94664),(10,285166)]),
("U-NEXT 2025",2025,"viewers","https://www.unext.co.jp/ja/press-room/ranking2025-2025-12-12",.9,[(1,220542),(2,207332),(3,127532),(4,240411),(5,204635),(6,281615),(7,207468),(8,274671),(9,86031),(10,274741)]),
("U-NEXT 2024",2024,"subscription viewers","https://www.unext.co.jp/ja/press-room/ranking2024-2024-12-06",.8,[(1,220542),(2,85937),(3,209867),(4,204832),(5,82684),(6,203737),(7,207468),(8,95479),(9,207784),(10,65930)]),
("U-NEXT 2023",2023,"subscription viewers","https://www.unext.co.jp/ja/press-room/ranking2023-2023-12-14",.7,[(1,95479),(2,85937),(3,203737),(4,120089),(6,37854),(7,220542),(8,209867),(9,131041),(10,119495)]),
("NHK 2017 Best Anime audience vote",2017,"historical web vote, reported by MANTANWEB","https://mantan-web.jp/article/20170503dog00m200038000c.html",1.0,[(1,39659),(3,39218),(4,53721),(7,31724),(8,35790),(10,71785),(11,57041),(12,65949),(13,27660),(14,890),(16,60843),(17,21731),(18,31654),(19,43865),(20,45782),(21,24835),(22,43967),(23,60863),(24,30983),(25,65329),(27,31911),(28,1429),(29,13339),(30,1042),(31,65931),(32,27845),(33,65383),(34,30991),(35,42509),(36,69500),(37,61415),(39,19239),(40,20111),(41,42253),(42,42511),(43,21729),(45,46195),(46,1095),(47,62564),(48,61456),(50,45845),(51,61663),(52,64492),(56,46095),(60,3570),(61,65942),(64,45857),(65,30669),(66,63463),(69,67075),(70,64375),(71,37863),(72,37854),(73,5857),(77,42942),(78,26867),(79,34163),(80,66862),(82,45783),(83,39434),(84,45952),(85,60572),(88,62327),(89,35138),(90,24710),(91,16660),(93,35610),(95,13265),(96,45790),(100,36243)]),
]
# Japanese-language recognition poll: representative entries, not asserted exact
# rank positions. Doraemon mapped to 2005 series, other remake decisions recorded.
RECOGNITION={"label":"Japanese-language national-anime recognition poll","url":"https://ranking.net/rankings/best-national-animes","metric":"recognition/reader voting, not a population sample","ids":[65733,12609,60572,57775,37854,30983]}

def build(d,day):
    byid={r["id"]:r for r in d["series"] if r["identity_verified"] and r["japanese_candidate"]}
    evidence=collections.defaultdict(list)
    for label,year,metric,url,weight,entries in SOURCES:
        assert len({n for _,n in entries})==len(entries)
        for rank,n in entries:
            i=f"tv:{n}"
            if i not in byid:continue
            evidence[i].append({"source":label,"year":year,"metric":metric,"url":url,"rank":rank,"weight":weight})
    for n in RECOGNITION["ids"]:
        i=f"tv:{n}"
        if i in byid:evidence[i].append({"source":RECOGNITION["label"],"year":2026,"metric":RECOGNITION["metric"],"url":RECOGNITION["url"],"rank":None,"weight":.6})
    def score(i):
        # Don't count repeated metrics from the same report as independent polls.
        families={}
        for e in evidence[i]:
            val=e["weight"]*(100/(1+math.log1p(e["rank"] or 20)))
            key=e["url"]
            families[key]=max(families.get(key,0),val)
        return sum(sorted(families.values(),reverse=True)[:3])
    ranked=sorted(evidence,key=lambda i:(-score(i),byid[i]["title"].casefold(),i))
    # Preserve strongest evidence in every weekly sample, rotate remaining slots.
    # No international rating or dub adjustment; unknown is neutral.
    monday=day-dt.timedelta(days=day.weekday())
    fixed=ranked[:25]; rest=ranked[25:]
    rng=rng_for("japan-favorites",monday)
    rng.shuffle(rest)
    chosen=fixed+rest[:max(0,100-len(fixed))]
    rng.shuffle(chosen)
    assert len(chosen)==len(set(chosen))==min(100,len(ranked))
    assert set(chosen)<=set(byid)
    assert all(evidence[i] for i in chosen)
    result={**d,"catalogs":{**d["catalogs"],"Japan Favorites":chosen},
            "discovery_pools":{**d["discovery_pools"],"japan_favorites":ranked},
            "japan_evidence":dict(evidence),
            "deferred":[x for x in d["deferred"] if not x.startswith("Japan Favorites:")],
            "notes":d["notes"]+["Japan Favorites: editorial composite of domestic audience and platform evidence, not a representative national top 100. No dub or worldwide-score penalty."]}
    audit={"date":str(day),"pool":len(ranked),"display":len(chosen),"historical_vote_matches":sum(any(e["year"]==2017 for e in evidence[i]) for i in ranked),"recent_evidence_matches":sum(any(e["year"]>=2023 for e in evidence[i]) for i in ranked),"source_reports":len(set(e["url"] for entries in evidence.values() for e in entries)),"top_evidence_examples":[{"title":byid[i]["title"],"source_count":len({e["url"] for e in evidence[i]})} for i in ranked[:15]],"weekly_sample":[byid[i]["title"] for i in chosen[:15]],"notes":"Composite, not official national ranking. Only verified series in current pool, excluded unmatched domestic favorites rather than guessing IDs."}
    return result,audit
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--source",type=Path,required=True);p.add_argument("--out",type=Path,default=Path("japan-review"));p.add_argument("--date",type=dt.date.fromisoformat);a=p.parse_args()
    day=a.date or dt.datetime.now(ZoneInfo("America/New_York")).date()
    d=json.loads(a.source.read_text());result,audit=build(d,day)
    assert build(d,day)[0]["catalogs"]["Japan Favorites"]==result["catalogs"]["Japan Favorites"]
    assert result["catalogs"]["Japan Favorites"]==build(d,day-dt.timedelta(days=day.weekday()))[0]["catalogs"]["Japan Favorites"]
    assert len(result["catalogs"])==25
    a.out.mkdir(parents=True,exist_ok=True)
    for name,value in [("japan-draft.json",result),("japan-audit.json",audit)]:
        (a.out/name).write_text(json.dumps(value,ensure_ascii=False,indent=2)+"\n")
    print(json.dumps(audit,ensure_ascii=False,indent=2))
