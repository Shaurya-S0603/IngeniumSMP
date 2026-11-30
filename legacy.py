"""Private account links and legacy reward state."""
import asyncio
import contextlib
import datetime
import hashlib
import json
import re
import secrets
import time
import uuid
from pathlib import Path
import discord
from discord import app_commands

NAME=re.compile(r"[A-Za-z0-9_]{1,16}\Z")
AFK={"afk_creeper","afk_mob","afk_cobble"}
KICK=json.dumps({"text":"THE FIRST AGE HAS ENDED\n\nThe world will never be the same.\n\nCOMING NEXT\n\nINGENIUM II\nAGE OF ASCENSION\n\nNew threats. New adventures. New legends.","color":"gold","bold":True})
ADV={
"first_age":("The First Age","Played during Season I.","shield"),
"last_gathering":("The Last Gathering","Attended the Season I finale.","firework_rocket"),
"survivor_shattering":("Survivor of the Shattering","Reached the final boss without dying.","totem_of_undying"),
"slayer_oblivion":("Slayer of Oblivion","Participated in defeating the Harbinger of Oblivion.","nether_star"),
"legacy_eternal":("Legacy Eternal","Survived the entire finale without dying.","heart_of_the_sea")}
def valid_name(name):
    return bool(NAME.fullmatch(name)) and name.lower() not in AFK
def offline_id(name):
    return str(uuid.UUID(bytes=hashlib.md5(("OfflinePlayer:"+name).encode()).digest(),version=3))

class Legacy:
    def __init__(self,host,root):
        self.host=host
        self.path=Path(root)/"private_state"/"legacy.json"
        self.data=json.loads(self.path.read_text(encoding="utf-8")) if self.path.exists() else {"links":{},"finale":None}
        self.pending={}
        self.online=set()
    def save(self):
        self.path.parent.mkdir(parents=True,exist_ok=True)
        tmp=self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.data,indent=2)+"\n",encoding="utf-8")
        tmp.replace(self.path)
    def request(self,uid,name):
        if not self.host.cfg.get("link_auth_verified"):
            return "Staff must verify EasyAuth blocks unauthenticated chat and preserves offline UUIDs before enabling linking."
        if self.host.event.active or self.data.get("finale"):
            return "Link registry frozen for finale. Contact staff."
        if not valid_name(name): return "Invalid or reserved Minecraft username."
        if str(uid) in self.data["links"] or any(n.lower()==name.lower() for n in self.data["links"].values()):
            return "Account already linked. Contact staff for changes."
        now=time.monotonic()
        self.pending={k:v for k,v in self.pending.items() if v[2]>now and v[0]!=str(uid)}
        code=secrets.token_hex(8)
        self.pending[code]=(str(uid),name,now+300)
        return "Log in with EasyAuth, then type !link "+code+" in Minecraft chat within 5 minutes. Do not share it. Minecraft itself may log or display the code."
    def accept_chat(self,name,msg):
        if not msg.strip().lower().startswith("!link"): return False
        parts=msg.strip().split()
        if len(parts)!=2 or self.host.event.active or self.data.get("finale") or not self.host.cfg.get("link_auth_verified"): return True
        entry=self.pending.get(parts[1])
        if not entry or entry[1]!=name or entry[2]<time.monotonic(): return True
        uid=entry[0]
        if uid in self.data["links"] or any(n.lower()==name.lower() for n in self.data["links"].values()): return True
        self.data["links"][uid]=name
        try: self.save()
        except Exception:
            del self.data["links"][uid]
            raise
        self.pending.pop(parts[1],None)
        asyncio.create_task(self.notify(name))
        return True
    async def notify(self,name):
        with contextlib.suppress(Exception):
            await self.host.command("tellraw "+name+' {"text":"Ingenium Discord account linked successfully.","color":"green"}')
    def linked_names(self):
        return sorted(set(self.data["links"].values()))
    def record(self,participants,reached,slayers,survivors):
        if self.data.get("finale"): raise RuntimeError("Finale record already exists.")
        roster={}
        for name in sorted(participants):
            awards=["first_age","last_gathering"]
            if name in reached: awards.append("survivor_shattering")
            if name in slayers: awards.append("slayer_oblivion")
            if name in survivors: awards.append("legacy_eternal")
            roster[name]={"uuid":offline_id(name),"advancements":awards,"survivor":name in survivors}
        veterans={}
        world=self.path.parent.parent/"server"/"world"
        for name in self.linked_names():
            uid=offline_id(name)
            if name not in roster and any((world/folder/(uid+".dat")).is_file() for folder in ("players/data","playerdata")):
                veterans[name]={"uuid":uid,"advancements":["first_age"],"survivor":False,"participant":False}
        self.data["finale"]={"participants":roster,"veterans":veterans,"recorded_utc":datetime.datetime.now(datetime.timezone.utc).isoformat()}
        try: self.save()
        except Exception:
            self.data["finale"]=None
            raise
    async def roles(self,guild):
        finale=self.data.get("finale")
        if not finale: return "No recorded finale."
        me=guild.me
        if not me or not me.guild_permissions.manage_roles: return "Grant Manage Roles and put bot above legacy roles."
        roles={}
        for name in ("The First Age","Legacy Eternal"):
            role=discord.utils.get(guild.roles,name=name)
            if role is None: role=await guild.create_role(name=name,permissions=discord.Permissions.none())
            if role.managed or role>=me.top_role or role.permissions.value: return "Unsafe role configuration; review role permissions and hierarchy."
            roles[name]=role
        count=0
        for uid,name in self.data["links"].items():
            entry=finale["participants"].get(name)
            if not entry: continue
            try:
                member=await guild.fetch_member(int(uid))
                await member.add_roles(roles["The First Age"],*([roles["Legacy Eternal"]] if entry["survivor"] else []))
                count+=1
            except (discord.NotFound,discord.Forbidden): continue
        return f"Roles assigned to {count} linked members."

