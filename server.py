#!/usr/bin/env python3
"""iPad wall art: daily film poster, now-playing poster, tap-to-play via Plex.
Runs on the mini PC next to Plex. Stdlib only.
Env: PLEX_URL (default http://127.0.0.1:32400), PLEX_TOKEN, PORT (default 8099).
No token = demo mode with sample Christmas posters."""
import base64, hashlib, json, os, random, socket, ssl, struct, sys, threading, time, urllib.request, urllib.parse, xml.etree.ElementTree as ET
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from datetime import date, timedelta

PLEX = os.environ.get("PLEX_URL", "http://127.0.0.1:32400").rstrip("/")
TOKEN = ""
if True:
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                            r"Software\Plex, Inc.\Plex Media Server") as k:
            TOKEN = winreg.QueryValueEx(k, "PlexOnlineToken")[0]
    except Exception:
        TOKEN = os.environ.get("PLEX_TOKEN", "")
PORT = int(os.environ.get("PORT", "8099"))

SEASON_GENRES = {12: ["Christmas"], 10: ["Horror"], 2: ["Romance"],
                 7: ["Adventure", "Family"], 8: ["Adventure", "Family"]}

DEMO = [
    {"title": "The Polar Express", "year": 2004, "ratingKey": "demo1", "thumb": ""},
    {"title": "Home Alone", "year": 1990, "ratingKey": "demo2", "thumb": ""},
    {"title": "Elf", "year": 2003, "ratingKey": "demo3", "thumb": ""},
    {"title": "The Muppet Christmas Carol", "year": 1992, "ratingKey": "demo4", "thumb": ""},
    {"title": "Die Hard", "year": 1988, "ratingKey": "demo5", "thumb": ""},
    {"title": "Arthur Christmas", "year": 2011, "ratingKey": "demo6", "thumb": ""},
    {"title": "Klaus", "year": 2019, "ratingKey": "demo7", "thumb": ""},
]


TOKEN_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "plex-account-token.txt")
def account_token():
    try:
        return open(TOKEN_FILE).read().strip()
    except Exception:
        return ""
def plex_tv(method, path, token=None):
    hdrs = {"X-Plex-Client-Identifier": "ipad-wall-cinema",
            "X-Plex-Product": "iPad Wall Cinema", "X-Plex-Version": "1.0",
            "X-Plex-Platform": "Web", "X-Plex-Device": "iPad Wall",
            "Accept": "application/json"}
    if token:
        hdrs["X-Plex-Token"] = token
    req = urllib.request.Request("https://plex.tv" + path, headers=hdrs,
                                 method=method, data=b"" if method == "POST" else None)
    with urllib.request.urlopen(req, timeout=10) as r:
        return json.load(r)

def plex_get(path):
    req = urllib.request.Request(PLEX + path, headers={
        "X-Plex-Token": TOKEN, "Accept": "application/json",
        "X-Plex-Client-Identifier": "ipad-wall", "X-Plex-Product": "iPad Wall"})
    with urllib.request.urlopen(req, timeout=10) as r:
        return json.load(r)

_cache={"t":0,"data":None}
def movies():
    if _cache["data"] is not None and time.time()-_cache["t"]<600:
        return _cache["data"]
    secs = plex_get("/library/sections")["MediaContainer"].get("Directory", [])
    out = []
    for s in secs:
        if s.get("type") != "movie":
            continue
        data = plex_get(f"/library/sections/{s['key']}/all")
        for m in data["MediaContainer"].get("Metadata", []):
            out.append({"title": m.get("title", ""), "year": m.get("year"),
                        "ratingKey": str(m.get("ratingKey")), "thumb": m.get("thumb", ""),
                        "genres": [g.get("tag", "") for g in m.get("Genre", [])],
                        "viewCount": m.get("viewCount", 0), "duration": m.get("duration"),
                        "rating": m.get("contentRating", ""), "score": m.get("audienceRating")})
    _cache["t"]=time.time(); _cache["data"]=out
    return out

def daily_pick(offset=0):
    today = date.today() + timedelta(days=offset)
    if not TOKEN:
        pool = DEMO
    else:
        all_m = movies()
        want = SEASON_GENRES.get(today.month, [])
        pool = [m for m in all_m if any(g in want for g in m["genres"])]
        if today.month == 12:
            words = ("christmas", "santa", "xmas", "reindeer", "snowman",
                     "grinch", "elf", "noel", "rudolph", "frosty",
                     "nutcracker", "scrooge")
            pool += [m for m in all_m
                     if any(w in m["title"].lower() for w in words)
                     and m not in pool]
        pool = pool or all_m
        unwatched = [m for m in pool if not m["viewCount"]]
        if unwatched:
            pool = unwatched
    if not pool:
        return None
    idx = int(hashlib.sha256(today.isoformat().encode()).hexdigest(), 16) % len(pool)
    return pool[idx]



TMDB_KEY_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "tmdb-key.txt")
_tmdb_cache = {"day": "", "data": {}}
def tmdb_titles(category):
    """Top-rated TMDB titles for the category, matched later to the library."""
    try:
        key = open(TMDB_KEY_FILE).read().strip()
    except Exception:
        return []
    if not key:
        return []
    today = time.strftime("%Y-%m-%d")
    if _tmdb_cache["day"] != today:
        _tmdb_cache["day"] = today; _tmdb_cache["data"] = {}
    if category in _tmdb_cache["data"]:
        return _tmdb_cache["data"][category]
    params = {"sort_by": "vote_average.desc",
              "vote_count.gte": 1000, "include_adult": "false",
              "language": "en-GB", "page": 1}
    if category == "kids":
        params["with_genres"] = "10751,16"   # Family, Animation
        params["certification_country"] = "GB"
        params["certification.lte"] = "PG"
    elif category == "adults":
        params["without_genres"] = "10751,16"
    if time.localtime().tm_mon == 12:
        params["with_keywords"] = "207317"   # christmas
    url = ("https://api.themoviedb.org/3/discover/movie?"
           + urllib.parse.urlencode(params))
    titles = []
    try:
        headers = {"User-Agent": "ipad-wall"}
        if len(key) > 60:  # Read Access Token (JWT) -> Bearer auth
            headers["Authorization"] = "Bearer " + key
        else:              # classic API Key -> query param
            url += "&api_key=" + urllib.parse.quote(key)
        req = urllib.request.Request(url, headers=headers)
        with urllib.request.urlopen(req, timeout=10) as r:
            for m in json.load(r).get("results", []):
                titles.append((m.get("title", "").lower(),
                               (m.get("release_date") or "")[:4],
                               m.get("vote_average") or 0))
    except Exception as e:
        print("TMDB lookup failed:", e)
    _tmdb_cache["data"][category] = titles
    return titles

