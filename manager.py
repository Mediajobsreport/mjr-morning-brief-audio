#!/usr/bin/env python3
import argparse, json, re
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo
from xml.sax.saxutils import escape

ROOT=Path(__file__).resolve().parent
DATA=ROOT/"data"/"stories.json"
FEED=ROOT/"feed.xml"
TZ=ZoneInfo("America/New_York")
WPM=150
INTRO="From Media Jobs Report, here is Media’s Morning Brief."
TRANSITIONS=["Next,", "Also,", "Meanwhile,", "In other news,"]
TOPIC_TRANSITIONS={
    "radio": ["Turning to radio,", "In radio news,", "From the radio side of the industry,"],
    "television": ["Turning to television,", "In television news,", "On the TV side,"],
    "podcasting": ["Turning to podcasting,", "In podcasting news,", "From the podcasting world,"],
    "streaming": ["Turning to streaming,", "In streaming news,", "From the streaming side,"],
    "advertising": ["Turning to advertising,", "In advertising news,", "On the advertising front,"],
    "jobs": ["Turning to media careers,", "In media jobs,", "On the hiring front,"],
    "promotion": ["Turning to promotions,", "In promotions,", "On the promotional side,"],
    "digital": ["Turning to digital media,", "In digital media,", "On the digital side,"],
}
TOPIC_KEYWORDS={
    "radio": ["radio","station","fm ","am ","broadcast","broadcaster","format","morning show","air personality","on-air"],
    "television": ["television"," tv ","network","affiliate","newscast","anchor","nbc","abc","cbs","fox","cw ","peacock"],
    "podcasting": ["podcast","podcasting","podcaster","iheartpodcasts"],
    "streaming": ["streaming","streamer","netflix","hulu","paramount+","disney+","max ","prime video"],
    "advertising": ["advertising","advertiser","ad sales","marketing","media buying","agency"],
    "jobs": ["hiring","job opening","jobs","career","named ","appointed","promoted","joins ","new role"],
    "promotion": ["promotion","promotional","contest","giveaway","sweepstakes"],
    "digital": ["digital media","social media","website","online","app ","platform"],
}
OUTROS=[
    "For more news, the latest jobs, media tools and more, log on to Media Jobs Report dot com.",
    "Stay connected to the media industry with more news, jobs and tools at Media Jobs Report dot com.",
    "Find the latest media news, job opportunities and industry resources at Media Jobs Report dot com.",
    "For more media headlines, jobs, tools and industry information, visit Media Jobs Report dot com.",
    "Keep up with what’s happening across radio, television, digital and more at Media Jobs Report dot com.",
    "Looking for your next opportunity or the latest industry news? Visit Media Jobs Report dot com.",
]

def load():
    if DATA.exists():
        return json.loads(DATA.read_text(encoding="utf-8"))
    return {"timezone":"America/New_York","stories":[]}

def save(d):
    DATA.parent.mkdir(parents=True,exist_ok=True)
    DATA.write_text(json.dumps(d,indent=2,ensure_ascii=False)+"\n",encoding="utf-8")

def wc(s): return len(re.findall(r"\b[\w’'-]+\b",s))
def seconds(s): return max(1,round(wc(s)/WPM*60))
def now(): return datetime.now(TZ)
def new_id(d):
    stamp=now().strftime("%Y%m%d")
    n=1
    existing={x["id"] for x in d["stories"]}
    while f"{stamp}-{n:02d}" in existing: n+=1
    return f"{stamp}-{n:02d}"

def add(d,text):
    text=" ".join(text.split())
    if not text: raise SystemExit("Story text is required.")
    t=now()
    d["stories"].append({"id":new_id(d),"date":t.strftime("%Y-%m-%d"),"created_at":t.isoformat(timespec="seconds"),"text":text,"words":wc(text),"seconds":seconds(text),"published":False})

def edit(d,sid,text):
    for x in d["stories"]:
        if x["id"]==sid:
            x["text"]=" ".join(text.split()); x["words"]=wc(x["text"]); x["seconds"]=seconds(x["text"]); return
    raise SystemExit("Story ID not found.")

def delete(d,sid):
    before=len(d["stories"]); d["stories"]=[x for x in d["stories"] if x["id"]!=sid]
    if len(d["stories"])==before: raise SystemExit("Story ID not found.")

def move(d,sid,direction):
    a=d["stories"]; i=next((i for i,x in enumerate(a) if x["id"]==sid),None)
    if i is None: raise SystemExit("Story ID not found.")
    if direction in ("top","bottom"):
        story_date=a[i].get("date")
        group=[j for j,x in enumerate(a) if x.get("date")==story_date]
        target=group[0] if direction=="top" else group[-1]
        story=a.pop(i)
        if i < target: target-=1
        a.insert(target,story)
        return
    j=i-1 if direction=="up" else i+1
    if 0<=j<len(a): a[i],a[j]=a[j],a[i]

def story_topic(text):
    haystack=" "+text.lower()+" "
    scores={}
    for topic,keywords in TOPIC_KEYWORDS.items():
        score=sum(1 for keyword in keywords if keyword in haystack)
        if score:
            scores[topic]=score
    return max(scores,key=scores.get) if scores else None

def transition_for(text, index, publish_date, topic_uses=None, generic_uses=None):
    topic=story_topic(text)
    if topic:
        choices=TOPIC_TRANSITIONS[topic]
        use_number=(topic_uses or {}).get(topic,0)
        # Rotate the starting phrase by date, then advance within that topic.
        # Once every specialized phrase for the topic has been used in this
        # episode, fall back to the generic pool instead of repeating one.
        if use_number < len(choices):
            start=int(publish_date.strftime("%Y%m%d")) % len(choices)
            return choices[(start+use_number) % len(choices)]
    use_number=(generic_uses or {}).get("generic",0)
    return TRANSITIONS[use_number % len(TRANSITIONS)]

