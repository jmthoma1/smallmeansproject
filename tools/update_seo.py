#!/usr/bin/env python3
"""Generate search and sharing metadata for Small Means Project's static site.

Run from anywhere: python tools/update_seo.py
Use --check to verify without editing. Legacy redirect pages are never changed.
"""
from __future__ import annotations

import argparse
import html
import json
import re
import sys
from dataclasses import dataclass, field
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import quote, urljoin, urlparse
from xml.etree import ElementTree as ET

SITE = "https://smallmeansproject.com"
ARTIST = "Small Means Project"
ARTIST_ID = SITE + "/#artist"
WEB_ID = SITE + "/#website"
START = "<!-- small-means-seo:start -->"
END = "<!-- small-means-seo:end -->"
COLLECTIONS = {
    "gold-records": ("Gold Records", "Book of Mormon inspired music"),
    "voices-of-truth": ("Voices of Truth", "General Conference inspired music"),
    "line-upon-line": ("Line upon Line", "Come, Follow Me inspired music"),
    "word-among-us": ("Word Among Us", "New Testament inspired music"),
}

def clean(value: str) -> str:
    value = html.unescape(re.sub(r"<[^>]+>", "", value))
    # Older HTML has occasional misdecoded punctuation. Correct metadata only.
    for wrong, right in {"â€”":"—", "â€“":"–", "â€™":"’", "â€œ":"“", "â€\u009d":"”", "Â·":"·", "Â ":" "}.items():
        value = value.replace(wrong, right)
    return " ".join(value.split())

def capture(source: str, pattern: str) -> str:
    found = re.search(pattern, source, flags=re.I | re.S)
    return clean(found.group(1)) if found else ""

def class_text(source: str, cls: str) -> str:
    return capture(source, rf'<(?:div|p|span)[^>]*\bclass=["\'][^"\']*\b{re.escape(cls)}\b[^"\']*["\'][^>]*>(.*?)</(?:div|p|span)>')

class Tags(HTMLParser):
    def __init__(self, source: str):
        super().__init__(convert_charrefs=True)
        self.tags: list[tuple[str, dict]] = []
        self.feed(source)

    def handle_starttag(self, tag, attrs):
        self.tags.append((tag, dict(attrs)))

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)

def canonical(path: str) -> str:
    assert path.endswith("index.html")
    return SITE + "/" + quote(path[:-10], safe="/-._~")

def absolute(src: str, page: "Page") -> str:
    # Respect the page's original base href, otherwise resolve as a browser would.
    base = next((a.get("href") for t,a in page.tags if t == "base" and a.get("href")), None)
    return urljoin(urljoin(page.url, base) if base else page.url, src)

def local_path(url: str) -> str | None:
    u = urlparse(url)
    if u.scheme != "https" or u.netloc != urlparse(SITE).netloc:
        return None
    from urllib.parse import unquote
    return unquote(u.path).lstrip("/")

def ref_id(url: str):
    return {"@id": url}

def thing(name: str, url: str | None = None):
    obj = {"@type": "Thing", "name": name}
    if url:
        obj["url"] = url
    return obj

def itemlist(items: list[dict]):
    return {"@type":"ItemList", "itemListElement":[{"@type":"ListItem", "position":n, "item":item} for n,item in enumerate(items,1)]}

def breadcrumb(parts: list[tuple[str,str]]):
    return {"@type":"BreadcrumbList", "itemListElement":[{"@type":"ListItem","position":n,"name":name,"item":url} for n,(name,url) in enumerate(parts,1)]}

@dataclass
class Page:
    path: str
    original: str
    url: str
    name: str
    kind: str
    collection: str = ""
    album: str = ""
    tags: list = field(default_factory=list)
    image: str = ""
    audio: str = ""
    reference: str = ""
    origin_url: str = ""
    talk: str = ""
    stream: str = ""
    title: str = ""
    description: str = ""
    children: list = field(default_factory=list)

    @property
    def music_id(self):
        return self.url + ("#recording" if self.kind == "song" else "#album")