def programme(exclude_key=None, count=4, category="all"):
    pool = movies()
    if category == "kids":
        pool = [m for m in pool
                if ("Family" in m["genres"] or "Animation" in m["genres"])
                and m["rating"] in ("G", "PG", "gb/U", "gb/PG", "")
                and "Horror" not in m["genres"]
                and "Thriller" not in m["genres"]]
    elif category == "adults":
        pool = [m for m in pool if "Family" not in m["genres"]
                and "Animation" not in m["genres"]
                and m["rating"] not in ("G", "PG", "gb/U", "gb/PG")]
    if not pool:
        return []
    month = time.localtime().tm_mon
    genres = SEASON_GENRES.get(month, [])
    seasonal = [m for m in pool if any(g in m["genres"] for g in genres)]
    if month == 12:
        words = ("christmas", "santa", "xmas", "reindeer", "snowman",
                 "grinch", "elf", "holiday", "noel", "rudolph", "frosty",
                 "nutcracker", "scrooge", "muppet christmas")
        seasonal += [m for m in pool
                     if any(w in m["title"].lower() for w in words)
                     and m not in seasonal]
    unwatched = [m for m in pool if not m["viewCount"]]
    base = seasonal or unwatched or pool
    tmdb = tmdb_titles(category)
    tmdb_rank = {}
    for i, (t, y, v) in enumerate(tmdb):
        tmdb_rank[(t, y)] = i
        tmdb_rank.setdefault((t, ""), i)
    def rank_of(m):
        return tmdb_rank.get((m["title"].lower(), str(m["year"] or "")),
               tmdb_rank.get((m["title"].lower(), ""), 999))
    ranked = sorted(base, key=lambda m: (
        rank_of(m),
        0 if m in seasonal else 1,
        0 if not m["viewCount"] else 1,
        -(m["score"] or 0)))
    top = ranked[:16]
    rng = random.Random(time.strftime("%Y-%m-%d") + "-programme-" + category)
    picks, seen = [], {exclude_key}
    shuffled = top[:]; rng.shuffle(shuffled)
    for m in shuffled:
        if m["ratingKey"] in seen:
            continue
        seen.add(m["ratingKey"]); picks.append(m)
        if len(picks) >= count:
            break
    return picks

def now_playing():
    if not TOKEN:
        return None
    try:
        sess = plex_get("/status/sessions")["MediaContainer"].get("Metadata", [])
    except Exception:
        return None
    for m in sess:
        if m.get("type") in ("movie", "episode"):
            title = m.get("title", "")
            if m.get("type") == "episode":
                title = m.get("grandparentTitle", "") + " — " + title
            return {"title": title, "year": m.get("year"), "duration": m.get("duration"),
                    "rating": m.get("contentRating", ""), "score": m.get("audienceRating"),
                    "ratingKey": str(m.get("ratingKey")),
                    "thumb": m.get("grandparentThumb") or m.get("thumb", "")}
    return None

def find_players():
    """Player clients via local GDM list, then plex.tv resources (Android/Google TV
    sticks don't advertise locally but do register as players)."""
    players = []
    try:
        for c in plex_get("/clients")["MediaContainer"].get("Server", []):
            players.append({"name": c.get("name", ""), "product": c.get("product", ""),
                            "platform": c.get("platform", ""),
                            "id": c.get("machineIdentifier", ""),
                            "base": f"http://{c['address']}:{c['port']}"})
    except Exception:
        pass
    try:
        req = urllib.request.Request(
            "https://plex.tv/pms/resources.xml?includeHttps=1&includeRelay=1",
            headers={"X-Plex-Token": account_token() or TOKEN,
                     "X-Plex-Client-Identifier": "ipad-wall-cinema",
                     "X-Plex-Product": "iPad Wall Cinema", "X-Plex-Version": "1.0",
                     "X-Plex-Platform": "Web", "X-Plex-Device": "iPad Wall"})
        with urllib.request.urlopen(req, timeout=10) as r:
            root = ET.fromstring(r.read())
        for d in root.findall("Device"):
            if "player" not in (d.get("provides") or ""):
                continue
            players.append({"name": d.get("name", ""),
                            "product": d.get("product", ""),
                            "platform": d.get("platform", ""),
                            "id": d.get("clientIdentifier", ""),
                            "base": PLEX})
    except Exception:
        pass
    # GDM discovery on the LAN (what Plex apps use to find players)
    try:
        msg = (b"M-SEARCH * HTTP/1.1\r\nHost: 239.0.0.250:32412\r\n"
               b'Man: "ssdp:discover"\r\nMX: 1\r\nST: urn:plex:player\r\n\r\n')
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        sock.settimeout(0.5)
        sock.sendto(msg, ("239.0.0.250", 32412))
        sock.sendto(msg, ("255.255.255.255", 32412))
        end = time.time() + 2
        while time.time() < end:
            try:
                data, addr = sock.recvfrom(4096)
            except socket.timeout:
                continue
            head = {}
            for line in data.decode("utf-8", "ignore").splitlines()[1:]:
                if ":" in line:
                    k, v = line.split(":", 1)
                    head[k.strip().lower()] = v.strip()
            if head.get("resource-identifier"):
                players.append({"name": head.get("name", ""),
                                "product": head.get("product", ""),
                                "platform": head.get("device-class", ""),
                                "id": head["resource-identifier"],
                                "base": f"http://{addr[0]}:{head.get('port', '32500')}"})
        sock.close()
    except Exception:
        pass
    try:
        for m in plex_get("/status/sessions")["MediaContainer"].get("Metadata", []):
            p = m.get("Player", {})
            if p.get("address"):
                players.append({"name": p.get("title") or "Playing now",
                                "product": p.get("product", ""),
                                "platform": p.get("platform", ""),
                                "id": p.get("machineIdentifier", ""),
                                "base": f"http://{p['address']}:32500"})
    except Exception:
        pass
    try:
        for m in plex_get("/status/sessions")["MediaContainer"].get("Metadata", []):
            p = m.get("Player", {})
            if p.get("address"):
                players.append({"name": p.get("title") or "Playing now",
                                "product": p.get("product", ""),
                                "platform": p.get("platform", ""),
                                "id": p.get("machineIdentifier", ""),
                                "base": f"http://{p['address']}:32500"})
    except Exception:
        pass
    tv_ip = os.environ.get("TV_IP", "192.168.1.246")
    players.append({"name": "Kitchen TV (direct)", "product": "Plex for Android (TV)",
                    "platform": "Chromecast", "id": "",
                    "base": f"http://{tv_ip}:32500"})
    def score(p):
        blob = (p["product"] + " " + p["platform"] + " " + p["name"]).lower()
        return 0 if any(k in blob for k in ("tv", "samsung", "lg", "chromecast")) else 1
    seen, out = set(), []
    for p in sorted(players, key=score):
        key = (p["id"] or p["name"] + p["base"])
        if key not in seen:
            seen.add(key); out.append(p)
    # remember TVs we've seen so they stay in the picker even when
    # discovery misses them on a given tap
    cache_file = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                              "known-players.json")
    try:
        known = json.load(open(cache_file))
    except Exception:
        known = []
    have = {(p["id"] or p["name"] + p["base"]) for p in out}
    for p in known:
        if (p.get("id") or p.get("name", "") + p.get("base", "")) not in have:
            out.append(p)
    try:
        json.dump(out, open(cache_file, "w"))
    except Exception:
        pass
    return out

