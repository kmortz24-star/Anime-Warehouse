"""Genre-first browsing audit after recognition re-ranking.
A popular title cannot outrank core genre titles merely through popularity.
Explicit reviewed crossovers remain eligible, but secondary titles rank lower.
"""
import argparse,datetime as dt,json,math
from pathlib import Path
from zoneinfo import ZoneInfo
from rebalance_anime_rankings import rank_score,daily
R="Romance";H="Dark / Horror";P="Psychological & Mystery";S="Sci-Fi";C="Comedy";L="Slice of Life";T="Sports";F="Fantasy & Supernatural";SH="Shonen";SE="Seinen";I="Isekai"
def ids(s):return {"tv:"+x for x in s.split()}
# IDs taken from the verified review. These are editorial browsing-fit decisions,
# not an assertion that every listed title has only one genre.
CORE={
R:ids("61663 24835 82739 100049 57706 83121 110070 42916 67389 85991 65676 65648 123249 88040 98986 9160 68854 84669 34742 45501 105556 62565 1043 77721 66958 46041 96316 68188 75865 62602 27167 50325 46337 207347 78457"),
H:ids("1429 61374 61459 35935 114410 42589 56998 72636 16830 34791 112163 42503 110642 19849 94404 83097 25760 36581 11279 43270 16660 75775 77702 8974 121078 117933 53052 65292 46671 94795 65945"),
P:ids("13916 890 42509 30981 65249 31724 72305 30983 1087 43865 65942 220542 61901 72517 65329 61421 1097 46671 83097 25760 36581 53052 116727 117933 49471 42589 39218 42410 82739 46195 16660 80564"),
S:ids("30991 890 76121 31724 42509 21729 61459 86031 1095 105248 43865 1087 5895 26453 21731 21730 1097 78102 8880 19253 37527 100565 11279 37419 60831"),
C:ids("63926 67075 120089 65844 57706 69291 57041 83121 42916 65676 42253 65648 98986 100049 110070 84669 34742 123249 42511 45501 67676 105556 62565 67126 1043 77721 112160 78457 27167 67048 61755 86836 62110"),
L:ids("69291 85991 42253 100049 110070 65648 42916 75214 68854 84669 98986 45501 65329 62565 67126 1043 123249 66958 83121 67048 61755 29452 26867 69500 88045 91768 65336 37527"),
T:ids("60863 42705 68129 42573 45783 40424 131041 61456 25707 77240 42912 77939 60811 31736 27845 110309 92892 80546 92835 207347 82766 25117 60761 126437 77694 22366 90451 237529 46337 61441 51557 93899 29602 154526 45532 105721 46668 30986 54728"),
F:ids("37854 31911 209867 85937 95479 30984 35610 73223 46298 35935 62104 37863 3570 35790 46261 30669 42444 65942 82684 94664 64196 83095 26867 73833 72636 112613 207784"),
I:ids("45782 65844 35610 31654 9302 94664 65942 83095 60808 64196 82684 35753 86034 111819 69346 119495 45997 34158 93256 60846 213402 8779 85844 91801 80563 91768 113808 63663 118821 8991 76122")}
SECOND={
R:ids("35610 76121 45782 3570 35790 42509 68129 46195 90937 65942 94664 105248 61339 63145 39434 240411"),
H:ids("85937 95479 13916 65942 30981 39218 61223 82591 62255 117465 105248 240411 43865 83100 36250 12577 207468 61398 62327 60831"),
P:ids("1429 31911 61374 61459 35935 72636 105248 114410 1095 90937 36250 76121 50712 203737 17149 97860 65931 45845 95269"),
S:ids("45782 31654 9302 62715 12697 12971 61709 65733 57911 62110 57041 42511 46004 65249 66958 23022 98034 240411 207468 8779 34158"),
C:ids("37854 12609 62715 42705 3570 30991 60863 45790 35610 24835 46195 1063 46261 30669 45950 42573 86031 62273 42509 5895 82739 240411"),
L:ids("61663 24835 60863 120089 35790 42705 39434 46195 67075 42511 57706 82739 42573 73833 207347"),
T:ids("37585 90660 80623 129600 56425 88045 4335 68148 63088 43231 12501"),
F:ids("1429 31910 46260 62715 45790 13916 12609 45782 65930 12971 902 12697 67075 63926 127532 61374"),
I:ids("69291 112163 34793")}
REMOVE={
R:ids("60572 62104 1429 37854 65930 31911 85937 95479 30984 62715 12971 12609 12697 31910 46260 45790 890 72517 28136 35935 31724 21729 30983 120089 25760 203737 86836 45950 40274 31654 902 54728 9302 65733 57911 61374 60863"),
H:ids("31911 45790 30984 65930 37854 1429")-ids("1429"),
P:ids("28136 12598 95479 45790 56998 5895 83095 37863 61663 67075 69346 88061 60572 62104 65930 37854"),
S:ids("60572 88046 94404 36243 42912 92592 34109 63926 19544 12406 34742 83097"),
C:ids("65930 31910 46260 73223 62104 12697 12971 28136"),
L:ids("86836 30980 62104 60572 1429 37854 62715 65930 31910 46260 45790 61374 35935"),
T:ids("259140 78457 63576 35507 42855 65336"),
I:ids("62104 67075 127532 45790 37863 65930 60572 90677"),
SH:ids("60572 31654 9302 65733 57911 72305"),
SE:ids("1087 5895 65676 46195 45845 42942 72517 39434 36250 35753 61901 61415 82591 69346 42410 61695 92592 8974 112613 31718 116727 34121 100565 34801 50325 207784")}
# Follow-up review of the actual published top 50s. Explicit IDs were
# checked against the verified title inventory, not inferred from franchise names.
# Primary genres outrank incidental elements; retain substantial crossovers lower.
CORE[C].update(ids("79166 44684 45859 80539 12143 46153 119100 67676"))
REMOVE[C].update(ids("61663"))
SECOND[C].update(ids("45783 50712 61456 35894 30980"))
REMOVE[T].update(ids("19836 71999 60424 74096"))
SECOND[T].update(ids("79166 54728 43967"))
REMOVE[P].update(ids("131041 60811"))
CORE[P].update(ids("91997 100281 78102"))
SECOND[P].update(ids("82739 65336 26867 42511"))
CORE[S].update(ids("91997 34102 116725 62450"))
REMOVE[S].update(ids("90677 62327"))
SECOND[S].update(ids("72636 63145 21409 8991 39980 30980"))
REMOVE[L].update(ids("62273 42912 38603"))
SECOND[L].update(ids("203737 91801 61456 34742 1043 84669 65648 83121 42916 67389"))
CORE[L].update(ids("69500 53787 66875 76075 67048 44684 45213 66077 66990 84660 45856 119100 45859 12143 46153 74185 67676 42821"))
# Stronger distinction from romance-driven school stories. A small bounded
# editorial preference for canonical examples of the genre.
SLICE_ANCHORS=ids("69500 53787 66875 76075 67048 44684 45213 66077 66990 84660 45856 119100 45859 12143 46153 74185 42253 65336")
FANTASY_ANCHORS={"tv:209867":9,"tv:207784":5,"tv:112613":4,"tv:73833":4}
for n,secondary in SECOND.items():
    CORE.get(n,set()).difference_update(secondary)