def inspect(path: str, source: str) -> Page:
    name = capture(source, r"<h1\b[^>]*>(.*?)</h1>")
    tags = Tags(source).tags
    if any(t == "meta" and (a.get("http-equiv") or "").lower() == "refresh" for t,a in tags):
        raise ValueError(f"Unexpected redirect among content pages: {path}")
    if not name:
        raise ValueError(f"No h1 in {path}")
    parts = path.split("/")
    kind, collection, album = "page", "", ""
    if path == "index.html":
        kind = "home"
    elif path == "about/index.html":
        kind = "about"
    elif parts[0] == "collections":
        collection = parts[1]
        if collection not in COLLECTIONS:
            raise ValueError(f"Add the new collection to COLLECTIONS: {collection}")
        kind = "song" if len(parts) == 6 and parts[3] == "songs" else "album" if len(parts) == 4 else "collection" if len(parts) == 3 else ""
        if not kind:
            raise ValueError(f"Unexpected page path: {path}")
        if kind in ("album", "song"):
            album = "/".join(parts[:3]) + "/index.html"
    page = Page(path,source,canonical(path),name,kind,collection,album,tags)
    if kind == "song":
        subtitle = class_text(source,"subtitle").split("·")[0].strip().replace("↗","").strip()
        page.reference = subtitle.strip("() ")
        page.talk = class_text(source,"talk-title").strip("() ")
        if not page.reference:
            raise ValueError(f"No song reference for {path}")
    for tag,attrs in tags:
        href = attrs.get("href") or ""
        if tag == "a" and href.startswith("https://www.churchofjesuschrist.org/study/") and not page.origin_url:
            page.origin_url = href
        if tag == "a" and href.startswith("https://ditto.fm/") and not page.stream:
            page.stream = href
    return page

def track_source_links(album: Page) -> list[tuple[str,str]]:
    links = []
    for m in re.finditer(r'<div\s+class=["\']track-text["\'][^>]*>(.*?)</div>',album.original,re.I|re.S):
        hrefs = [a.get("href","") for t,a in Tags(m.group(1)).tags if t == "a"]
        if not hrefs:
            continue
        song_url = absolute(hrefs[0],album)
        if "/songs/" in song_url:
            original = next((x for x in hrefs[1:] if x.startswith("https://www.churchofjesuschrist.org/study/")), "")
            links.append((song_url,original))
    return links

def asset_for(page: Page, manifest: set[str], filename: str) -> str:
    candidate = page.path.rsplit("/",1)[0]+"/"+filename if "/" in page.path else filename
    return SITE+"/"+quote(candidate,safe="/-._~") if candidate in manifest else ""

def collection_name(p: Page) -> str:
    return COLLECTIONS[p.collection][0]

def album_name(p: Page) -> str:
    if p.collection == "gold-records":
        mo = re.match(r"vol-(\d+)-",p.path.split("/")[2])
        if not mo:
            raise ValueError(p.path)
        return f"Gold Records Vol. {int(mo.group(1))}: {p.name}"
    return f"{collection_name(p)}: {p.name}"

