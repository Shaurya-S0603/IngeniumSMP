"""Ingenium I finale. Vanilla Java commands via the existing local supervisor.

Never teleports players, clears inventories, resets dimensions, or installs packs.
An explicit remote, expendable Overworld arena is required for real Wither combat.
"""
import asyncio
import contextlib
import json
import re
import uuid
from pathlib import Path

import discord
from discord import app_commands
from legacy import KICK, valid_name

# All coordinates are integer, locally configured, and never interpolated from raw command text.
WAVES = (
    ("THE FALLEN", ("zombie", "zombie", "skeleton", "skeleton", "pillager")),
    ("THE INVASION", ("ravager", "blaze", "blaze", "wither_skeleton", "wither_skeleton")),
    ("THE HARBINGER OF OBLIVION", ("wither",)),
)
AFK_NAMES = ("AFK_Creeper", "AFK_Mob", "AFK_Cobble")
OFFSETS = ((-7,-7),(7,-7),(-7,7),(7,7),(0,-9))


def component(text, color="gold"):
    return json.dumps({"text": text, "color": color, "bold": True}, ensure_ascii=True)


def validate_arena(value):
    if not isinstance(value, dict) or any(type(value.get(k)) is not int for k in ("x","y","z")):
        raise ValueError("Set arena coordinates first with /event setup.")
    x,y,z=(value[k] for k in ("x","y","z"))
    if abs(x)>29999900 or abs(z)>29999900 or not -60<=y<=300:
        raise ValueError("Arena coordinates are outside the supported Overworld range.")
    return x,y,z


def mob_command(kind, x, y, z, tag, individual):
    if kind not in {mob for _, mobs in WAVES for mob in mobs}:
        raise ValueError("Unknown event mob")
    nbt='Tags:["'+tag+'","'+individual+'"],PersistenceRequired:1b'
    if kind=="wither":
        nbt=nbt.replace(']',',"ingenium_s1_boss"]',1)
        nbt+=',CustomName:{text:"The Harbinger of Oblivion",color:"dark_red"},CustomNameVisible:1b,attributes:[{id:"minecraft:max_health",base:600.0d}],Health:600.0f'
    elif kind in ("zombie","skeleton","pillager","wither_skeleton"):
        nbt+=',equipment:{head:{id:"minecraft:iron_helmet",count:1},chest:{id:"minecraft:iron_chestplate",count:1}}'
    return f'execute in minecraft:overworld run summon minecraft:{kind} {x} {y} {z} {{{nbt}}}'


class EventCancelled(Exception):
    pass


class AllEliminated(EventCancelled):
    pass