for n,removed in REMOVE.items():
    CORE.get(n,set()).difference_update(removed)
    SECOND.get(n,set()).difference_update(removed)
def editorial_delta(n,i):
    if n==L and i in SLICE_ANCHORS:return 8
    if n==F:return FANTASY_ANCHORS.get(i,0)
    return 0

def classify(r,n,rel):
    i=r["id"];t=set(r.get("tags",[]));g=set(r.get("genres",[]))
    if i in REMOVE.get(n,set()):return 0
    if i in CORE.get(n,set()):return 100
    if i in SECOND.get(n,set()):return 76
    has=lambda *x:bool(t.intersection(x))
    battle=10759 in g or 80 in g
    if n==R:
        # Romance tags on long-running adventure series often refer to one subplot.
        # Require relationship-specific framing; never treat a single love triangle as enough.
        if 10762 in g:return 0
        if battle or has("horror","psychological horror"):return 0
        if has("romantic comedy","romantic drama","romance drama") and has("romance","love triangle","love polygon","unrequited love","dating","couple","relationship"):return 92
        if has("romance") and len(t&{"love triangle","love polygon","unrequited love","dating","couple","relationship","first love","marriage","slow when it comes to love"})>=2 and (18 in g or 35 in g or 10749 in g):return 82
        return 0
    if n==H:
        if not has("horror","psychological horror"):return 0
        if has("psychological horror","body horror","cosmic horror","splatter & gore","survival horror","haunted") and has("gore","suspense","survival","ghosts","vampires","demons","body horror","cosmic horror"):return 92
        return 76 if has("gore","ghosts","monsters","survival","vampires") else 0
    if n==P:
        if has("psychological","psychological drama") and has("mind games","battle of wits","suspense","psychological thriller","psychological drama") and (9648 in g or 18 in g or 80 in g):return 92
        if has("mystery") and (9648 in g or has("detective","whodunit","crime investigation")) and has("detective","suspense","thriller","crime fiction","investigation","psychological"):return 92
        if has("mystery","psychological") and has("suspense","thriller","conspiracy") and 10759 not in g:return 78
        return 0
    if n==S:
        if not has("science fiction","science-fiction","sci-fi","mecha"):return 0
        if has("mecha","real robot","piloted robot","space opera","cyberpunk","space travel","artificial intelligence","time travel","dystopian") and 10765 in g:return 92
        return 76 if 10765 in g and has("robot","robots","futuristic","space","science","technology") else 0
    if n==C:
        if not has("comedy","parody","gag humor"):return 0
        if 35 in g and has("gag humor","parody","slapstick","romantic comedy","surreal comedy","verbal comedy"):return 92 if not battle else 78
        return 78 if 35 in g else 0
    if n==L:
        if battle or 9648 in g:return 0
        if has("slice of life","iyashikei") and has("iyashikei","daily life","family life","slice of life drama"):return 92
        return 78 if has("slice of life") and has("school life") and (18 in g or 35 in g) else 0
    if n==T:
        if not has("sports","sport"):return 0
        if has("team sports","team sport","basketball","volleyball","baseball","soccer","football","tennis","boxing","cycling","swimming","figure skating","ice skating","motorsport","motor racing","golf","rugby","track and field","gymnastics","badminton","table tennis"):return 92
        return 76 if has("combat sport","combat sports","sports club","competition","tournament") else 0
    return rel
