# sys udostępnia ścieżki wyszukiwania modułów, a pathlib.Path składa ścieżkę
# do katalogu repozytorium niezależnie od systemu operacyjnego.
import sys
from pathlib import Path


# Testy mogą być uruchomione z dowolnego katalogu; dodajemy katalog nadrzędny
# tests do sys.path, aby import app i database odnalazł moduły projektu.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
