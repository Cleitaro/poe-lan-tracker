"""Runs tests/test_map_layout.mjs (the world map's rotation and label placing) when node is installed."""
import shutil
import subprocess
import unittest
from pathlib import Path

NODE = shutil.which("node")


class MapLayout(unittest.TestCase):
    @unittest.skipUnless(NODE, "node is not installed")
    def test_map_layout(self):
        r = subprocess.run([NODE, "--test", str(Path(__file__).with_name("test_map_layout.mjs"))],
                           capture_output=True, text=True, encoding="utf-8", timeout=60)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)


if __name__ == "__main__":
    unittest.main()