def metadata(p: Page, pages: dict[str,Page], manifest: set[str]) -> None:
    if p.kind == "home":
        p.title = "Scripture Inspired Music | Small Means Project"
        p.description = "Discover original Book of Mormon inspired music, General Conference songs, and Come, Follow Me music. Listen, read lyrics, and explore the spiritual inspirations."
        p.image = SITE+"/collections/gold-records/cover.jpg" if "collections/gold-records/cover.jpg" in manifest else ""
        return
    if p.kind == "about":
        p.title = "About Small Means Project | Scripture Inspired Music"
        p.description = "The personal story behind Small Means Project: original music inspired by scripture, musical curiosity, sacred study, and faith in Jesus Christ."
        p.image = SITE+"/collections/gold-records/cover.jpg" if "collections/gold-records/cover.jpg" in manifest else ""
        return
    if p.kind == "collection":
        name, keyword = COLLECTIONS[p.collection]
        if p.collection == "gold-records":
            count = sum(len(a.children) for a in p.children)
            p.description = f"Explore Gold Records: {count} original songs inspired by the Book of Mormon across {len(p.children)} volumes. Listen to previews, read lyrics, and discover each song's inspiration."
        else:
            p.description = f"Explore {name}, original {keyword}. Browse the albums, listen to song previews, and discover lyrics and the sacred messages behind the music."
        label = {"gold-records":"Book of Mormon Inspired Music", "voices-of-truth":"General Conference Inspired Music", "line-upon-line":"Come, Follow Me Inspired Music", "word-among-us":"New Testament Inspired Music"}[p.collection]
        p.title = f"{label} | {name} | {ARTIST}"
        return
    if p.kind == "album":
        if p.collection == "gold-records":
            p.title = f"{p.name} Songs | {album_name(p).split(':')[0]} | {ARTIST}"
            p.description = f"Explore {len(p.children)} original Book of Mormon songs inspired by {p.name}, from {album_name(p)}. Listen to previews, read lyrics, and discover the inspiration."
        elif p.collection == "voices-of-truth":
            p.title = f"{p.name} General Conference Songs | {ARTIST}"
            p.description = f"Explore {len(p.children)} songs inspired by the {p.name} General Conference of The Church of Jesus Christ of Latter-day Saints. Listen and read lyrics."
        else:
            keyword = "Come, Follow Me" if p.collection == "line-upon-line" else "New Testament"
            p.title = f"{p.name} {keyword} Music | {ARTIST}"
            p.description = f"Explore {len(p.children)} original songs inspired by {p.name} {keyword} scripture study. Listen to previews, read lyrics, and explore the scripture references."
        return
    # Song titles include the specific chapter/speaker/lesson rather than keyword lists.
    if p.kind == "song":
        album = pages[p.album]
        if p.collection == "gold-records":
            p.title = f"{p.name} | {p.reference} Song | {ARTIST}"
            p.description = f"“{p.name}” is an original Book of Mormon song inspired by {p.reference}. Listen to the preview and discover the inspiration and lyrics from Small Means Project."
        elif p.collection == "voices-of-truth":
            p.title = f"{p.name} | {album.name} General Conference Song | {ARTIST}"
            talk = f" on “{p.talk}”" if p.talk else ""
            # Keep speaker and talk title near the beginning, even in a long snippet.
            p.description = f"“{p.name}” is inspired by {p.reference}’s {album.name} General Conference message{talk}. Discover the original song, lyrics, and preview."
        else:
            keyword = "Come, Follow Me" if p.collection == "line-upon-line" else "New Testament"
            p.title = f"{p.name} | {p.reference} Song | {ARTIST}"
            p.description = f"“{p.name}” is an original {keyword} song inspired by {p.reference}. Discover the scripture references, lyrics" + (", and song preview." if p.audio else ".")
            if len(p.title) > 85:
                p.title = f"{p.name} | {keyword} Song | {ARTIST}"
        return
    p.title = f"{p.name} | {ARTIST}"
    p.description = f"{p.name} from {ARTIST}, original scripture-inspired music."

