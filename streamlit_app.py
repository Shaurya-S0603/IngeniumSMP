"""Ingenium SMP public dashboard. Read-only Minecraft status and community hub."""
from pathlib import Path
from datetime import datetime, timezone
from html import escape
import base64
import mimetypes
import streamlit as st
from mcstatus import JavaServer

ROOT = Path(__file__).resolve().parent
ASSETS = ROOT / "assets"
CURRENT_ADDRESS = "wap-mojo.tun.ply.gg:9350"
CURRENT_IP = "147.185.221.220"
SEASON_II_LAUNCH = datetime(2026, 12, 16, 10, 0, tzinfo=timezone.utc)  # 15:30 IST / 18:00 SGT

st.set_page_config(page_title="Ingenium SMP | Age of Ascension", page_icon="🔥", layout="wide")

def setting(key, default=""):
    try:
        return str(st.secrets.get(key, default)).strip() or default
    except Exception:
        return default

address = setting("server_address", CURRENT_ADDRESS)
# Migrate the retired endpoint even if the old Cloud secret has not been edited.
if address.lower().rstrip(".") in {"wap-sane.tun.ply.gg", "wap-sane.tun.ply.gg:9350", "147.185.221.217:9350", "wap-mojo.tun.ply.gg"}:
    address = CURRENT_ADDRESS
invite = setting("discord_invite", "https://discord.gg/2g6tmVde59")
if not invite.startswith(("https://discord.gg/", "https://discord.com/invite/")):
    invite = "https://discord.gg/2g6tmVde59"
owner = setting("staff_owner", "Server owner")

def asset(name):
    # Prefer original PNGs when added; lightweight originals-derived WebP fallbacks are bundled.
    for ext in (".png", ".webp", ".jpg"):
        path = ASSETS / (name + ext)
        if path.is_file():
            return path
    return None

def data_uri(path):
    if not path:
        return ""
    return "data:" + (mimetypes.guess_type(path.name)[0] or "image/png") + ";base64," + base64.b64encode(path.read_bytes()).decode("ascii")

logo = asset("logo")
banner = asset("banner")
st.html(ROOT / "forge.css")

def section(anchor, kicker, title, subtitle):
    st.markdown(f'<div class="section-head" id="{anchor}"><div class="eyebrow">{kicker}</div><h2>{title}</h2><p>{subtitle}</p></div>', unsafe_allow_html=True)

st.markdown('<div class="forge-nav"><strong>◆ &nbsp; INGENIUM / THE FORGE</strong><nav aria-label="Sections"><a href="#season-ii">Season II</a><a href="#status">Live status</a><a href="#join">Join</a><a href="#world">World</a><a href="#gallery">Gallery</a><a href="#staff">Staff</a><a href="#faq">FAQ</a></nav></div>', unsafe_allow_html=True)
intro, model = st.columns([1.25, 1], vertical_alignment="center")
intro.markdown(f"""
<div class="forge-hero">
  <div><div class="eyebrow">JAVA EDITION 26.3 · VANILLA+ SURVIVAL</div>
  <h1>Forge your<br><span>own legend.</span></h1>
  <p>Ingenium SMP is a world of dramatic terrain, dangerous dimensions and community-built stories. Make your mark, block by block.</p>
  <div class="hero-actions"><a class="forge-cta primary" href="#join">Start playing ↗</a><a class="forge-cta secondary" href="{escape(invite, quote=True)}" target="_blank" rel="noopener noreferrer">Join Discord ↗</a></div>
  <div class="hero-meta">CRACKED &amp; PREMIUM · EASYAUTH · 10 PLAYER SLOTS</div></div>
</div>
""", unsafe_allow_html=True)

with model:
    if hasattr(st, "iframe"):
        st.iframe(ROOT / "blocks.html", height=420, alt="Interactive Minecraft blocks")
    else:
        st.components.v1.html((ROOT / "blocks.html").read_text(encoding="utf-8"), height=420)