def build(d,day):
    c=d["catalogs"];before={n:list(v) for n,v in c.items()}
    b={r["id"]:r for r in d["series"]+d["films"]+d.get("supplemental_series",[])}
    by_genre=d["genre_relevance"]
    for n,relmap in by_genre.items():
        # Preserve prior verified pool eligibility; add only reviewed core candidates from the same media type.
        if n in CORE:
            for i in CORE[n]:
                if i in b and b[i]["kind"]=="tv" and i in {r["id"] for r in d["series"]}:relmap.setdefault(i,100)
        fixed={}
        for i,rel in relmap.items():
            if i not in b:continue
            fit=classify(b[i],n,rel)
            if fit>=70:fixed[i]=fit
        # Primary/strong-fit band ahead of secondary band. Within the band preserve
        # recognition, quality and relevance scoring. This is the critical fix.
        sort=lambda i:(-(fixed[i]>=90),-(rank_score(b[i],day,fixed[i])+editorial_delta(n,i)),-fixed[i],b[i]["title"].casefold(),i)
        ranked=sorted(fixed,key=sort);seen=set();c[n]=[]
        for i in ranked:
            if b[i]["imdb"] not in seen:
                seen.add(b[i]["imdb"]);c[n].append(i)
        by_genre[n]={i:fixed[i] for i in c[n]}
    eligible={}
    for n in d["shuffle_eligible"]:
        v=c[n];f=.20 if len(v)>=200 else .15 if len(v)>=80 else .10
        eligible[n]=[i for i in v[:math.floor(len(v)*f)] if b[i]["quality"]>=7]
    rank=lambda i:(-rank_score(b[i],day),b[i]["title"].casefold(),i)
    c["Daily Shuffle"],pool=daily(eligible,rank,day)
    d["shuffle_eligible"]=eligible;d["discovery_pools"]["daily_shuffle"]=eligible
    assert all(len(v)==len(set(v)) and len({b[i]["imdb"] for i in v})==len(v) for v in c.values())
    assert all(c[n] for n in c) and len(c)==25
    assert not {"tv:60572","tv:62104"}&set(c[R])
    assert "tv:37854" in c[F][:15] and "tv:209867" in c[F][:50]
    assert len(c["Daily Shuffle"])==200 and len(c["Japan Favorites"])==110
    assert "tv:61663" not in c[C]
    assert not ids("19836 71999 60424") & set(c[T])
    assert "tv:131041" not in c[P]
    assert "tv:209867" in c[F][:10]
    assert "tv:76075" in c[L][:50] and "tv:66875" in c[L][:50]
    assert all(c[n]==before[n] for n in ("Japan Favorites","Under 100 Episodes","Must Watch","Hidden Gems","New & Trending","Anime Movies","Pre-2000","2000–2016","2017–Present","Anime Adjacent"))
    def overlap(a):return len(set(a[H][:50])&set(a[P][:50]))
    audit={"genre_counts":{n:{"before":len(before[n]),"after":len(c[n])} for n in by_genre},
       "dark_psych_top50_overlap":{"before":overlap(before),"after":overlap(c)},
       "top_15":{n:[b[i]["title"] for i in c[n][:15]] for n in by_genre},
       "romance_exclusions":[b[i]["title"] for i in sorted(REMOVE[R]) if i in before[R] and i in b],
       "shuffle_pool":len(pool),"notes":"Core genres ahead of secondary; editorial decisions plus conservative tag corroboration. Not a comprehensive individual review of every title."}
    d["notes"].append(audit["notes"])
    return d,audit
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--source",type=Path,required=True);p.add_argument("--out",type=Path,required=True);a=p.parse_args()
    d,audit=build(json.loads(a.source.read_text()),dt.datetime.now(ZoneInfo("America/New_York")).date())
    a.out.mkdir(parents=True,exist_ok=True)
    for name,obj in [("genre-checked-draft.json",d),("genre-quality-audit.json",audit)]:
        (a.out/name).write_text(json.dumps(obj,ensure_ascii=False,indent=2)+"\n")
    print(json.dumps(audit,ensure_ascii=False,indent=2))
    print("PASS: genre-specific tiers, no Pokemon or Seven Deadly Sins in Romance, discovery preserved")