def build_brief(selected, publish_date):
    parts=[INTRO]
    topic_uses={}
    generic_uses={"generic":0}
    for i,x in enumerate(selected):
        text=x["text"].strip()
        if i==0:
            parts.append(text)
        elif i==len(selected)-1:
            parts.append("And finally, "+text)
        else:
            topic=story_topic(text)
            parts.append(transition_for(text,i,publish_date,topic_uses,generic_uses)+" "+text)
            if topic and topic_uses.get(topic,0) < len(TOPIC_TRANSITIONS[topic]):
                topic_uses[topic]=topic_uses.get(topic,0)+1
            else:
                if topic:
                    topic_uses[topic]=topic_uses.get(topic,0)+1
                generic_uses["generic"]+=1
    # Rotate the closing line by date so each published edition gets one stable outro.
    outro_index=int(publish_date.strftime("%Y%m%d")) % len(OUTROS)
    parts.append(OUTROS[outro_index])
    return "\n\n".join(parts)

def publish(d):
    pub=now()
    today=pub.strftime("%Y-%m-%d")
    selected=[x for x in d["stories"] if x["date"]==today]
    if not selected: raise SystemExit("No stories entered for today.")
    for x in selected: x["published"]=True
    full=build_brief(selected, pub)
    guid=f"mjr-morning-brief-{today}"
    iso=pub.astimezone(ZoneInfo("UTC")).strftime("%Y-%m-%dT%H:%M:%SZ")
    xml=f'''<?xml version="1.0" encoding="UTF-8"?>\n<rss version="2.0">\n  <channel>\n    <title>Media’s Morning Brief</title>\n    <link>https://www.mediajobsreport.com/</link>\n    <description>Broadcast-ready Media Jobs Report Morning Brief audio scripts.</description>\n    <language>en-us</language>\n    <ttl>30</ttl>\n    <lastBuildDate>{iso}</lastBuildDate>\n    <item>\n      <title>Media’s Morning Brief — {pub.strftime("%B %d, %Y")}</title>\n      <guid isPermaLink="false">{guid}</guid>\n      <link>https://www.mediajobsreport.com/</link>\n      <pubDate>{iso}</pubDate>\n      <description>{escape(full)}</description>\n    </item>\n  </channel>\n</rss>\n'''
    FEED.write_text(xml,encoding="utf-8")

def rebuild(d):
    """Update segues in the published edition without republishing drafts."""
    import xml.etree.ElementTree as ET
    from email.utils import parsedate_to_datetime

    original=FEED.read_text(encoding="utf-8")
    item=ET.fromstring(original).find("./channel/item")
    if item is None:
        raise SystemExit("Published feed has no item.")
    stamp=item.findtext("pubDate") or ""
    try:
        pub=datetime.fromisoformat(stamp.replace("Z","+00:00"))
    except ValueError:
        pub=parsedate_to_datetime(stamp)
    if pub.tzinfo is None:
        raise SystemExit("Published feed date must include a timezone.")
    def same_publication(story):
        value=story.get("published_at")
        if not story.get("published") or not value:
            return False
        return datetime.fromisoformat(value.replace("Z","+00:00")).replace(microsecond=0)==pub.replace(microsecond=0)
    selected=[x for x in d["stories"] if same_publication(x)]
    if not selected:
        raise SystemExit("No stories match the published feed timestamp; feed left unchanged.")
    description=item.findtext("description") or ""
    positions=[]
    cursor=0
    for story in selected:
        text=story["text"].strip()
        position=description.find(text,cursor)
        if position<0:
            raise SystemExit("Published story text does not match; feed left unchanged.")
        positions.append((position,position+len(text)))
        cursor=position+len(text)
    # Keep the publisher's exact opening and closing messages.
    middle=build_brief(selected,pub.astimezone(TZ)).split("\n\n")[1:-1]
    updated=description[:positions[0][0]]+"\n\n".join(middle)+description[positions[-1][1]:]
    pattern=r"(<description>)(.*?)(</description>)"
    matches=list(re.finditer(pattern,original,re.S))
    if len(matches)!=2:
        raise SystemExit("Unexpected RSS description structure; feed left unchanged.")
    match=matches[1]
    replacement=escape(updated)
    FEED.write_text(original[:match.start(2)]+replacement+original[match.end(2):],encoding="utf-8")
    print(f"Rebuilt segues for {len(selected)} published stories; publication date preserved.")


def main():
    p=argparse.ArgumentParser()
    p.add_argument("action",choices=["add","edit","delete","up","down","top","bottom","publish","rebuild"])
    p.add_argument("--story",default="")
    p.add_argument("--id",default="")
    a=p.parse_args(); d=load()
    if a.action=="add": add(d,a.story)
    elif a.action=="edit": edit(d,a.id,a.story)
    elif a.action=="delete": delete(d,a.id)
    elif a.action in ("up","down","top","bottom"): move(d,a.id,a.action)
    elif a.action=="publish": publish(d)
    elif a.action=="rebuild":
        rebuild(d)
        return
    save(d)
    today=now().strftime("%Y-%m-%d")
    todays=[x for x in d["stories"] if x["date"]==today]
    print(f"{len(todays)} stories | {sum(x['words'] for x in todays)} words | about {sum(x['seconds'] for x in todays)//60}:{sum(x['seconds'] for x in todays)%60:02d}")

if __name__=="__main__": main()