# Countdown is isolated from the Minecraft status fragment. No additional network
# requests or server writes occur when it ticks.
@st.fragment(run_every="1s")
def season_countdown():
    remaining = max(0, int((SEASON_II_LAUNCH - datetime.now(timezone.utc)).total_seconds() + 0.999999))
    days, rem = divmod(remaining, 86400)
    hours, rem = divmod(rem, 3600)
    minutes, seconds = divmod(rem, 60)
    units = "".join(
        f'<div class="season-unit"><div class="season-value">{value:02d}</div><div class="season-unit-label">{label}</div></div>'
        for value, label in ((days,"Days"),(hours,"Hours"),(minutes,"Minutes"),(seconds,"Seconds"))
    )
    if remaining:
        timer = f'<div class="season-grid" role="timer" aria-label="{days} days, {hours} hours, {minutes} minutes, {seconds} seconds remaining">{units}</div>'
        heading = "THE NEXT AGE APPROACHES"
        note = "A fresh world. New threats. New adventures. New legends."
    else:
        timer = '<div class="season-note"><strong>The scheduled launch time has arrived.</strong><br>Check live server status and Discord for the actual opening.</div>'
        heading = "THE SCHEDULED LAUNCH"
        note = "A fresh world awaits. Check Discord for the latest launch announcement."
    st.markdown(f"""
    <section class="season-countdown" id="season-ii" aria-label="Season II launch countdown">
      <div class="eyebrow">{heading}</div>
      <h2>INGENIUM II</h2>
      <h3>Age of Ascension</h3>
      <div class="season-date">16 December 2026 · 15:30 IST</div>
      <div class="season-note">18:00 SGT · 10:00 UTC</div>
      {timer}
      <div class="season-note">{note}<br>Season I legacy rewards carry forward; ordinary inventories and the world reset.</div>
      <a class="forge-cta secondary" href="{escape(invite, quote=True)}" target="_blank" rel="noopener noreferrer">Follow launch announcements on Discord ↗</a>
    </section>
    """, unsafe_allow_html=True)

season_countdown()

@st.cache_data(ttl=20, show_spinner=False)
def query(endpoint):
    checked = datetime.now(timezone.utc).strftime("%d %b %Y, %H:%M:%S UTC")
    try:
        response = JavaServer.lookup(endpoint, timeout=4).status(tries=1)
        return {"state":"Online", "count":response.players.online, "max":response.players.max,
                "latency":round(response.latency), "version":response.version.name, "checked":checked}
    except Exception:
        return {"state":"Unreachable","checked":checked}

section("status", "01 / Live telemetry", "The heartbeat", "Real Minecraft status, refreshed while this page is open.")

@st.fragment(run_every="30s")
def live_status():
    if st.button("Refresh status", key="refresh-status"):
        query.clear()
    data = query(address)
    online = data["state"] == "Online"
    count = data.get("count")
    capacity = data.get("max")
    percent = max(0, min(100, round(100*count/capacity))) if online and capacity else 0
    occupancy = f'<div class="occupancy" role="progressbar" aria-label="Player slots occupied" aria-valuenow="{percent}" aria-valuemin="0" aria-valuemax="100"><span style="width:{percent}%"></span></div>' if online else ""
    status = '<span class="status-dot online"></span>Online' if online else '<span class="status-dot"></span>Unreachable'
    players = f"{count}/{capacity}" if online else "—"
    ping = f'{data["latency"]} ms' if online else "—"
    version = escape(str(data.get("version","—")))
    st.markdown(f'<div class="stat-grid"><div class="tile"><div class="label">Server</div><div class="number {"online-text" if online else ""}">{status}</div><div class="detail">Public tunnel</div></div><div class="tile"><div class="label">Players</div><div class="number">{players}</div>{occupancy}<div class="detail">Slots occupied</div></div><div class="tile"><div class="label">Latency</div><div class="number">{ping}</div><div class="detail">Dashboard → server</div></div><div class="tile"><div class="label">Version</div><div class="number">{version}</div><div class="detail">Minecraft Java</div></div></div>', unsafe_allow_html=True)
    st.caption("Last checked: "+data["checked"]+" · Refresh every 30 seconds · Latency is from the dashboard, not your device.")
    if not online:
        st.info("The server or tunnel is not responding to this dashboard. The host may be offline, restarting, or experiencing a DNS/network problem.")

live_status()

section("join", "02 / Enter the world", "Ready to play?", "No whitelist required on the updated host. Use your own username and protect it with EasyAuth.")
left,right = st.columns([1.15,1])
with left:
    with st.container(border=True):
        st.markdown("### 01 · Add the server")
        st.write("Open Minecraft Java 26.3 → Multiplayer → Add Server.")
        st.code(address, language=None)
        st.caption("Copy the hostname and explicit port. Do not use the numeric IP alone.")
        if address == CURRENT_ADDRESS:
            with st.expander("Unknown Host? Windows DNS fix"):
                st.write("Open Notepad as Administrator. Open the following file (choose All Files if needed):")
                st.code(r"C:\Windows\System32\drivers\etc\hosts", language=None)
                st.write("Append this line, then save:")
                st.code(CURRENT_IP+" wap-mojo.tun.ply.gg", language=None)
                st.code("ipconfig /flushdns", language=None)
                st.write("Restart Minecraft and join with the hostname above. This mapping must be updated if Playit changes the IP.")
with right:
    with st.container(border=True):
        st.markdown("### 02 · Secure your account")
        st.write("First join: follow the EasyAuth prompt to register.")
        st.code("/register password password", language=None)
        st.write("Returning players: log in when prompted.")
        st.code("/login password", language=None)
        st.caption("Use a unique password, never share it in Discord or chat, and keep your Minecraft username consistent.")
        st.link_button("Open the community Discord", invite)

