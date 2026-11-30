"""Build Minecraft 26.3 legacy datapack and original resource assets."""
import datetime
import json
import os
import shutil
import struct
import uuid
import zipfile
from pathlib import Path
from legacy import ADV,valid_name,offline_id

SHIELD='minecraft:shield[minecraft:unbreakable={},minecraft:custom_name={text:"The First Age",color:"gold",italic:false},minecraft:base_color="black",minecraft:banner_patterns=[{pattern:"minecraft:gradient_up",color:"red"},{pattern:"minecraft:triangle_bottom",color:"orange"},{pattern:"minecraft:rhombus",color:"yellow"},{pattern:"minecraft:border",color:"black"}],minecraft:custom_data={ingenium_s1_shield:1b}]'
TRIM='minecraft:structure_void[minecraft:custom_name={text:"Ingenium Eternal Flame Armor Trim",color:"gold",italic:false},minecraft:item_model="ingenium:eternal_flame",minecraft:custom_data={ingenium_s1_trim:1b}]'

def js(v):
    return json.dumps(v,indent=2).encode()
def write_zip(path,files):
    path=Path(path)
    path.parent.mkdir(parents=True,exist_ok=True)
    tmp=path.with_suffix(".tmp")
    with zipfile.ZipFile(tmp,"w",zipfile.ZIP_DEFLATED) as z:
        for n,b in files.items(): z.writestr(n,b)
    tmp.replace(path)
    return path

def install_datapack(path,roster=None):
    files={"pack.mcmeta":js({"pack":{"description":"Ingenium Legacy","min_format":[121,0],"max_format":[121,0]}})}
    def add(p,v): files["data/"+p+".json"]=js(v)
    def fn(p,lines): files["data/ingenium/function/"+p+".mcfunction"]=("\n".join(lines)+"\n").encode()
    parents={"first_age":None,"last_gathering":"first_age","survivor_shattering":"last_gathering","slayer_oblivion":"survivor_shattering","legacy_eternal":"slayer_oblivion"}
    for key,(title,desc,icon) in ADV.items():
        data={"display":{"icon":{"id":"minecraft:"+icon},"title":title,"description":desc,"frame":"challenge" if key=="legacy_eternal" else "task","show_toast":True,"announce_to_chat":False,"hidden":False},"criteria":{"legacy":{"trigger":"minecraft:impossible"}}}
        if parents[key]: data["parent"]="ingenium:"+parents[key]
        else: data["display"]["background"]="minecraft:gui/advancements/backgrounds/stone"
        add("ingenium/advancement/"+key,data)
    add("ingenium/advancement/boss_proof",{"criteria":{"kill":{"trigger":"minecraft:player_killed_entity","conditions":{"entity":{"type":"minecraft:entity_properties","entity":"this","predicate":{"minecraft:entity_type":"minecraft:wither","minecraft:entity_tags":{"all_of":["ingenium_s1_boss"]}}}}}},"rewards":{"function":"ingenium:boss_proof"}})
    fn("boss_proof",["execute if entity @s[tag=igen_participant] run scoreboard players set #boss igen_boss 1"])
    add("ingenium/trim_pattern/eternal_flame",{"asset_id":"ingenium:eternal_flame","description":{"text":"Ingenium Eternal Flame","color":"gold"},"decal":False})
    # Structure void is unavailable in normal survival; it acts as the unique template.
    add("ingenium/recipe/eternal_flame",{"type":"minecraft:smithing_trim","template":"minecraft:structure_void","base":"#minecraft:trimmable_armor","addition":"#minecraft:trim_materials","pattern":"ingenium:eternal_flame"})
    add("minecraft/tags/function/load",{"values":["ingenium:load"]})
    add("minecraft/tags/function/tick",{"values":["ingenium:tick"]})
    load=["scoreboard objectives add igen_boss dummy","scoreboard objectives add igen_claim dummy"]
    if roster is not None:
        load+=["team add igen_eternal","team modify igen_eternal color gold",'team modify igen_eternal prefix {text:"[Legacy Eternal] ",color:"gold"}']
    fn("load",load)
    tick=[]
    for name,e in sorted((roster or {}).items()):
        if not valid_name(name) or e["uuid"]!=offline_id(name): raise ValueError("Invalid legacy identity")
        uid=uuid.UUID(e["uuid"])
        ints=",".join(map(str,struct.unpack(">iiii",uid.bytes)))
        sel="@a[name="+name+",nbt={UUID:[I;"+ints+"]}]"
        tick.append(f"execute as {sel} unless score @s igen_claim matches 1 run function ingenium:claim/{uid.hex}")
        lines=["advancement grant @s only ingenium:"+a for a in e["advancements"] if a in ADV]
        if e.get("participant",True): lines+=["give @s "+SHIELD+" 1"]
        if e["survivor"]:
            lines+=["attribute @s minecraft:max_health modifier add ingenium:legacy_eternal 4 add_value",
                    "item replace entity @s enderchest.26 with "+TRIM+" 1",
                    "team join igen_eternal @s"]
            # Restore the named modifier if a death or another pack removed it;
            # an existing modifier fails harmlessly rather than stacking.
            tick.append(f"execute as {sel} if score @s igen_claim matches 1 unless entity @s[tag=igen_health_checked] run function ingenium:health")
        lines+=["scoreboard players set @s igen_claim 1"]
        fn("claim/"+uid.hex,lines)
    fn("health",["attribute @s minecraft:max_health modifier add ingenium:legacy_eternal 4 add_value","tag @s add igen_health_checked"])
    fn("tick",tick or ["# No Season II claims staged."])
    return write_zip(path,files)