def play(rating_key, target=None):
    if target and "Kitchen" in (target.get("name") or ""):
        ip = target["base"].split("//")[1].split(":")[0]
        film = [m for m in movies() if m["ratingKey"] == rating_key]
        try:
            return cast_play(ip, rating_key, film[0]["title"] if film else "Film")
        except Exception as e:
            return False, f"Kitchen cast failed: {e}"
    # LG: Plex app must be open on the TV (auto-launch parked 16 Dec)
    """Try Plex companion control on a TV player. Returns (ok, message)."""
    if not TOKEN:
        return False, "Demo mode — no Plex token set yet."
    players = [target] if target else find_players()
    if not players:
        return False, "No Plex player found. Open Plex on the TV first, then tap again."
    ident = plex_get("/identity")["MediaContainer"].get("machineIdentifier", "")
    host = urllib.parse.urlparse(PLEX).hostname
    if host in ("127.0.0.1", "localhost"):
        host = os.environ.get("SERVER_IP", "192.168.1.201")
    params = urllib.parse.urlencode({
        "key": f"/library/metadata/{rating_key}", "offset": 0,
        "machineIdentifier": ident, "address": host, "port": 32400,
        "protocol": "http", "token": TOKEN, "commandID": 1,
        "containerKey": f"/playQueues?uri=library%3A%2F%2Fmovie%2Fitem%2F{rating_key}"})
    errors = []
    for tv in players:
        url = f"{tv['base']}/player/playback/playMedia?{params}"
        hdrs = {"X-Plex-Client-Identifier": "ipad-wall", "X-Plex-Product": "iPad Wall",
                "X-Plex-Token": account_token() or TOKEN}
        if tv["id"]:
            hdrs["X-Plex-Target-Client-Identifier"] = tv["id"]
        req = urllib.request.Request(url, headers=hdrs)
        try:
            with urllib.request.urlopen(req, timeout=8) as r:
                if r.status < 300:
                    return True, f"Sent to {tv.get('name') or 'TV'}."
                errors.append(f"{tv.get('name')}: HTTP {r.status}")
        except Exception as e:
            errors.append(f"{tv.get('name')}: {e}")
    return False, "Found " + ", ".join(p.get("name") or "player" for p in players) + \
        " but remote play was refused (" + "; ".join(errors) + ")."

