"""Testy nigdy nie dotykają prawdziwych danych, rejestru ani procesów użytkownika."""
import os
import sys
import tempfile

# Musi się wykonać PRZED importem app/instalator: oba moduły liczą ścieżki przy imporcie.
_PIASKOWNICA = tempfile.mkdtemp(prefix="processreminder-tests-")
os.environ["MOJEPROCESY_DANE"] = os.path.join(_PIASKOWNICA, "dane")
os.environ["APPDATA"] = os.path.join(_PIASKOWNICA, "Roaming")
os.environ["LOCALAPPDATA"] = os.path.join(_PIASKOWNICA, "Local")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pytest  # noqa: E402

import app  # noqa: E402
import instalator  # noqa: E402


@pytest.fixture(autouse=True)
def izolowane_dane(tmp_path, monkeypatch):
    """Każdy test dostaje własny, pusty folder danych."""
    dane = tmp_path / "Zażółć gęślą – dane"  # polskie znaki i spacje w ścieżce
    dane.mkdir()
    monkeypatch.setattr(app, "KATALOG_DANYCH", str(dane))
    monkeypatch.setattr(app, "PROCESY_PATH", str(dane / "procesy.json"))
    monkeypatch.setattr(app, "STAN_PATH", str(dane / "stan.json"))
    monkeypatch.setattr(app, "USTAWIENIA_PATH", str(dane / "ustawienia.json"))
    monkeypatch.setattr(app, "TOKEN_PATH", str(dane / "instancja.token"))
    monkeypatch.setattr(app, "STARY_SKROT_AUTOSTARTU", str(tmp_path / "stary.lnk"))
    monkeypatch.setattr(instalator, "KAT_DANYCH", str(tmp_path / "Roaming" / "MojeProcesy"))
    monkeypatch.setattr(instalator, "STARY_SKROT_AUTOSTARTU", str(tmp_path / "stary.lnk"))
    return dane


class FakeRejestr:
    """Minimalny zamiennik modułu winreg trzymający wartości w pamięci."""

    HKEY_CURRENT_USER = "HKCU"
    REG_SZ = 1
    REG_DWORD = 4

    def __init__(self):
        self.klucze = {}

    class _Klucz:
        def __init__(self, wartosci):
            self.wartosci = wartosci

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    def CreateKey(self, _korzen, sciezka):
        return self._Klucz(self.klucze.setdefault(sciezka, {}))

    def OpenKey(self, _korzen, sciezka):
        if sciezka not in self.klucze:
            raise FileNotFoundError(sciezka)
        return self._Klucz(self.klucze[sciezka])

    def SetValueEx(self, klucz, nazwa, _r, _typ, wartosc):
        klucz.wartosci[nazwa] = wartosc

    def QueryValueEx(self, klucz, nazwa):
        if nazwa not in klucz.wartosci:
            raise FileNotFoundError(nazwa)
        return klucz.wartosci[nazwa], self.REG_SZ

    def DeleteValue(self, klucz, nazwa):
        if klucz.wartosci.pop(nazwa, None) is None:
            raise FileNotFoundError(nazwa)

    def DeleteKey(self, _korzen, sciezka):
        if self.klucze.pop(sciezka, None) is None:
            raise FileNotFoundError(sciezka)


@pytest.fixture(autouse=True)
def rejestr(monkeypatch):
    """Żaden test nie może pisać do prawdziwego rejestru Windows."""
    fałszywy = FakeRejestr()
    monkeypatch.setattr(app, "winreg", fałszywy)
    monkeypatch.setattr(instalator, "winreg", fałszywy)
    return fałszywy