def graph(p: Page, pages: dict[str,Page]) -> dict:
    artist = {"@type":"MusicGroup","@id":ARTIST_ID,"name":ARTIST,"url":SITE+"/"}
    website = {"@type":"WebSite","@id":WEB_ID,"name":ARTIST,"url":SITE+"/","publisher":ref_id(ARTIST_ID)}
    nodes = [website,artist]
    webpage = {"@type":"CollectionPage" if p.kind=="collection" else "AboutPage" if p.kind=="about" else "WebPage",
               "@id":p.url+"#webpage","url":p.url,"name":p.title,"description":p.description,
               "isPartOf":ref_id(WEB_ID),"inLanguage":"en"}
    if p.image:
        webpage["primaryImageOfPage"]={"@type":"ImageObject","contentUrl":p.image}
    if p.kind == "home":
        webpage["mainEntity"]=ref_id(ARTIST_ID)
        webpage["hasPart"]=[{"@type":"CollectionPage","url":c.url,"name":collection_name(c)} for c in p.children]
    elif p.kind == "about":
        webpage["about"]=ref_id(ARTIST_ID)
    elif p.kind == "collection":
        webpage["mainEntity"]=itemlist([{"@type":"MusicAlbum","@id":a.music_id,"url":a.url,"name":album_name(a)} for a in p.children])
    elif p.kind == "album":
        album={"@type":"MusicAlbum","@id":p.music_id,"url":p.url,"name":album_name(p),"description":p.description,
               "byArtist":ref_id(ARTIST_ID),"numTracks":len(p.children),
               "track":itemlist([{"@type":"MusicRecording","@id":s.music_id,"name":s.name,"url":s.url} for s in p.children])}
        if p.image: album["image"]=p.image
        if p.stream: album["sameAs"]=p.stream
        webpage["mainEntity"]=ref_id(p.music_id)
        nodes.append(album)
    elif p.kind == "song":
        a=pages[p.album]
        name = p.reference + (f": {p.talk}" if p.talk else "")
        recording={"@type":"MusicRecording","@id":p.music_id,"url":p.url,"name":p.name,
                   "description":p.description,"byArtist":ref_id(ARTIST_ID),
                   "inAlbum":{"@type":"MusicAlbum","@id":a.music_id,"url":a.url,"name":album_name(a)},
                   "about":thing(name,p.origin_url or None)}
        if p.origin_url: recording["isBasedOn"]=p.origin_url
        if p.image: recording["image"]=p.image
        if p.audio:
            recording["audio"]={"@type":"AudioObject","name":f"{p.name} (preview)","contentUrl":p.audio,"encodingFormat":"audio/mpeg"}
            if "30-second preview" in p.original: recording["audio"]["duration"]="PT30S"
        webpage["mainEntity"]=ref_id(p.music_id)
        nodes.append(recording)
    if p.kind != "home":
        parts=[("Home",SITE+"/")]
        if p.collection:
            c=pages[f"collections/{p.collection}/index.html"]
            parts.append((collection_name(c),c.url))
        if p.kind in ("album","song"):
            a=pages[p.album]
            parts.append((album_name(a),a.url))
        if p.kind=="song": parts.append((p.name,p.url))
        if not p.collection: parts.append((p.name,p.url))
        b=breadcrumb(parts)
        b["@id"]=p.url+"#breadcrumb"
        nodes.append(b)
        webpage["breadcrumb"]=ref_id(b["@id"])
    nodes.append(webpage)
    return {"@context":"https://schema.org","@graph":nodes}

def render(p: Page,pages: dict[str,Page]) -> str:
    match=re.search(r"(<head\b[^>]*>)(.*?)(</head\s*>)",p.original,re.I|re.S)
    if not match: raise ValueError(f"No head: {p.path}")
    head=match.group(2)
    head=re.sub(re.escape(START)+r".*?"+re.escape(END)+r"\n?", "",head,flags=re.S)
    head=re.sub(r"<title\b[^>]*>.*?</title\s*>","",head,flags=re.I|re.S)
    def strip_old(m):
        raw=m.group(0)
        tags=Tags(raw).tags
        if not tags:return raw
        tag, a=tags[0]
        if tag=="link" and "canonical" in (a.get("rel") or "").lower().split(): return ""
        if tag=="meta" and ((a.get("name") or "").lower()=="description" or (a.get("name") or "").lower().startswith("twitter:") or (a.get("property") or "").lower().startswith("og:")): return ""
        return raw
    head=re.sub(r"<(?:meta|link)\b[^>]*>",strip_old,head,flags=re.I)
    def esc(v):return html.escape(v, quote=True)
    def meta(k,v,attr="name"):return f'<meta {attr}="{k}" content="{esc(v)}">'
    lines=[START,f"<title>{esc(p.title)}</title>",meta("description",p.description),
           f'<link rel="canonical" href="{esc(p.url)}">',
           meta("og:type","website","property"),meta("og:site_name",ARTIST,"property"),
           meta("og:title",p.title,"property"),meta("og:description",p.description,"property"),
           meta("og:url",p.url,"property"),meta("twitter:card","summary_large_image" if p.image else "summary"),
           meta("twitter:title",p.title),meta("twitter:description",p.description)]
    if p.image: lines += [meta("og:image",p.image,"property"),meta("twitter:image",p.image)]
    jsonld=json.dumps(graph(p,pages),ensure_ascii=False,separators=(",",":")).replace("<","\\u003c")
    lines += [f'<script type="application/ld+json">{jsonld}</script>',END]
    # Insert at head end and retain all CSS, scripts, and visible content verbatim.
    newhead=head.rstrip()+"\n"+"\n".join(lines)+"\n"
    return p.original[:match.start(2)]+newhead+p.original[match.end(2):]