PAGE = """<!DOCTYPE html><html><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1,maximum-scale=1,user-scalable=no">
<meta name="apple-mobile-web-app-capable" content="yes">
<title>Now Showing</title><style>
html,body{margin:0;height:100%;background:#0b0b10;color:#fff;
 font-family:Georgia,'Times New Roman',serif;overflow:hidden}
#wrap{position:absolute;top:0;bottom:0;left:0;right:0;text-align:center;
 background:radial-gradient(ellipse at 50% 30%,#2a1420 0%,#0b0b10 70%)}
.bulbs{height:14px;margin:10px 18px 0 18px;border-radius:8px;
 background-image:radial-gradient(circle,#ffd76a 4px,transparent 5px);
 background-size:34px 14px;background-repeat:repeat-x}
#marquee{font-family:Helvetica,Arial,sans-serif;font-size:15px;letter-spacing:6px;
 color:#f2c94c;text-transform:uppercase;margin-top:8px}
#poster{height:40vh;max-width:92vw;aspect-ratio:2/3;object-fit:cover;margin-top:12px;border:3px solid #f2c94c;border-radius:6px;
 box-shadow:0 0 45px rgba(242,201,76,.35)}
#fallback{height:40vh;margin:12px 10% 0 10%;background:#7a1f1f;border:3px solid #f2c94c;
 border-radius:6px;display:none;padding-top:20%}
#fallback h1{font-size:44px;margin:0 20px}
#title{font-size:34px;font-weight:bold;margin-top:12px;padding:0 16px}
#meta{font-family:Helvetica,Arial,sans-serif;font-size:15px;letter-spacing:2px;
 color:#d8c9a3;margin-top:6px;text-transform:uppercase}
#msg{font-family:Helvetica,Arial,sans-serif;font-size:16px;color:#eee;margin-top:10px;
 min-height:20px}
#coming{padding:10px;
 font-family:Helvetica,Arial,sans-serif;font-size:14px;letter-spacing:3px;
 color:#9a8f74;text-transform:uppercase;border-top:1px solid #3a2f1a;background:#0b0b10}
#coming b{color:#f2c94c}
#programme{margin-top:26px}
#programme h2{font-family:Helvetica,Arial,sans-serif;letter-spacing:5px;color:#f2c94c;
 text-transform:uppercase;font-size:16px}
#grid{overflow:hidden;padding:0 4%}
.card{float:left;width:14.6%;margin:1%;box-sizing:border-box;text-align:center}
.card img{width:100%;aspect-ratio:2/3;object-fit:cover;border:3px solid #f2c94c;
 border-radius:6px;background:#1a1016}
.card div{font-size:15px;margin-top:6px;line-height:1.25}
.card small{font-family:Helvetica,Arial,sans-serif;color:#d8c9a3;font-size:12px}
#picker{position:fixed;z-index:9;top:0;bottom:0;left:0;right:0;background:rgba(5,5,8,.94);
 display:none;padding-top:18%}
#picker h2{font-family:Helvetica,Arial,sans-serif;letter-spacing:5px;color:#f2c94c;
 text-transform:uppercase;font-size:18px}
.dev{display:block;margin:14px 12%;padding:18px;border:2px solid #f2c94c;border-radius:10px;
 font-size:24px;color:#fff;background:#1a1016}
.dev small{display:block;font-family:Helvetica,Arial,sans-serif;font-size:13px;
 color:#d8c9a3;letter-spacing:2px;text-transform:uppercase;margin-top:4px}

#layout{display:flex;gap:14px;padding:10px 14px;box-sizing:border-box;
 height:calc(100vh - 120px)}
#hero{flex:1.6;border:2px solid #3a2c14;border-radius:12px;background:#120d16;
 padding:10px;box-sizing:border-box;overflow:hidden}
#rail{flex:1;border:2px solid #3a2c14;border-radius:12px;background:#120d16;
 padding:10px;box-sizing:border-box;overflow-y:auto}
#poster{height:52vh !important}
.card{float:none;width:auto;margin:0 0 12px 0;display:flex;gap:10px;
 text-align:left;align-items:center}
.card img{width:54px;height:81px;flex:none}
.card div{font-size:16px;margin:0}
#cats{text-align:center;margin:8px 0 14px}
.cat{display:inline-block;margin:0 4px;padding:8px 16px;border:2px solid #f2c94c;
 border-radius:20px;color:#f2c94c;font-family:Helvetica,Arial,sans-serif;
 font-size:14px;letter-spacing:2px;text-transform:uppercase}
.cat.on{background:#f2c94c;color:#120d16}
@media (max-width:700px){#layout{flex-direction:column;height:auto}
 #rail{overflow:visible}}
</style></head><body><div id="wrap"><div id="layout"><div id="hero">
<div class="bulbs"></div><div id="marquee"></div>
<img id="poster" alt="">
<div id="fallback"><h1 id="fbtitle"></h1></div>
<div id="title"></div><div id="meta"></div>
<div id="msg">Tap the poster to start the feature</div>
<div id="coming"></div><div style="color:#555;font-family:Helvetica,Arial,sans-serif;font-size:11px">wall v43 · auto-update</div></div><div id="rail"><div id="programme"><h2>Also showing today</h2>
<div id="cats">
<a class="cat" data-c="all">All</a><a class="cat" data-c="kids">Kids</a><a class="cat" data-c="adults">Adults</a>
</div><div id="grid"></div></div></div></div><div id="picker"><h2>Where shall we play it?</h2><div id="devs"></div></div>
</div><script>
var current=null;
function meta(f){
 var bits=[];
 if(f.year)bits.push(f.year);
 if(f.duration)bits.push(Math.round(f.duration/60000)+' min');
 if(f.rating)bits.push(f.rating);
 if(f.score)bits.push('\u2605 '+f.score);
 return bits.join('  \u00b7  ');
}
function show(d){
 current=d.film;
 document.getElementById('marquee').innerHTML=
  d.mode==='playing'?'Now Showing':"Today's Feature";
 document.getElementById('title').innerHTML=d.film.title;
 document.getElementById('meta').innerHTML=meta(d.film);
 var img=document.getElementById('poster'),fb=document.getElementById('fallback');
 if(d.film.thumb){img.src='/poster?path='+encodeURIComponent(d.film.thumb);
  img.style.display='inline';fb.style.display='none';}
 else{img.style.display='none';fb.style.display='block';
  document.getElementById('fbtitle').innerHTML=d.film.title;}
 document.getElementById('coming').innerHTML=d.coming?
  'Coming soon &nbsp;<b>'+d.coming.title+'</b>':'';
 renderProg(d.programme||[]);}
function renderProg(prog){
 var grid=document.getElementById('grid'),html='';
 for(var i=0;i<prog.length;i++){
  html+='<div class="card" data-i="'+i+'"><img src="/poster?path='+
   encodeURIComponent(prog[i].thumb)+'"><div>'+prog[i].title+
   '</div><small>'+meta(prog[i])+'</small></div>';}
 grid.innerHTML=html;
 var cards=grid.getElementsByClassName('card');
 for(var j=0;j<cards.length;j++){cards[j].onclick=function(e){
  e.stopPropagation();
  current=prog[parseInt(this.getAttribute('data-i'),10)];
  pickDevice();};}}
var cats=document.getElementsByClassName('cat');
for(var c=0;c<cats.length;c++){cats[c].onclick=function(e){
 e.stopPropagation();
 for(var k=0;k<cats.length;k++)cats[k].className='cat';
 this.className='cat on';
 var x=new XMLHttpRequest();
 x.open('GET','/api/programme?category='+this.getAttribute('data-c'),true);
 x.onreadystatechange=function(){if(x.readyState===4&&x.status===200){
  renderProg(JSON.parse(x.responseText).programme);}};
 x.send();};}
function refresh(){
 var x=new XMLHttpRequest();x.open('GET','/api/state',true);
 x.onreadystatechange=function(){if(x.readyState===4&&x.status===200){
  show(JSON.parse(x.responseText));}};
 x.send();
}
function playOn(target){
 document.getElementById('picker').style.display='none';
 document.getElementById('msg').innerHTML='Starting the feature\u2026';
 var x=new XMLHttpRequest();x.open('POST','/api/play',true);
 x.setRequestHeader('Content-Type','application/json');
 x.onreadystatechange=function(){if(x.readyState===4){
  document.getElementById('msg').innerHTML=JSON.parse(x.responseText).message;}};
 x.send(JSON.stringify({ratingKey:current.ratingKey,target:target}));
}
function pickDevice(){
 if(!current)return;
 if(document.getElementById('picker').style.display==='block')return;
 var x=new XMLHttpRequest();x.open('GET','/api/players',true);
 x.onreadystatechange=function(){if(x.readyState===4&&x.status===200){
  var ps=JSON.parse(x.responseText).players;
  var html='';
  for(var i=0;i<ps.length;i++){
   html+='<a class="dev" data-i="'+i+'">'+(ps[i].name||'Player')+
    '<small>'+(ps[i].product||ps[i].platform||'')+'</small></a>';}
  html+='<a class="dev" data-i="-1">Cancel</a>';
  var box=document.getElementById('devs');box.innerHTML=html;
  var links=box.getElementsByTagName('a');
  for(var j=0;j<links.length;j++){links[j].onclick=function(e){
   e.stopPropagation();
   var i=parseInt(this.getAttribute('data-i'),10);
   if(i<0){document.getElementById('picker').style.display='none';}
   else{playOn(ps[i]);}};}
  document.getElementById('picker').style.display='block';}};
 x.send();
}
document.getElementById('poster').onclick=function(){pickDevice();};
document.getElementById('fallback').onclick=function(){pickDevice();};
refresh();setInterval(refresh,15000);
</script></body></html>"""