class SeasonEvent:
    def __init__(self, host, config_path):
        self.host=host
        self.config_path=Path(config_path)
        self.task=None
        self.cancel=asyncio.Event()
        self.phase="Idle"
        self.detail=""
        self.proc=None
        self.arena=None
        self.tag=None
        self.objective=None
        self.probes={}
        self.cleanup_needed=False
        self.roster=set(); self.dead=set(); self.withdrawn=set(); self.reached=set(); self.slayers=set(); self.survivors=set()
        self.death_objective=None
        self.tracking=False

    @property
    def active(self):
        return self.task is not None and not self.task.done()

    def persist(self, **changes):
        cfg=dict(self.host.cfg)
        cfg.update(changes)
        tmp=self.config_path.with_suffix(".event.tmp")
        tmp.write_text(json.dumps(cfg,indent=2)+"\n",encoding="utf-8")
        tmp.replace(self.config_path)
        self.host.cfg.update(changes)

    def configure(self,x,y,z):
        if self.active or self.host.maintenance.locked():
            return "Host busy; configuration unchanged."
        validate_arena(dict(x=x,y=y,z=z))
        self.persist(event_arena=dict(x=x,y=y,z=z))
        return f"Arena set to Overworld {x}, {y}, {z}. Verify an open combat floor, safe perimeter and backup before triggering."

    def observe(self,line):
        # Console feedback is separate from relayed player chat. Random score holders
        # prevent stale output from satisfying a new probe. Fail closed on format changes.
        if not re.match(r"^\[[^\]]+\].*(?:INFO|Server thread)",line):
            return
        body=line.rsplit("]: ",1)[-1].strip()
        m=re.fullmatch(r"Set \[?(ie[0-9a-f]{12})\]? for \[?(#p[0-9a-f]{16})\]? to ([01])",body)
        if not m:
            alt=re.fullmatch(r"Set \[?(#p[0-9a-f]{16})\]? for \[?(ie[0-9a-f]{12})\]? to ([01])",body)
            if not alt: return
            holder,objective,value=alt.groups()
        else:
            objective,holder,value=m.groups()
        future=self.probes.get(holder)
        if objective==self.objective and future is not None and not future.done():
            future.set_result(value=="1")

    def check(self):
        if self.cancel.is_set() or self.host.closing:
            raise EventCancelled("Cancelled by staff or host shutdown.")
        if not self.host.ready or self.host.proc is not self.proc or self.proc is None or self.proc.returncode is not None:
            raise EventCancelled("Minecraft stopped or restarted during event.")

    async def send(self,cmd):
        self.check()
        await self.host.command(cmd)

    async def pause(self,seconds):
        end=asyncio.get_running_loop().time()+seconds
        while True:
            self.check()
            if self.tracking: await self.scan_deaths()
            remaining=end-asyncio.get_running_loop().time()
            if remaining<=0: break
            try: await asyncio.wait_for(self.cancel.wait(),timeout=min(2,remaining))
            except asyncio.TimeoutError: pass
        self.check()

    def position(self):
        x,y,z=self.arena
        return f"execute in minecraft:overworld positioned {x} {y} {z}"

    def participants(self,radius=40):
        exclusions="".join(",name=!"+name for name in AFK_NAMES)
        return f"@a[distance=..{radius},gamemode=!spectator,gamemode=!creative{exclusions}"+(",tag=igen_participant" if self.tracking else "")+"]"

    async def probe(self,selector=None,condition_expr=None):
        """Check existence with an explicit yes/no server-console acknowledgement."""
        self.check()
        holder="#p"+uuid.uuid4().hex[:16]
        future=asyncio.get_running_loop().create_future()
        self.probes[holder]=future
        try:
            for condition,score in (("if",1),("unless",0)):
                expr=condition_expr or f"entity {selector}"
                await self.send(f"{self.position()} {condition} {expr} run scoreboard players set {holder} {self.objective} {score}")
            return await asyncio.wait_for(future,timeout=12)
        except asyncio.TimeoutError as exc:
            raise EventCancelled("Minecraft command feedback could not be verified; inspect console. No victory or shutdown assumed.") from exc
        finally:
            self.probes.pop(holder,None)
            if self.host.proc is self.proc and self.proc.returncode is None:
                with contextlib.suppress(Exception):
                    await self.host.command(f"scoreboard players reset {holder} {self.objective}")

    async def announce(self,text,color="gold",title=None,subtitle=None):
        await self.send("tellraw @a "+component("[INGENIUM] "+text,color))
        if title:
            await self.send("title @a times 10 80 20")
            if subtitle:
                await self.send("title @a subtitle "+component(subtitle,color))
            await self.send("title @a title "+component(title,color))
        print("[EVENT] "+text,flush=True)
        await self.host.send_channel("status_channel_id",text)

    def on_join(self,name):
        if self.active and self.tracking and (name not in self.roster or name in self.dead or name in self.withdrawn):
            asyncio.create_task(self.kick(name))

    def on_leave(self,name):
        if self.active and self.tracking and name in self.roster and name not in self.dead:
            self.withdrawn.add(name)

    async def kick(self,name):
        if valid_name(name) and self.active and self.host.proc is self.proc:
            with contextlib.suppress(Exception):
                await self.host.command("kick "+name+" "+KICK)

    async def scan_deaths(self):
        for name in sorted(self.roster-self.dead):
            if await self.probe(condition_expr=f"score {name} {self.death_objective} matches 1.."):
                self.dead.add(name)
                await self.send(f"tag @a[name={name}] remove igen_participant")
                await self.kick(name)
        for name in (self.dead|self.withdrawn)&self.host.legacy.online:
            await self.kick(name)

    async def alive(self):
        await self.scan_deaths()
        out=set()
        for name in sorted(self.roster-self.dead-self.withdrawn):
            if await self.probe(f"@a[name={name},distance=..40,tag=igen_participant,gamemode=!creative,gamemode=!spectator]"):
                out.add(name)
        return out

    async def require_players(self):
        if self.tracking and not await self.alive():
            if not self.roster-self.dead-self.withdrawn:
                raise AllEliminated("All participants eliminated or disconnected.")
            raise EventCancelled("Remaining players left the arena.")
        if not self.tracking and not await self.probe(self.participants()):
            raise EventCancelled("No eligible survival/adventure players near the arena.")

    async def wave(self,index,name,mobs):
        self.phase=f"Act III / Wave {index}: {name}"
        await self.require_players()
        if index==3:
            self.reached=await self.alive()
        await self.announce(f"Wave {index}: {name}","red",name,"Stand together.")
        x,y,z=self.arena
        for i,kind in enumerate(mobs):
            dx,dz=(0,0) if kind=="wither" else OFFSETS[i]
            individual=self.tag+"_"+str(index)+"_"+str(i)
            await self.send(mob_command(kind,x+dx,y,z+dz,self.tag,individual))
            if not await self.probe(f"@e[tag={individual}]"):
                raise EventCancelled(f"Could not verify spawn of {kind}. No victory assumed.")
        # Require nearby participants throughout, and stop rather than pretend a timeout is victory.
        deadline=asyncio.get_running_loop().time()+ (480 if index==3 else 300)
        while True:
            await self.pause(5)
            await self.require_players()
            if not await self.probe(f"@e[tag={self.tag}]"):
                if index==3:
                    if not await self.probe(condition_expr="score #boss igen_boss matches 1"):
                        raise EventCancelled("Boss disappeared without confirmed participant kill.")
                    self.slayers=await self.alive()
                break
            if asyncio.get_running_loop().time()>=deadline:
                raise EventCancelled(f"{name} exceeded the combat time limit.")
        await self.announce(f"Wave {index} cleared!","green")
        await self.pause(8)

    async def cleanup(self):
        if self.host.proc is not self.proc or self.proc is None or self.proc.returncode is not None:
            return
        if self.tag:
            with contextlib.suppress(Exception):
                await self.host.command(f"execute in minecraft:overworld run kill @e[tag={self.tag}]")
        if self.objective:
            with contextlib.suppress(Exception):
                await self.host.command(f"scoreboard objectives remove {self.objective}")
        if self.death_objective:
            with contextlib.suppress(Exception):
                await self.host.command(f"scoreboard objectives remove {self.death_objective}")
        with contextlib.suppress(Exception):
            await self.host.command("tag @a remove igen_participant")

    def trigger(self):
        if self.active or self.host.maintenance.locked():
            return "An event or maintenance operation is already running."
        if self.host.closing or not self.host.ready or not self.host.proc or self.host.proc.returncode is not None:
            return "Minecraft must be online and ready."
        if self.host.cfg.get("event_s1_complete"):
            return "Season I finale is already recorded as complete."
        if self.host.legacy.data.get("finale"):
            return "Finale record already exists. Review /season rewards."
        if not self.host.cfg.get("link_auth_verified") or not self.host.legacy.linked_names():
            return "Verify EasyAuth and link participating accounts before the finale."
        self.arena=validate_arena(self.host.cfg.get("event_arena"))
        self.proc=self.host.proc
        self.cancel=asyncio.Event()
        self.tag="ingenium_s1_"+uuid.uuid4().hex[:12]
        self.objective="ie"+uuid.uuid4().hex[:12]
        self.phase="Preparing"
        self.detail=""
        self.roster=set(); self.dead=set(); self.withdrawn=set(); self.reached=set(); self.slayers=set(); self.survivors=set()
        self.death_objective="id"+uuid.uuid4().hex[:12]
        self.tracking=False
        self.task=asyncio.create_task(self.run(),name="ingenium-season-finale")
        return "Season I finale triggered. Gather at the arena; /event status or /event cancel are available."

    def request_cancel(self):
        if not self.active:
            return "No event is running."
        self.cancel.set()
        return "Cancellation requested. Cleanup will be attempted; no finale shutdown will be initiated after cancellation."

    async def close(self):
        if self.active:
            self.cancel.set()
            await self.task

    async def run(self):
        async with self.host.maintenance:
            try:
                self.check()
                await self.send(f"scoreboard objectives add {self.objective} dummy")
                await self.send(f"scoreboard objectives add {self.death_objective} deathCount")
                await self.send("scoreboard players set #boss igen_boss 0")
                await self.send("tag @a remove igen_participant")
                for name in self.host.legacy.linked_names():
                    if await self.probe(f"@a[name={name},distance=..40,gamemode=!creative,gamemode=!spectator]"):
                        self.roster.add(name)
                        await self.send(f"scoreboard players set {name} {self.death_objective} 0")
                        await self.send(f"advancement revoke {name} only ingenium:boss_proof")
                        await self.send(f"tag {name} add igen_participant")
                if not self.roster: raise EventCancelled("No linked players at the arena.")
                self.tracking=True
                for name in self.host.legacy.online-self.roster:
                    if valid_name(name): await self.kick(name)
                defeated=False
                try:
                    await self.require_players()
                    x,y,z=self.arena
                    self.phase="Act I / The Last Gathering"
                    await self.announce(f"The Last Gathering begins. Meet at {x}, {y}, {z} in the Overworld. Take your final Season I screenshots.","gold","THE LAST GATHERING","Every legend has a beginning.")
                    await self.pause(480)
                    await self.announce("Two minutes until the Shattering. Finish your celebration.")
                    await self.pause(120)
                    self.phase="Act II / The Shattering"
                    await self.require_players()
                    await self.announce("The boundaries between dimensions are collapsing.","dark_red","THE SHATTERING","The Nether is stirring. The End is watching.")
                    await self.send(f"{self.position()} run playsound minecraft:entity.lightning_bolt.thunder master {self.participants(64)} ~ ~ ~ 1 0.8")
                    await self.send(f"{self.position()} run particle minecraft:portal ~ ~2 ~ 5 2 5 0.3 100 force {self.participants(64)}")
                    await self.pause(240)
                    await self.announce("One minute until the Last Stand. Enter the arena with combat gear.","red")
                    await self.pause(60)
                    for index,(name,mobs) in enumerate(WAVES,1):
                        await self.wave(index,name,mobs)
                    defeated=True
                except AllEliminated:
                    await self.announce("The First Age has fallen. No survivors.","dark_red")
                self.phase="Act IV / The Final Shutdown"
                if defeated:
                    self.survivors=await self.alive() & self.slayers
                    await self.announce("The Harbinger has fallen. Legacy rewards carry into Season II.","gold","VICTORY","Legacy Eternal")
                await self.send(f"{self.position()} run particle minecraft:firework ~ ~3 ~ 4 3 4 0.2 100 force {self.participants(64)}")
                await self.pause(45)
                await self.announce("Every ending is a new beginning.","gold","THE FIRST AGE HAS ENDED","The world will never be the same.")
                await self.pause(10)
                await self.announce("New threats. New adventures. New legends.","red","INGENIUM II","AGE OF ASCENSION")
                for seconds in (10,5,4,3,2,1):
                    await self.announce(f"Season I shutdown in {seconds} seconds.","gold")
                    await self.pause(5 if seconds==10 else 1)
                await self.send("save-all flush")
                await self.pause(3)
                if defeated:
                    self.survivors &= await self.alive()
                await self.cleanup()
                self.check()
                self.host.legacy.record(self.roster,self.reached,self.slayers,self.survivors)
                # Host.stop clears desired state, preventing crash recovery from undoing shutdown.
                result=await self.host.stop()
                if self.proc.returncode!=0:
                    raise EventCancelled("Java shutdown was not confirmed clean; inspect host console.")
                self.persist(event_s1_complete=True,autostart=False)
                self.phase="Complete"
                self.detail="Season I stopped cleanly. Install/test Season II content and use /start when ready. "+result
                await self.host.send_channel("status_channel_id","Season I has ended. Ingenium II: Age of Ascension awaits.")
                if self.host.bot:
                    guild=self.host.bot.get_guild(int(self.host.cfg["guild_id"]))
                    if guild:
                        try:
                            print("[EVENT]",await self.host.legacy.roles(guild),flush=True)
                        except Exception as exc:
                            print("[EVENT] Role assignment deferred; use /season roles:",exc,flush=True)
            except (EventCancelled,Exception) as exc:
                self.phase="Aborted"
                self.detail=str(exc)
                print("[EVENT] Aborted:",exc,flush=True)
                await self.cleanup()
                if self.host.proc is self.proc and self.proc is not None and self.proc.returncode is None and not self.host.closing:
                    with contextlib.suppress(Exception):
                        await self.host.command("tellraw @a "+component("[INGENIUM] Event halted by staff or a safety check.","yellow"))
                await self.host.send_channel("status_channel_id","Season event halted; staff should check /event status.")
            finally:
                self.tracking=False
                self.probes.clear()

    def status(self):
        return f"{self.phase}\n{self.detail}"[:1800] if self.detail else self.phase


