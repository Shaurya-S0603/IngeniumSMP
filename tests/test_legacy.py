import json
import tempfile
import unittest
import zipfile
from pathlib import Path
from legacy import KICK,ADV,offline_id,valid_name
from legacy_pack import install_datapack

class LegacyTests(unittest.TestCase):
    def test_names(self):
        self.assertTrue(valid_name("Pat12"))
        self.assertFalse(valid_name("AFK_Creeper"))
        self.assertFalse(valid_name("x;stop"))
        self.assertNotEqual(offline_id("Pat12"),offline_id("pat12"))
    def test_pack(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"legacy.zip"
            install_datapack(p,{"Pat12":{"uuid":offline_id("Pat12"),"advancements":list(ADV),"survivor":True}})
            with zipfile.ZipFile(p) as z:
                self.assertIsNone(z.testzip())
                for name in z.namelist():
                    if name.endswith(".json") or name=="pack.mcmeta": json.loads(z.read(name))
                proof=json.loads(z.read("data/ingenium/advancement/boss_proof.json"))
                entity=proof["criteria"]["kill"]["conditions"]["entity"]
                self.assertEqual(entity["type"],"minecraft:entity_properties")
                self.assertEqual(entity["entity"],"this")
                self.assertEqual(entity["predicate"]["minecraft:entity_type"],"minecraft:wither")
                self.assertEqual(entity["predicate"]["minecraft:entity_tags"]["all_of"],["ingenium_s1_boss"])
                self.assertEqual(proof["rewards"]["function"],"ingenium:boss_proof")
                fn=next(n for n in z.namelist() if "/claim/" in n)
                s=z.read(fn).decode()
                self.assertIn("max_health modifier add ingenium:legacy_eternal 4",s)
                self.assertIn("enderchest.26",s)
                self.assertIn("unbreakable",s)
                self.assertIn("igen_claim 1",s)
        self.assertIn("AGE OF ASCENSION",json.loads(KICK)["text"])
