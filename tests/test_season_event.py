"""Offline checks for the season event; no Java or Discord connection."""
import asyncio
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace as NS
from season_event import SeasonEvent, validate_arena, mob_command, WAVES

class EventTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.h=NS(cfg={"link_auth_verified":True},maintenance=asyncio.Lock(),ready=True,closing=False,proc=NS(returncode=None),legacy=NS(data={"finale":None},linked_names=lambda:["Pat12"]))
        self.e=SeasonEvent(self.h,Path(self.tmp.name)/"config.json")
    async def test_arena_validation(self):
        self.assertEqual(validate_arena(dict(x=1,y=64,z=-2)),(1,64,-2))
        for value in (None,dict(x="1;stop",y=64,z=0),dict(x=1,y=500,z=2)):
            with self.assertRaises(ValueError):
                validate_arena(value)
    async def test_no_arena_no_trigger(self):
        with self.assertRaises(ValueError):
            self.e.trigger()
    async def test_completed_no_trigger(self):
        self.h.cfg["event_s1_complete"]=True
        self.assertIn("already",self.e.trigger())
    async def test_config_persists(self):
        self.e.configure(1000,65,1000)
        self.assertEqual(self.h.cfg["event_arena"]["x"],1000)
    async def test_probe_only_exact_feedback(self):
        self.e.objective="ie"+"a"*12
        key="#p"+"b"*16
        f=asyncio.get_running_loop().create_future()
        self.e.probes[key]=f
        msg=f"Set {self.e.objective} for {key} to 1"
        self.e.observe("[10:00:00] [Server thread/INFO]: <Player> "+msg)
        self.assertFalse(f.done())
        self.e.observe("[10:00:00] [Server thread/INFO]: "+msg)
        self.assertTrue(f.result())
    async def test_boss_and_tags(self):
        command=mob_command("wither",10,64,20,"ingenium_s1_test","individual")
        self.assertIn("600.0",command)
        self.assertIn('Tags:["ingenium_s1_test","individual","ingenium_s1_boss"]',command)
        ordinary=mob_command("zombie",10,64,20,"ingenium_s1_test","individual")
        self.assertIn('Tags:["ingenium_s1_test","individual"]',ordinary)
        self.assertNotIn("ingenium_s1_boss",ordinary)
        self.assertEqual(len(WAVES),3)