def generate(root: Path, manifest: set[str]):
    sources=sorted(root.rglob("index.html"))
    pages={}
    for f in sources:
        path=f.relative_to(root).as_posix()
        if path=="index.html" or path=="about/index.html" or path.startswith("collections/"):
            pages[path]=inspect(path,f.read_bytes().decode("utf-8"))
    if "index.html" not in pages: raise ValueError("Missing homepage")
    for p in pages.values():
        if p.kind=="collection":
            p.children=sorted((a for a in pages.values() if a.kind=="album" and a.collection==p.collection),key=lambda a:a.path)
        elif p.kind=="album":
            songs={s.url:s for s in pages.values() if s.kind=="song" and s.album==p.path}
            ordered=[]
            for url,source in track_source_links(p):
                if url in songs:
                    song=songs.pop(url)
                    if source and not song.origin_url: song.origin_url=source
                    ordered.append(song)
            if songs: raise ValueError(f"{p.path}: songs not linked from album: {[s.path for s in songs.values()]}")
            p.children=ordered
        elif p.kind=="home":
            p.children=sorted((c for c in pages.values() if c.kind=="collection"),key=lambda c:c.path)
        p.image=asset_for(p,manifest,"cover.jpg")
        if p.kind=="song":p.audio=asset_for(p,manifest,"preview.mp3")
    for p in pages.values():
        if p.kind=="song" and not p.image: p.image=pages[p.album].image
        metadata(p,pages,manifest)
    out={p.path:render(p,pages) for p in pages.values()}
    sitemap='<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
    sitemap+="".join(f"  <url><loc>{html.escape(p.url)}</loc></url>\n" for p in sorted(pages.values(),key=lambda p:p.url))
    out["sitemap.xml"]=sitemap+"</urlset>\n"
    # Preserve existing crawl policy if present; only append/update our sitemap line.
    robots=root/"robots.txt"
    original=robots.read_text(encoding="utf-8") if robots.exists() else "User-agent: *\nAllow: /\n"
    original=re.sub(r"^Sitemap:\s*https?://(?:www\.)?smallmeansproject\.com/sitemap\.xml\s*$", "",original,flags=re.I|re.M)
    out["robots.txt"]=original.rstrip()+f"\n\nSitemap: {SITE}/sitemap.xml\n"
    # Safety checks: unique titles/descriptions, valid JSON and sitemap; no changes to page body.
    assert len({p.url for p in pages.values()})==len(pages)
    assert len({p.title for p in pages.values()})==len(pages), "Duplicate SEO title"
    assert len({p.description for p in pages.values()})==len(pages), "Duplicate description"
    for path,p in pages.items():
        new=out[path]
        assert re.split(r"</head\s*>",new,maxsplit=1,flags=re.I)[1] == re.split(r"</head\s*>",p.original,maxsplit=1,flags=re.I)[1],path
        assert json.loads(re.search(r'<script type="application/ld\+json">(.*?)</script>',new,re.S).group(1))["@context"]=="https://schema.org"
        assert not any("â€" in x for x in (p.title,p.description)),path
    assert len(ET.fromstring(out["sitemap.xml"]))==len(pages)
    return out,pages

def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--root",type=Path,default=Path(__file__).resolve().parents[1])
    ap.add_argument("--asset-manifest",type=Path,help="Optional newline-delimited repository file paths for sparse checkouts.")
    ap.add_argument("--check",action="store_true")
    args=ap.parse_args()
    root=args.root.resolve()
    manifest=set(args.asset_manifest.read_text(encoding="utf-8").splitlines()) if args.asset_manifest else {p.relative_to(root).as_posix() for p in root.rglob("*") if p.is_file() and ".git" not in p.relative_to(root).parts}
    outputs,pages=generate(root,manifest)
    changed=[]
    for path,content in outputs.items():
        f=root/path
        if f.exists() and f.read_bytes()==content.encode("utf-8"):continue
        changed.append(path)
        if not args.check:f.write_bytes(content.encode("utf-8"))
    from collections import Counter
    print(f"Processed {len(pages)} pages: {dict(Counter(p.kind for p in pages.values()))}; {len(changed)} files {'would change' if args.check else 'updated'}.")
    print(f"Sitemap URLs: {len(pages)}; song previews indexed: {sum(bool(p.audio) for p in pages.values())}.")
    if args.check and changed:
        print("\n".join(changed))
        return 1
    return 0

if __name__=="__main__":
    sys.exit(main())