LINK_PAGE = """<!DOCTYPE html><html><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Link Plex</title><style>
body{background:#0b0b10;color:#fff;font-family:Helvetica,Arial,sans-serif;
 text-align:center;padding-top:15%}
h1{color:#f2c94c;letter-spacing:4px;text-transform:uppercase;font-size:20px}
#code{font-size:64px;letter-spacing:12px;margin:30px 0}
p{color:#d8c9a3;font-size:18px;padding:0 30px}
</style></head><body>
<h1>Link your Plex account</h1>
<div id="code">....</div>
<p>On your phone or computer go to <b>plex.tv/link</b> and enter this code.
This page will confirm when it is done.</p>
<script>
var pinId=null;
function check(){
 var x=new XMLHttpRequest();x.open('GET','/api/link/check?id='+pinId,true);
 x.onreadystatechange=function(){if(x.readyState===4&&x.status===200){
  if(JSON.parse(x.responseText).linked){
   document.getElementById('code').innerHTML='LINKED';
   document.querySelector('p').innerHTML='Done. The wall can now see all your Plex devices.';
  }else{setTimeout(check,3000);}}};
 x.send();
}
var x=new XMLHttpRequest();x.open('GET','/api/link',true);
x.onreadystatechange=function(){if(x.readyState===4&&x.status===200){
 var d=JSON.parse(x.responseText);pinId=d.id;
 document.getElementById('code').innerHTML=d.code;check();}};
x.send();
</script></body></html>"""


LG_KEY_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "lg-client-key.txt")

def find_lg():
    msg = (b"M-SEARCH * HTTP/1.1\r\nHOST: 239.255.255.250:1900\r\n"
           b'MAN: "ssdp:discover"\r\nMX: 2\r\n'
           b"ST: urn:lge-com:service:webos-second-screen:1\r\n\r\n")
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.settimeout(0.5)
    sock.sendto(msg, ("239.255.255.250", 1900))
    end = time.time() + 3
    ip = None
    while time.time() < end and not ip:
        try:
            data, addr = sock.recvfrom(4096)
            ip = addr[0]
        except socket.timeout:
            continue
    sock.close()
    return ip


LG_IP_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "lg-ip.txt")
def scan_lg():
    import concurrent.futures
    def probe(ip):
        try:
            sock = socket.create_connection((ip, 3001), timeout=0.4)
            sock.close(); return ip
        except Exception:
            return None
    base = ".".join(os.environ.get("SERVER_IP", "192.168.1.201").split(".")[:3])
    with concurrent.futures.ThreadPoolExecutor(64) as ex:
        for ip in ex.map(probe, [f"{base}.{i}" for i in range(2, 255)]):
            if ip:
                return ip
    return None

def ws_connect(ip):
    last = None
    for port, secure in ((3001, True), (3000, False)):
        try:
            raw = socket.create_connection((ip, port), timeout=5)
            if secure:
                ctx = ssl._create_unverified_context()
                raw = ctx.wrap_socket(raw, server_hostname=ip)
            key = base64.b64encode(os.urandom(16)).decode()
            req = (f"GET / HTTP/1.1\r\nHost: {ip}:{port}\r\n"
                   "Upgrade: websocket\r\nConnection: Upgrade\r\n"
                   f"Sec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\n\r\n")
            raw.sendall(req.encode())
            resp = b""
            while b"\r\n\r\n" not in resp:
                chunk = raw.recv(4096)
                if not chunk:
                    raise IOError("closed during handshake")
                resp += chunk
            if b"101" not in resp.split(b"\r\n")[0]:
                raise IOError(resp.split(b"\r\n")[0].decode("utf-8", "ignore"))
            return raw
        except Exception as e:
            last = e
    raise last

