"""Stage 3: refine the previously verified 2,000-series/400-film review.
No network requests, no catalog publishing. Reuse stage 2 metadata.
Editorial relevance is an estimate, not an assertion that a work has only one genre.
"""
import argparse, collections, json, math
from pathlib import Path
from rank_anime_draft import relevance as old_relevance, score

# Verified TMDB IDs from the stage-2 audit. These are editorial browsing-fit scores,
# not exclusive genre assignments. 100 = core, 85 = strong crossover,
# 70 = substantial secondary genre, 0 = omit from this particular browsing row.
A="Action / Adventure"; F="Fantasy & Supernatural"; I="Isekai"; S="Sci-Fi"
C="Comedy"; H="Dark / Horror"; P="Psychological & Mystery"; R="Romance"
L="Slice of Life"; T="Sports"; SH="Shonen"; SE="Seinen"; K="Kids"
# Review the most prominent crossovers and false positives first.
OVERRIDES={
"tv:37854":{A:100,F:98,C:78,I:0,S:0,P:0,R:0,T:0,SH:100,SE:0}, # One Piece
"tv:1429":{A:100,F:94,H:95,P:88,S:0,I:0,C:0,R:0,SH:100,SE:0},
"tv:13916":{P:100,F:78,H:85,I:0,S:0,A:0,C:0,R:0,SH:100,SE:0},
"tv:31911":{A:100,F:100,H:74,P:78,S:0,I:0,C:0,R:0,SH:100,SE:0},
"tv:65930":{A:100,F:75,S:0,T:0,C:70,I:0,R:0,SH:100,SE:0},
"tv:85937":{A:100,F:94,H:85,P:0,C:0,I:0,SH:100,SE:0},
"tv:127532":{A:100,F:95,I:0,P:0,SH:0,SE:0},
"tv:95479":{A:100,F:97,H:90,P:74,C:0,R:0,I:0,SH:100,SE:0},
"tv:209867":{A:96,F:100,L:78,C:0,P:0,I:0,SH:100,SE:0},
"tv:30984":{A:100,F:96,P:0,H:70,I:0,C:0,SH:100,SE:0},
"tv:62715":{A:100,F:88,S:72,C:72,I:0,SH:100,SE:0},
"tv:312359":{A:100,F:88,S:72,C:72,I:0,SH:100,SE:0},
"tv:12609":{A:100,F:90,S:0,C:85,I:0,SH:100,SE:0},
"tv:12971":{A:100,F:85,S:72,C:70,I:0,SH:100,SE:0},
"tv:12697":{A:100,F:85,S:76,C:70,I:0,SH:100,SE:0},
"tv:30991":{A:98,S:100,C:73,SH:0,SE:0,F:0,I:0},
"tv:114410":{A:100,F:90,H:96,P:78,C:72,R:0,I:0,SH:100,SE:0},
"tv:63926":{A:100,C:100,F:73,S:72,I:0,SH:0,SE:100},
"tv:105248":{A:96,S:100,H:75,P:80,R:78,C:0,F:0,I:0,SH:0,SE:0},
"tv:120089":{C:100,A:86,L:87,R:70,F:0,P:0,I:0,SH:100,SE:0},
"tv:86031":{S:100,A:94,C:80,F:0,I:0,R:0,SH:100,SE:0},
"tv:76121":{S:100,R:95,A:85,P:75,F:0,C:0,I:0,SH:0,SE:0},
"tv:890":{S:100,P:100,A:85,R:70,C:0,F:0,I:0,SH:0,SE:0},
"tv:62104":{F:100,A:100,I:0,R:78,C:72,L:0,SH:100,SE:0},
"tv:45790":{A:100,F:94,H:78,P:75,S:0,I:0,T:0,C:75,SH:100,SE:0},
"tv:88803":{A:100,SE:100,SH:0,F:0,C:0},
"tv:60863":{T:100,C:78,L:78,A:0,SH:100,SE:0},
"tv:94664":{I:100,F:95,A:88,R:83,SE:0,SH:0},
"tv:46260":{A:100,F:95,C:73,I:0,SH:100,SE:0},
"tv:31910":{A:100,F:95,C:73,I:0,SH:100,SE:0},
"tv:42705":{T:100,C:82,A:78,L:72,R:0,SH:100,SE:0},
"tv:67075":{C:100,A:94,F:91,I:0,L:78,P:75,SH:100,SE:0},
"tv:110070":{R:100,L:96,C:90,SH:100,SE:0},
"tv:240411":{A:96,C:90,F:93,S:84,H:80,R:85,P:0,I:0,SH:100,SE:0},
"tv:65249":{P:100,F:75,S:76,L:0,R:0,SE:100,SH:0},
"tv:65844":{I:100,C:100,F:91,A:82,R:0,SH:0,SE:0},
"tv:62110":{C:95,A:88,S:72,F:0,SH:100,SE:0},
"tv:75214":{L:85,R:73,F:0,S:0,A:0,SH:0,SE:0},
"tv:114868":{A:100,F:93,T:0,SH:0,SE:100},
"tv:82739":{R:100,P:94,F:83,L:82,C:82,SH:0,SE:0},
"tv:80564":{A:94,P:91,C:0,R:70,SH:0,SE:0},
"tv:105009":{A:95,P:78,R:0,S:72,SH:100,SE:0},
"tv:220542":{P:100,R:76,L:0,C:0,F:0,SH:0,SE:0},
"tv:61374":{H:100,F:92,A:93,P:85,S:0,SH:0,SE:100},
"tv:100049":{R:100,L:95,C:90,SH:100,SE:0},
"tv:35935":{F:100,H:97,A:96,R:72,P:82,SH:0,SE:100},
"tv:207468":{A:100,S:86,H:78,F:0,C:72,SH:100,SE:0},
"tv:73223":{A:100,F:100,C:72,SH:100,SE:0},
"tv:123249":{R:100,C:92,L:90,SH:0,SE:100},
"tv:45782":{I:100,S:91,F:90,A:94,R:88,SH:0,SE:0},
"tv:35610":{I:90,F:100,A:95,R:92,C:75,SH:100,SE:0},
"tv:45950":{F:92,C:82,A:82,R:75,SH:0,SE:0},
"tv:57706":{R:93,C:100,A:86,F:81,L:78,SH:100,SE:0},
"tv:28136":{A:100,R:74,C:70,F:0,S:0,SH:100,SE:0},
"tv:72636":{F:100,H:92,A:93,P:88,S:73,SH:0,SE:100},
"tv:82684":{I:100,F:98,A:90,C:80,SH:0,SE:0},
"tv:83100":{A:96,F:92,H:76,SH:100,SE:0},
"tv:98986":{C:96,R:94,L:92,SH:0,SE:100},
"tv:37863":{A:98,F:100,I:0,S:0,SH:100,SE:0},
"tv:83121":{C:100,R:100,L:84,P:75,SH:0,SE:100},
"tv:65942":{I:100,F:98,H:90,P:95,R:85,A:87,SH:0,SE:0},
"tv:90937":{P:92,R:91,L:72,F:0,SH:100,SE:0},
"tv:42444":{A:100,F:96,S:0,SH:100,SE:0},
"tv:68129":{T:100,R:94,L:78,C:75,SH:0,SE:0},
"tv:42573":{T:100,C:88,A:0,L:76,SH:100,SE:0},
"tv:69291":{L:100,C:100,F:84,I:78,SH:0,SE:100},
"tv:88040":{R:100,L:90,C:70,SH:0,SE:0},
"tv:95269":{F:96,P:88,H:76,R:85,C:75,L:0,SH:100,SE:0},
"tv:1063":{A:100,C:78,SH:0,SE:0},
"tv:83095":{I:100,F:97,A:90,SH:0,SE:0},
"tv:62273":{C:90,T:0,A:0,L:75,R:70,SH:100,SE:0},
"tv:60808":{I:100,F:95,C:83,S:0,T:0,SH:0,SE:0},
"tv:61663":{R:100,L:93,P:75,C:70,SH:100,SE:0},
"tv:64196":{I:100,F:98,A:90,S:0,L:0,R:0,SH:0,SE:0},
"tv:67389":{R:100,L:90,C:80,SH:0,SE:0},
"tv:31724":{S:100,P:96,A:96,I:0,F:74,R:76,SH:0,SE:0},
"tv:72305":{P:100,T:0,SH:100,SE:0},
"tv:93149":{I:0,F:90,A:94,R:75,SH:100,SE:0},
"tv:46261":{I:0,F:100,A:100,C:80,SH:100,SE:0},
"tv:131041":{T:100,P:81,A:0,L:0,SH:100,SE:0},
"tv:3570":{F:100,A:93,R:90,K:75,S:0,SH:0,SE:0},
"tv:35790":{F:100,A:85,R:85,L:80,K:75,SH:0,SE:0},
"tv:42509":{S:100,P:100,R:85,C:74,L:0,SH:0,SE:0},
"tv:112163":{I:86,H:98,P:88,A:92,SH:100,SE:0},
"tv:30669":{A:100,F:98,C:80,SH:100,SE:0},
"tv:61223":{A:96,F:93,H:85,P:78,SH:100,SE:0},
"tv:63145":{F:87,S:79,R:90,C:78,SH:0,SE:0},
"tv:80623":{T:93,A:95,SH:100,SE:0},
"tv:70637":{F:97,A:85,C:80,SH:0,SE:0},
"tv:42916":{R:100,L:94,C:96,SH:0,SE:0},
"tv:21729":{S:100,A:100,F:76,SH:0,SE:0},
"tv:42589":{H:100,P:96,F:83,L:0,C:0,R:0,SH:0,SE:0},
"tv:45783":{T:100,C:78,A:0,SH:100,SE:0},
"tv:24835":{R:100,L:94,C:85,F:75,SH:0,SE:0},
"tv:119495":{I:100,F:99,A:90,C:85,SH:0,SE:0},
"tv:67676":{C:100,F:82,L:85,SH:100,SE:0},
"tv:26867":{F:100,L:92,P:82,H:72,SH:0,SE:100},
"tv:30983":{P:100,T:0,C:76,K:74,SH:100,SE:0},
"tv:57041":{C:100,A:94,S:86,F:80,SH:100,SE:0},
"tv:43865":{S:100,P:100,A:88,H:77,F:0,SH:0,SE:0},
"tv:79166":{C:100,L:88,T:70,SH:0,SE:100},
"tv:44684":{C:100,L:100,SH:100,SE:0},
"tv:83097":{H:96,P:98,F:90,SH:100,SE:0},
"tv:67048":{L:100,C:94,SH:0,SE:0},
"tv:69500":{F:100,L:100,P:74,H:0,SH:0,SE:0},
"tv:91768":{I:100,F:96,L:86,SH:0,SE:0},
"tv:60846":{I:100,F:96,A:85,S:74,SH:0,SE:0},
"tv:26707":{F:98,R:100,A:80,SH:0,SE:0},
"tv:76075":{L:100,C:83,SH:0,SE:100},
}
def fit(r,n):
    override=OVERRIDES.get(r["id"],{})
    if n in override:return override[n]
    t=set(r["tags"]);g=set(r["genres"])
    def has(*x):return bool(t.intersection(x))
    # Broad tags, especially merged season tags, are not primary-genre evidence.
    if n==I:
        if not has("isekai","reverse isekai","reincarnation into another world"):return 0
        if has("summoned into another world","trapped in a video game","reincarnation into another world"):return 100
        if has("person in a strange world") and has("alternative world","other world","reincarnation","virtual world","parallel world"):return 95
        if has("reverse isekai") and has("other world","parallel world","alternative world"):return 80
        return 0
    if n==F:
        if not has("fantasy","supernatural","high fantasy","dark fantasy"):return 0
        # Require multiple kinds of evidence: a defining setting or supernatural
        # premise, concrete motifs, and corroboration. A stray magic or monster
        # tag in the aggregated season metadata is not enough.
        worlds={"high fantasy","epic fantasy","sword and sorcery","dark fantasy"}
        magic={"magic","sorcery","witchcraft","spellcasting","magic school","magic system","magical powers","wizard","wizards","witches","mages","magic user","magic users"}
        spirits={"demons","demon","spirits","youkai","yokai","ghosts","haunted","mythology","gods","deities","exorcism","exorcists","vampires","werewolves"}
        setting={"fantasy world","alternative world","other world","medieval","magic school","magical world"}
        if t&worlds and t&magic and t&setting:return 100
        if 10765 in g and has("urban fantasy","contemporary fantasy","supernatural drama"):
            if (len(t&spirits)>=2 or (t&magic and t&spirits)):return 85
        return 0
    if n==S:
        if not has("sci-fi","science fiction","science-fiction","sci fi","mecha"):return 0
        if has("cyberpunk","space opera","space travel","mecha","artificial intelligence","time travel","dystopian") and (10765 in g or 878 in g):return 96
        if (10765 in g or 878 in g) and has("robots","robot","futuristic","future","space","science","technology"):return 81
        return 0
    if n==A:
        if not has("action","adventure") and 10759 not in g:return 0
        return 100 if 10759 in g and has("action","adventure") else 84 if has("action","adventure") else 70
    if n==C:
        if not has("comedy","parody","gag humor"):return 0
        if 35 in g and has("gag humor","parody","slapstick","romantic comedy"):return 96 if 10759 not in g else 86
        return 85 if 35 in g else 70 if has("parody","gag humor") else 0
    if n==R:
        if not has("romance","romantic comedy","romantic drama"):return 0
        if has("romantic comedy","romantic drama","dating","couple","love triangle","relationship"):
            return 97 if not (10759 in g or 80 in g) else 79
        return 81 if has("romance") and (18 in g or 35 in g) and 10759 not in g else 0
    if n==L:
        if not has("slice of life","iyashikei"):return 0
        if has("iyashikei","daily life","family life") and 10759 not in g and 80 not in g:return 97
        if has("school life","daily life","family life") and 10759 not in g and 9648 not in g:return 83
        return 0
    if n==H:
        if not has("horror","psychological horror"):return 0
        return 97 if has("psychological horror","body horror","splatter & gore","haunted","survival horror") else 85 if has("gore","ghosts","monsters","survival") else 74
    if n==P:
        if has("mystery") and (9648 in g or has("detective","detectives","whodunit","crime investigation")):return 98
        if has("psychological") and has("psychological drama","thriller","mind games","battle of wits","suspense"):return 94
        return 76 if has("mystery","psychological") and has("conspiracy","crime","suspense","thriller") else 0
    if n==T:
        if not has("sports","sport"):return 0
        return 100 if has("team sports","basketball","volleyball","baseball","soccer","football","tennis","boxing","cycling","swimming","figure skating","ice skating","motor racing","racing","golf","rugby","track and field","gymnastics","badminton","table tennis","martial arts tournament","sports club") else 78 if has("competition","training","tournament") and 10759 not in g else 0
    if n in (SH,SE,"Seinen Movies"):
        # A merged database can assign multiple contradictory demographics.
        sh=has("shounen","shonen");se=has("seinen")
        if sh and se:return 0
        return 100 if (sh if n==SH else se) else 0
    if n==K:return 100 if 10762 in g and has("kids","children","kodomo") else 80 if 10762 in g or has("kodomo","children's anime") else 0
    return old_relevance(r,n)

