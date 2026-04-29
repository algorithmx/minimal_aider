import sys
from pathlib import Path

workdir = Path(sys.argv[1])

(workdir / "config.py").write_text("""\
class AppConfig:
    def __init__(self, name, version):
        self.name = name
        self.version = version

    def describe(self):
        return f"{self.name} v{self.version}"

def get_default_config():
    return AppConfig("MyApp", "1.0")
""")

(workdir / "main.py").write_text("""\
from config import AppConfig, get_default_config

def run():
    cfg = get_default_config()
    return cfg.describe()

if __name__ == "__main__":
    print(run())
""")