def ws_send(sock, text):
    data = text.encode()
    mask = os.urandom(4)
    header = bytearray([0x81])
    if len(data) < 126:
        header.append(0x80 | len(data))
    elif len(data) < 65536:
        header.append(0x80 | 126); header += struct.pack(">H", len(data))
    else:
        header.append(0x80 | 127); header += struct.pack(">Q", len(data))
    header += mask
    masked = bytes(b ^ mask[i % 4] for i, b in enumerate(data))
    sock.sendall(bytes(header) + masked)

def ws_recv(sock, timeout=10):
    sock.settimeout(timeout)
    buf = b""
    while True:
        head = sock.recv(2)
        if len(head) < 2:
            raise IOError("closed")
        length = head[1] & 0x7f
        if length == 126:
            length = struct.unpack(">H", sock.recv(2))[0]
        elif length == 127:
            length = struct.unpack(">Q", sock.recv(8))[0]
        payload = b""
        while len(payload) < length:
            chunk = sock.recv(length - len(payload))
            if not chunk:
                raise IOError("closed mid-frame")
            payload += chunk
        if head[0] & 0x0f == 1:
            return payload.decode("utf-8", "ignore")
        # ignore ping/close frames, keep waiting

MANIFEST = {
    "manifestVersion": 1,
    "appVersion": "1.1",
    "signed": {"created": "20140509", "appId": "com.lge.test",
               "vendorId": "com.lge",
               "localizedAppNames": {"": "LG Remote App"},
               "localizedVendorNames": {"": "LG Electronics"},
               "permissions": ["TEST_SECURE", "CONTROL_INPUT_TEXT",
                   "CONTROL_MOUSE_AND_KEYBOARD", "READ_INSTALLED_APPS",
                   "READ_LGE_SDX", "READ_NOTIFICATIONS", "SEARCH",
                   "WRITE_SETTINGS", "WRITE_NOTIFICATION_ALERT",
                   "CONTROL_POWER", "READ_CURRENT_CHANNEL",
                   "READ_RUNNING_APPS", "READ_UPDATE_INFO",
                   "UPDATE_FROM_REMOTE_APP", "READ_LGE_TV_INPUT_EVENTS",
                   "READ_TV_CURRENT_TIME"],
               "serial": "2f930e2d2cfe083771f68e4fe7bb07"},
    "permissions": ["LAUNCH", "LAUNCH_WEBAPP", "APP_TO_APP", "CLOSE",
        "TEST_OPEN", "TEST_PROTECTED", "CONTROL_AUDIO", "CONTROL_DISPLAY",
        "CONTROL_INPUT_JOYSTICK", "CONTROL_INPUT_MEDIA_RECORDING",
        "CONTROL_INPUT_MEDIA_PLAYBACK", "CONTROL_INPUT_TV", "CONTROL_POWER",
        "READ_APP_STATUS", "READ_CURRENT_CHANNEL", "READ_INPUT_DEVICE_LIST",
        "READ_NETWORK_STATE", "READ_RUNNING_APPS", "READ_TV_CHANNEL_LIST",
        "WRITE_NOTIFICATION_TOAST", "READ_POWER_STATE", "READ_COUNTRY_INFO"],
    "signatures": [{"signatureVersion": 1,
        "signature": "eyJhbGdvcml0aG0iOiJSU0EtU0hBMjU2Iiwia2V5SWQiOiJ0ZXN0LXNpZ25pbmctY2VydCIsInNpZ25hdHVyZVZlcnNpb24iOjF9.hrVRgjCwXVvE2OOSpDZ58hR+59aFNwYDyjQgKk3auukd7pcegmE2CzPCa0bJ0ZsRAcKkCTJrWo5iDzNhMBWRyaMOv5zWSrthlf7hKXqIlpC2hA+5qChlcaXadJhBRB1bC9a9/1hA9L1B2Fq7O5YvQ8L2hR9vQ8L2hR9vQ8L2hR9vQ8L2hR9vQ8L2hR9vQ8L2hR9vQ8L2hR9vQ8L2hR9vQ8L2hR9vQ8L2hR9vQ=="}]}

def lg_launch_plex():
    """Discover LG, register (pairing prompt first time), launch Plex."""
    ip = find_lg()
    if not ip:
        try:
            cached = open(LG_IP_FILE).read().strip()
            sock = socket.create_connection((cached, 3001), timeout=2)
            sock.close(); ip = cached
        except Exception:
            ip = scan_lg()
    if not ip:
        return False, "LG not found on the network (is it in standby with Turn on via Wi-Fi?)"
    open(LG_IP_FILE, "w").write(ip)
    key = ""
    try:
        key = open(LG_KEY_FILE).read().strip()
    except Exception:
        pass
    sock = ws_connect(ip)
    try:
        payload = {"forcePairing": False, "pairingType": "PROMPT",
                   "manifest": MANIFEST}
        if key:
            payload["client-key"] = key
        ws_send(sock, json.dumps({"type": "register", "id": "register_0",
                                  "payload": payload}))
        deadline = time.time() + 30
        while time.time() < deadline:
            msg = json.loads(ws_recv(sock, timeout=30))
            if msg.get("type") == "registered":
                new_key = msg.get("payload", {}).get("client-key", "")
                if new_key:
                    open(LG_KEY_FILE, "w").write(new_key)
                break
            if msg.get("type") == "error":
                return False, f"LG pairing refused: {msg.get('error', '')}"
        else:
            return False, "LG pairing timed out - accept the prompt on the TV"
        for app_id in ("cdp-30", "plex"):
            ws_send(sock, json.dumps(
                {"type": "request", "id": "launch_1",
                 "uri": "ssap://com.webos.applicationManager/launch",
                 "payload": {"id": app_id}}))
            msg = json.loads(ws_recv(sock, timeout=10))
            if msg.get("payload", {}).get("returnValue"):
                return True, f"Plex launched on LG ({ip})"
        return False, "LG would not launch Plex"
    finally:
        try:
            sock.close()
        except Exception:
            pass