def install_event_commands(tree,host,staff):
    group=app_commands.Group(name="event",description="Season I finale controls (owner/admin)",default_permissions=discord.Permissions(administrator=True),guild_only=True)
    tree.add_command(group)

    async def respond(i,action):
        if not staff(i):
            await i.response.send_message("Not authorized.",ephemeral=True)
            return
        try:
            result=action()
        except (ValueError,OSError) as exc:
            result=str(exc)
        await i.response.send_message(result,ephemeral=True,allowed_mentions=discord.AllowedMentions.none())

    @group.command(name="setup",description="Set remote, expendable Overworld combat arena center")
    @app_commands.describe(confirm="Confirm the arena can be damaged by a real Wither")
    async def setup(i:discord.Interaction,x:int,y:int,z:int,confirm:bool):
        await respond(i,lambda:host.event.configure(x,y,z) if confirm else "Choose a remote, expendable arena and explicitly confirm.")

    @group.command(name="trigger",description="Begin the Season I finale and shutdown sequence")
    async def trigger(i:discord.Interaction):
        await respond(i,host.event.trigger)

    @group.command(name="status",description="View the current finale phase privately")
    async def status(i:discord.Interaction):
        await respond(i,host.event.status)

    @group.command(name="survivors",description="View current survival eligibility")
    async def survivors(i:discord.Interaction):
        await respond(i,lambda: "Eligible so far: "+(", ".join(sorted(host.event.roster-host.event.dead-host.event.withdrawn)) or "none")+"\nEliminated: "+(", ".join(sorted(host.event.dead)) or "none"))

    @group.command(name="cancel",description="Abort the finale and attempt event-mob cleanup")
    async def cancel(i:discord.Interaction):
        await respond(i,host.event.request_cancel)