def install_legacy_commands(tree,h,staff):
    link=app_commands.Group(name="link",description="Link Minecraft and Discord",guild_only=True)
    season=app_commands.Group(name="season",description="Legacy rewards",guild_only=True,default_permissions=discord.Permissions(administrator=True))
    tree.add_command(link)
    tree.add_command(season)
    async def answer(i,msg): await i.response.send_message(msg,ephemeral=True,allowed_mentions=discord.AllowedMentions.none())
    @link.command(name="request",description="Request a one-time Minecraft account link")
    async def request(i:discord.Interaction,minecraft_name:str):
        await answer(i,h.legacy.request(i.user.id,minecraft_name) if i.guild_id==h.cfg["guild_id"] else "Not authorized.")
    @link.command(name="status",description="Check your linked Minecraft account")
    async def status(i:discord.Interaction):
        await answer(i,("Linked: "+h.legacy.data["links"].get(str(i.user.id),"not linked")) if i.guild_id==h.cfg["guild_id"] else "Not authorized.")
    @season.command(name="rewards",description="Inspect recorded reward eligibility")
    async def rewards(i:discord.Interaction):
        if not staff(i): return await answer(i,"Not authorized.")
        data=h.legacy.data.get("finale")
        await answer(i,("\n".join(n+": "+("Legacy Eternal + shield + trim + hearts" if e["survivor"] else "The First Age shield") for n,e in data["participants"].items())[:1800] or "No participants.") if data else "No recorded finale.")
    @season.command(name="roles",description="Apply Discord legacy roles")
    async def roles(i:discord.Interaction):
        if not staff(i): return await answer(i,"Not authorized.")
        await i.response.defer(ephemeral=True,thinking=True)
        try: result=await h.legacy.roles(i.guild)
        except discord.HTTPException: result="Role operation failed; review permissions."
        await i.followup.send(result,ephemeral=True)