def _varint(n):
    out = b""
    while True:
        b = n & 0x7f; n >>= 7
        if n:
            out += bytes([b | 0x80])
        else:
            out += bytes([b]); return out
def _field(num, data):
    if isinstance(data, str):
        data = data.encode()
    return _varint((num << 3) | 2) + _varint(len(data)) + data
def _cast_msg(namespace, payload, dest="receiver-0"):
    body = (_varint((1 << 3) | 0) + _varint(0)          # protocol_version
            + _field(2, "sender-0") + _field(3, dest)
            + _field(4, namespace)
            + _varint((5 << 3) | 0) + _varint(0)        # payload_type STRING
            + _field(6, payload))
    return struct.pack(">I", len(body)) + body
def _cast_recv(sock):
    head = b""
    while len(head) < 4:
        chunk = sock.recv(4 - len(head))
        if not chunk:
            raise IOError("cast closed")
        head += chunk
    length = struct.unpack(">I", head)[0]
    data = b""
    while len(data) < length:
        chunk = sock.recv(length - len(data))
        if not chunk:
            raise IOError("cast closed mid-message")
        data += chunk
    # pull JSON payload (field 6) out of protobuf
    i = 0
    while i < len(data):
        tag = data[i]; i += 1
        field, wire = tag >> 3, tag & 7
        if wire == 0:
            while data[i] & 0x80:
                i += 1
            i += 1
        elif wire == 2:
            ln = 0; shift = 0
            while True:
                b = data[i]; i += 1
                ln |= (b & 0x7f) << shift; shift += 7
                if not b & 0x80:
                    break
            val = data[i:i + ln]; i += ln
            if field == 6:
                return val.decode("utf-8", "ignore")
        else:
            break
    return ""

def cast_play(ip, rating_key, title):
    """Cast a Plex film to a Chromecast/Google TV stick via default receiver."""
    meta = plex_get(f"/library/metadata/{rating_key}")["MediaContainer"]["Metadata"][0]
    part = meta["Media"][0]["Part"][0]
    server_ip = os.environ.get("SERVER_IP", "192.168.1.201")
    tok = TOKEN
    params = urllib.parse.urlencode({
        "path": f"/library/metadata/{rating_key}",
        "mediaIndex": 0, "partIndex": 0, "protocol": "hls",
        "fastSeek": 1, "directPlay": 0, "directStream": 1,
        "subtitleSize": 100, "audioBoost": 100,
        "location": "lan", "maxVideoBitrate": 12000, "hasMDE": 1,
        "session": "ipadwall" + str(int(time.time())),
        "X-Plex-Session-Identifier": "ipad-wall-cast",
        "X-Plex-Platform": "Chromecast",
        "X-Plex-Client-Identifier": "ipad-wall-cast",
        "X-Plex-Token": tok})
    stream = (f"http://{server_ip}:32400"
              f"/video/:/transcode/universal/start.m3u8?{params}")
    ctx = ssl._create_unverified_context()
    sock = ctx.wrap_socket(socket.create_connection((ip, 8009), timeout=8),
                           server_hostname=ip)
    try:
        sock.sendall(_cast_msg("urn:x-cast:com.google.cast.tp.connection",
                               json.dumps({"type": "CONNECT"})))
        sock.sendall(_cast_msg("urn:x-cast:com.google.cast.receiver",
            json.dumps({"type": "LAUNCH", "appId": "CC1AD845", "requestId": 1})))
        transport = None
        deadline = time.time() + 20
        sock.settimeout(5)
        while time.time() < deadline and not transport:
            try:
                payload = _cast_recv(sock)
            except socket.timeout:
                continue
            try:
                msg = json.loads(payload)
            except Exception:
                continue
            apps = msg.get("status", {}).get("applications", [])
            for app in apps:
                if app.get("appId") == "CC1AD845":
                    transport = app.get("transportId")
        if not transport:
            return False, "Kitchen stick would not open the cast player"
        sock.sendall(_cast_msg("urn:x-cast:com.google.cast.tp.connection",
                               json.dumps({"type": "CONNECT"}), dest=transport))
        load = {"type": "LOAD", "requestId": 2, "autoplay": True,
                "media": {"contentId": stream,
                          "contentType": "application/x-mpegURL",
                          "streamType": "BUFFERED",
                          "metadata": {"metadataType": 0, "title": title}}}
        sock.sendall(_cast_msg("urn:x-cast:com.google.cast.media",
                               json.dumps(load), dest=transport))
        time.sleep(2)
        return True, "Casting to the kitchen TV"
    finally:
        try:
            sock.close()
        except Exception:
            pass


UPDATE_URL = os.environ.get(
    "WALL_UPDATE_URL",
    "https://raw.githubusercontent.com/Sparky1126/ipad-wall/main/server.py")
def self_update():
    """Check GitHub for a newer server.py; if found, swap and restart."""
    try:
        req = urllib.request.Request(UPDATE_URL + "?t=" + str(int(time.time())),
                                     headers={"User-Agent": "ipad-wall"})
        with urllib.request.urlopen(req, timeout=10) as r:
            new = r.read()
        me = os.path.abspath(__file__)
        if new and new != open(me, "rb").read() and b"iPad wall" in new:
            compile(new, me, "exec")  # only accept code that parses
            open(me + ".bak", "wb").write(open(me, "rb").read())
            open(me, "wb").write(new)
            print("Updated from GitHub, restarting...")
            os.execv(sys.executable, [sys.executable, me])
    except Exception as e:
        print("Update check skipped:", e)