def build_resources(path,client_jar):
    # Use the exact 26.3 vanilla palette pixels rather than guessed grayscale.
    from PIL import Image,ImageDraw
    import io
    with zipfile.ZipFile(client_jar) as z:
        palette=Image.open(io.BytesIO(z.read("assets/minecraft/textures/palettes/trim_base.png"))).convert("RGBA")
    colors=sorted({p for p in palette.getdata() if p[3]==255},key=lambda p:sum(p[:3]))
    if len(colors)<3: raise ValueError("Vanilla trim palette not found")
    files={"pack.mcmeta":js({"pack":{"description":"Ingenium Eternal Flame","min_format":[97,1],"max_format":[97,1]}})}
    def image(name,im):
        out=io.BytesIO();im.save(out,format="PNG");files[name]=out.getvalue()
    for layer in ("humanoid","humanoid_leggings"):
        im=Image.new("RGBA",(64,32))
        d=ImageDraw.Draw(im)
        for left,top,w,h in ((20,20,8,12),(32,20,8,12),(44,20,4,12),(52,20,4,12),(8,8,8,8),(24,8,8,8),(4,20,4,12),(12,20,4,12)):
            for x in range(w):
                ht=3+(x*3%5)
                for y in range(max(0,h-ht),h):
                    d.point((left+x,top+y),fill=colors[-1] if y==h-1 else colors[len(colors)//2] if y>=h-3 else colors[0])
        image("assets/ingenium/textures/trims/entity/"+layer+"/eternal_flame.png",im)
    im=Image.new("RGBA",(16,16));d=ImageDraw.Draw(im)
    d.polygon([(3,3),(12,3),(14,6),(13,13),(10,15),(5,15),(2,12),(1,6)],fill="#221515",outline="#e49a33")
    d.polygon([(5,12),(4,8),(7,9),(7,4),(10,7),(11,5),(12,10),(10,13),(7,14)],fill="#d9411e")
    d.polygon([(7,12),(7,9),(9,8),(10,11),(9,13)],fill="#ffc55b")
    image("assets/ingenium/textures/item/eternal_flame.png",im)
    files["assets/ingenium/items/eternal_flame.json"]=js({"model":{"type":"minecraft:model","model":"ingenium:item/eternal_flame"}})
    files["assets/ingenium/models/item/eternal_flame.json"]=js({"parent":"minecraft:item/generated","textures":{"layer0":"ingenium:item/eternal_flame"}})
    return write_zip(path,files)

def reset_world(host,confirm):
    if confirm!="RESET SEASON I": return "Type RESET SEASON I exactly."
    if host.event.active or host.desired or (host.proc and host.proc.returncode is None): return "Stop Minecraft completely first."
    if not host.cfg.get("event_s1_complete") or not host.legacy.data.get("finale"): return "Finale not completed and recorded."
    if host.cfg.get("season",1)!=1 or host.cfg.get("season_reset_pending"): return "Reset already performed or recovery pending."
    if not host.cfg.get("reset_auth_verified"): return "Back up EasyAuth and private_state; verify authentication storage survives reset, then set reset_auth_verified=true in config.json and restart."
    root=host.legacy.path.parent.parent
    server=root/"server";world=server/"world"
    if not (world/"level.dat").is_file(): return "Season I world missing."
    archive=root/"season_archives"/("season1-"+datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%d-%H%M%S-%f"))
    stage=server/"world-season2-staging"
    if stage.exists(): return "Staging directory exists; inspect before retry."
    stage.mkdir()
    try:
        if (world/"datapacks").is_dir(): shutil.copytree(world/"datapacks",stage/"datapacks")
        finale=host.legacy.data["finale"]
        install_datapack(stage/"datapacks"/"ingenium_legacy.zip",{**finale.get("veterans",{}),**finale["participants"]})
        archive.parent.mkdir(parents=True,exist_ok=True)
        host.event.persist(season_reset_pending=True,autostart=False)
        world.rename(archive)
        try: stage.rename(world)
        except Exception:
            archive.rename(world)
            raise
        props=server/"server.properties"
        lines=props.read_text(encoding="utf-8").splitlines()
        props.write_text("\n".join([x for x in lines if not x.startswith("level-seed=")]+["level-seed="])+"\n",encoding="utf-8")
        host.event.persist(season=2,season_reset_pending=False,autostart=False)
        return "Season I archived at "+archive.name+". Fresh world staged; install Season II additions then /start."
    except Exception:
        if stage.exists(): shutil.rmtree(stage)
        raise

if __name__=="__main__":
    import argparse
    parser=argparse.ArgumentParser()
    parser.add_argument("--client-jar",default=str(Path(os.getenv("APPDATA","."))/".minecraft/versions/26.3/26.3.jar"))
    args=parser.parse_args()
    print(build_resources(Path(__file__).resolve().parent/"private_state"/"Ingenium_Legacy_Resources.zip",args.client_jar))