section("world", "03 / Explore", "Beyond ordinary survival", "Three dimensions, six datapacks and endless room to build.")
packs = [
    ("🌿","Terralith","2.6.5 + 26.3","Discover new Overworld biomes, mountains and dramatic terrain."),
    ("🪨","Terralith ReStoned","1.3.1","Companion terrain enhancement for the Overworld."),
    ("🔥","Incendium Legacy","5.5.4 + 26.3","Venture into a redesigned, more dramatic Nether."),
    ("✦","Nullscape","2.0.1 + 26.3","Explore a reimagined End with varied terrain."),
    ("⛏","OreVeinMiner","3.2.0 + 26.3","Mine connected ore veins with less repetitive work."),
    ("🌲","TreeVeinMiner","4.3.2 + 26.3","Harvest trees more efficiently.")
]
st.markdown('<div class="feature-grid">'+"".join(f'<article class="tile"><div class="icon">{icon}</div><div class="label">{escape(ver)}</div><h3>{escape(name)}</h3><div class="detail">{escape(desc)}</div></article>' for icon,name,ver,desc in packs)+'</div>', unsafe_allow_html=True)
st.caption("Datapack catalogue from the original world export; enabled status is not queried live.")

section("gallery", "04 / Field notes", "Gallery", "Community builds, adventures and the artwork behind the Forge.")
gallery = ASSETS / "gallery"
shots = sorted(p for p in gallery.iterdir() if p.is_file() and p.suffix.lower() in {".png",".jpg",".jpeg",".webp"}) if gallery.is_dir() else []
if shots:
    for i in range(0,len(shots),3):
        for col,path in zip(st.columns(3),shots[i:i+3]):
            with col:
                st.image(str(path), caption=path.stem.replace("-"," ").replace("_"," ").title(), use_container_width=True)
else:
    st.markdown('<div class="tile"><div class="eyebrow">Screenshot collection</div><h3>Be the first to leave your mark.</h3><div class="detail">No gameplay screenshots have been published yet. Share your builds, discoveries and adventures in Discord #screenshots for the gallery.</div></div>', unsafe_allow_html=True)
st.markdown("#### Branding & artwork")
art = []
for path,title,desc in [(logo,"The lava crest","Official Ingenium SMP identity"),(banner,"IngeniumBot","Official Discord bot banner")]:
    if path:
        art.append(f'<article class="tile art-card"><img src="{data_uri(path)}" alt="{title}"><h3>{title}</h3><div class="detail">{desc} · Artwork, not gameplay</div></article>')
if art:
    st.markdown('<div class="feature-grid">'+"".join(art)+'</div>', unsafe_allow_html=True)

section("staff", "05 / Community", "Keepers of the Forge", "The people and tools keeping the world running.")
st.markdown(f'<div class="feature-grid"><article class="tile"><div class="icon">♛</div><div class="label">Administration</div><h3>{escape(owner)}</h3><div class="detail">Server operations, player support and community management. Contact through Discord.</div></article><article class="tile"><div class="icon">⚙</div><div class="label">Automation · not a human staff member</div><h3>IngeniumBot</h3><div class="detail">Server status, chat relay and authorized staff commands. Availability depends on the host.</div></article><article class="tile"><div class="icon">◇</div><div class="label">Community</div><h3>Players</h3><div class="detail">Builders, explorers and adventurers. Share screenshots, coordinate projects and report issues in Discord.</div></article></div>', unsafe_allow_html=True)
st.link_button("Visit Ingenium SMP Discord", invite)

section("faq", "06 / Help", "Frequently asked questions", "Everything you need to get into the world.")
for question,answer in [
    ("Can I join with cracked Minecraft?", "Yes. The server uses offline-mode with EasyAuth; both cracked and premium Java clients can join using version 26.3."),
    ("Do I need to be whitelisted?", "No, after the host has been updated to disable the whitelist. Register your own account when you first connect."),
    ("Do I need mods?", "No client gameplay mods are intended. The world enhancements are server-side."),
    ("Why does Minecraft say Unknown Host or Connection Reset?", "Use the exact hostname with its explicit port. If DNS resolution fails, follow the Windows hosts-file instructions above. Do not enter the numeric IP as the server address. If it still fails, contact staff."),
    ("Why can't I move after joining?", "EasyAuth may restrict movement until you register or log in. Follow the in-game instructions."),
    ("Is the server always online?", "The server runs on a local host. Sleep, maintenance, backups, or network interruptions may temporarily take it offline."),
    ("What if I forget my password?", "Contact an administrator privately. Never post a password in Discord or public chat.")
]:
    with st.expander(question):
        st.write(answer)

st.markdown('<div class="footer"><strong>INGENIUM SMP · THE FORGE</strong><br>Build together. Explore further. Make it yours.<br>Public read-only dashboard · Not affiliated with Mojang or Microsoft.</div>', unsafe_allow_html=True)