class H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass
    def send_json(self, obj, code=200):
        body = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers(); self.wfile.write(body)
    def do_GET(self):
        u = urllib.parse.urlparse(self.path)
        if u.path == "/":
            body = PAGE.encode()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers(); self.wfile.write(body)
        elif u.path == "/api/link":
            try:
                pin = plex_tv("POST", "/api/v2/pins?strong=false")
                self.send_json({"id": pin["id"], "code": pin["code"]})
            except Exception as e:
                self.send_json({"error": str(e)}, 502)
        elif u.path == "/api/link/check":
            pin_id = urllib.parse.parse_qs(u.query).get("id", [""])[0]
            try:
                pin = plex_tv("GET", f"/api/v2/pins/{pin_id}")
                tok = pin.get("authToken")
                if tok:
                    open(TOKEN_FILE, "w").write(tok)
                self.send_json({"linked": bool(tok)})
            except Exception as e:
                self.send_json({"error": str(e)}, 502)
        elif u.path == "/link":
            body = LINK_PAGE.encode()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers(); self.wfile.write(body)
        elif u.path == "/api/players":
            self.send_json({"players": find_players() if TOKEN else []})
        elif u.path == "/api/devices":
            devs = []
            for url in ("https://plex.tv/api/v2/resources?includeHttps=1&includeRelay=1&includeIPv6=0",
                        "https://plex.tv/pms/resources.xml?includeHttps=1&includeRelay=1",
                        "https://plex.tv/api/resources?includeHttps=1&includeRelay=1"):
                try:
                    req = urllib.request.Request(url, headers={
                        "X-Plex-Token": TOKEN,
                        "X-Plex-Client-Identifier": "ipad-wall",
                        "X-Plex-Product": "Plex Web", "X-Plex-Version": "4.0",
                        "X-Plex-Platform": "Chrome", "X-Plex-Device": "Windows"})
                    with urllib.request.urlopen(req, timeout=10) as r:
                        root = ET.fromstring(r.read())
                    devs.append({"url": url.split("?")[0],
                                 "count": len(root.findall("Device"))})
                    if root.findall("Device"):
                        break
                except Exception as e:
                    devs.append({"url": url.split("?")[0], "error": str(e)})
                    root = ET.Element("x")
            try:
                for d in root.findall("Device"):
                    devs.append({"name": d.get("name"), "product": d.get("product"),
                                 "platform": d.get("platform"),
                                 "provides": d.get("provides"),
                                 "lastSeenAt": d.get("lastSeenAt"),
                                 "connections": [{"uri": c.get("uri"),
                                                  "local": c.get("local")}
                                                 for c in d.findall("Connection")]})
            except Exception as e:
                devs = [{"error": str(e)}]
            self.send_json({"devices": devs})
        elif u.path == "/api/probe":
            tv_ip = os.environ.get("TV_IP", "192.168.1.246")
            out = []
            for port in (32500, 32400, 8008, 8009, 45409, 9080):
                for path in ("/resources", "/player/timeline/poll?commandID=1&wait=0", "/"):
                    try:
                        req = urllib.request.Request(f"http://{tv_ip}:{port}{path}",
                            headers={"X-Plex-Client-Identifier": "ipad-wall"})
                        with urllib.request.urlopen(req, timeout=3) as r:
                            out.append({"port": port, "path": path, "status": r.status,
                                        "body": r.read(200).decode("utf-8", "ignore")})
                    except Exception as e:
                        out.append({"port": port, "path": path, "error": str(e)})
            self.send_json({"probe": out})
        elif u.path == "/api/findlg":
            found = []
            try:
                msg = (b"M-SEARCH * HTTP/1.1\r\nHOST: 239.255.255.250:1900\r\n"
                       b'MAN: "ssdp:discover"\r\nMX: 2\r\n'
                       b"ST: urn:lge-com:service:webos-second-screen:1\r\n\r\n")
                sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
                sock.settimeout(0.5)
                sock.sendto(msg, ("239.255.255.250", 1900))
                end = time.time() + 3
                while time.time() < end:
                    try:
                        data, addr = sock.recvfrom(4096)
                    except socket.timeout:
                        continue
                    found.append({"ip": addr[0],
                                  "reply": data.decode("utf-8", "ignore")[:500]})
                sock.close()
            except Exception as e:
                found = [{"error": str(e)}]
            self.send_json({"found": found})
        elif u.path == "/api/programme":
            cat = urllib.parse.parse_qs(u.query).get("category", ["all"])[0]
            self.send_json({"programme": programme(None, 4, cat) if TOKEN else []})
        elif u.path == "/api/state":
          try:
            playing = now_playing()
            film = playing or daily_pick()
            self.send_json({"mode": "playing" if playing else "daily", "film": film,
                            "coming": daily_pick(1) if TOKEN else None,
                            "programme": programme(film["ratingKey"], 4) if TOKEN else []})
          except Exception as e:
            import traceback; traceback.print_exc()
            self.send_json({"error": str(e)}, 500)
        elif u.path == "/poster":
            path = urllib.parse.parse_qs(u.query).get("path", [""])[0]
            url = (PLEX + "/photo/:/transcode?width=768&height=1152&minSize=1&upscale=1&url="
                   + urllib.parse.quote(path, safe=""))
            req = urllib.request.Request(url, headers={"X-Plex-Token": TOKEN})
            try:
                with urllib.request.urlopen(req, timeout=15) as r:
                    data = r.read()
                self.send_response(200)
                self.send_header("Content-Type", "image/jpeg")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers(); self.wfile.write(data)
            except Exception:
                self.send_response(502); self.end_headers()
        else:
            self.send_response(404); self.end_headers()
    def do_POST(self):
        if urllib.parse.urlparse(self.path).path == "/api/play":
            n = int(self.headers.get("Content-Length", 0))
            data = json.loads(self.rfile.read(n) or b"{}")
            ok, msg = play(str(data.get("ratingKey", "")), data.get("target"))
            self.send_json({"ok": ok, "message": msg})
        else:
            self.send_response(404); self.end_headers()

if __name__ == "__main__":
    self_update()
    def _hourly():
        while True:
            time.sleep(3600); self_update()
    threading.Thread(target=_hourly, daemon=True).start()
    print(f"iPad wall on http://0.0.0.0:{PORT}  Plex={PLEX}  demo={not TOKEN}")
    ThreadingHTTPServer(("0.0.0.0", PORT), H).serve_forever()
