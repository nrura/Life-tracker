import sys
from pathlib import Path


# Testy uruchamiają moduły aplikacji z katalogu nadrzędnego.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