def refine(d):
    rows=d["series"]+d["films"]
    byid={r["id"]:r for r in rows}
    if len(byid)!=len(rows) or not all(r["identity_verified"] for r in rows):raise ValueError("Expected unique verified pool")
    catalogs={n:list(ids) for n,ids in d["catalogs"].items()}
    before={n:list(ids) for n,ids in catalogs.items()}
    rels={}
    for n in d["genre_relevance"]:
        base=d["films"] if n=="Seinen Movies" else d["series"]
        eligible=[(r,fit(r,n)) for r in base]
        eligible=[(r,rel) for r,rel in eligible if rel>=70]
        # Same quality and popularity weights; stronger genre fit changes ordering.
        eligible.sort(key=lambda x:(-score(x[0],x[1]),-x[1],x[0]["title"].casefold(),x[0]["id"]))
        catalogs[n]=[r["id"] for r,_ in eligible];rels[n]={r["id"]:rel for r,rel in eligible}
    shuffle={}
    for n in d["shuffle_eligible"]:
        ids=catalogs[n]
        fraction=.20 if len(ids)>=200 else .15 if len(ids)>=80 else .10
        shuffle[n]=ids[:math.floor(len(ids)*fraction)]
    result={**d,"catalogs":catalogs,"genre_relevance":rels,"shuffle_eligible":shuffle,
            "notes":d["notes"]+["Refined genre relevance with strict corroboration and editorial crossovers. Demographic conflicts withheld unless manually reviewed. No deployment."]}
    def position(n,i,lists):return lists[n].index(i)+1 if i in lists[n] else None
    audit={"pool_series":len(d["series"]),"pool_movies":len(d["films"]),"editorial_overrides":len(OVERRIDES),
           "row_counts":{n:{"before":len(before[n]),"after":len(ids)} for n,ids in catalogs.items()},
           "top_10":{n:[byid[i]["title"] for i in catalogs[n][:10]] for n in rels},
           "crossovers":{byid[i]["title"]:{n:{"before":position(n,i,before),"after":position(n,i,catalogs),"fit":fit(byid[i],n)} for n in ns} for i,ns in {
               "tv:37854":[A,F,C],"tv:209867":[A,F],"tv:1429":[A,F,H,P],"tv:62715":[A,F,S],
               "tv:30991":[A,S],"tv:42509":[S,P],"tv:65942":[I,F,P],"tv:60863":[T,C,L],
               "tv:67075":[I,C,A,F],"tv:62104":[I,F,A],"tv:65930":[A,T]}.items() if i in byid},
           "shuffle_unique_eligible":len(set(i for ids in shuffle.values() for i in ids)),
           "deferred":d["deferred"]}
    return result,audit

