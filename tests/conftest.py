import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "simulation"))
sys.path.insert(0, str(ROOT / "tests"))


def pytest_configure(config):
    config.addinivalue_line("markers", "sim: runs ngspice")


def pytest_collection_modifyitems(items):
    for item in items:
        if hasattr(item.module, "sim"):
            item.add_marker("sim")
