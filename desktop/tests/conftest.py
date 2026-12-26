"""`import desktop_build` is desktop/build.py: a script, and no package has it."""
import importlib.util
import sys
from pathlib import Path

spec = importlib.util.spec_from_file_location("desktop_build", Path(__file__).resolve().parents[1] / "build.py")
sys.modules["desktop_build"] = importlib.util.module_from_spec(spec)
spec.loader.exec_module(sys.modules["desktop_build"])
