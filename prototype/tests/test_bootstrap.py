import sys
import unittest
from pathlib import Path
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from rwe.bootstrap import start_stack
from rwe.isolation import ConfigError

class BootstrapTests(unittest.TestCase):
    def test_missing_config_never_launches(self):
        with patch("rwe.bootstrap.launch") as launch:
            with self.assertRaises(FileNotFoundError):start_stack(ROOT/"absent-config.json")
            launch.assert_not_called()
    def test_dependency_failure_never_launches(self):
        with patch("rwe.bootstrap.readiness",return_value={"status":"BLOCKED"}),patch("rwe.bootstrap.launch") as launch:
            with self.assertRaisesRegex(ConfigError,"P0_DEPENDENCIES_NOT_READY"):
                start_stack(ROOT/"config.synthetic.json")
            launch.assert_not_called()