def main():
    p=argparse.ArgumentParser();p.add_argument("--source",type=Path,required=True);p.add_argument("--out",type=Path,default=Path("refined"));a=p.parse_args()
    d=json.loads(a.source.read_text());result,audit=refine(d)
    c=result["catalogs"]
    assert len(c)==25 and len(result["series"])==2000 and len(result["films"])==400
    generic={"id":"fixture","tags":["fantasy","magic"],"genres":[10765]}
    assert fit(generic,F)==0
    assert fit({**generic,"tags":["fantasy","high fantasy","magic","fantasy world"]},F)==100
    assert fit({**generic,"tags":["supernatural","urban fantasy","magic","spirits"]},F)==85
    assert c[A].index("tv:37854")<5
    assert c[F].index("tv:37854")<20 and c[F].index("tv:209867")<10
    assert "tv:67075" not in c[I] and "tv:62104" not in c[I]
    assert "tv:65930" not in c[T] and "tv:45790" not in c[T]
    assert c[S].index("tv:30991")<c[S].index("tv:62715")
    assert "tv:65942" in c[I] and "tv:65942" in c[F]
    assert all(len(ids)==len(set(ids)) for ids in c.values())
    assert all(set(ids)<=set(c[n]) for n,ids in result["shuffle_eligible"].items())
    a.out.mkdir(parents=True,exist_ok=True)
    for name,value in [("ranking-refined.json",result),("genre-audit.json",audit)]:
        (a.out/name).write_text(json.dumps(value,ensure_ascii=False,indent=2)+"\n")
    print("PASS: preserve genuine crossover; exclude misleading Isekai and Sports tags; all 25 rows retained")
    print(json.dumps(audit,ensure_ascii=False,indent=2))
if __name__=="__main__":main()
