"""Bezpieczeństwo instalatora i deinstalatora - wyłącznie w katalogach tymczasowych."""
import os
import shutil
import subprocess
import zipfile

import pytest

import instalator


@pytest.fixture(autouse=True)
def bez_skutkow_w_systemie(monkeypatch):
    """Żadnych prawdziwych procesów, skrótów ani zamykania aplikacji."""
    for nazwa in ("zamknij_aplikacje", "usun_skroty"):
        monkeypatch.setattr(instalator, nazwa, lambda: None)
    monkeypatch.setattr(instalator, "utworz_skroty", lambda *a: None)


@pytest.fixture
def paczka(tmp_path, monkeypatch):
    zasoby = tmp_path / "zasoby"
    zasoby.mkdir()
    with zipfile.ZipFile(zasoby / "app.zip", "w") as z:
        z.writestr("MojeProcesy.exe", b"exe")
        z.writestr("_internal/biblioteka.dll", b"dll")
    monkeypatch.setattr(instalator, "ZASOBY", str(zasoby))
    monkeypatch.setattr(instalator, "KAT_INSTALATORA", str(zasoby))


def instaluj(folder):
    opcje = {"folder": str(folder), "pulpit": False, "menu": False, "autostart": True}
    instalator.instaluj(opcje, lambda *a: None)


def dane_uzytkownika():
    os.makedirs(instalator.KAT_DANYCH, exist_ok=True)
    plik = os.path.join(instalator.KAT_DANYCH, "procesy.json")
    with open(plik, "w", encoding="utf-8") as f:
        f.write("[]")
    return plik


def test_instalacja_aktualizacja_i_deinstalacja(tmp_path, paczka, rejestr):
    folder = tmp_path / "Programy ąę" / "MojeProcesy"
    plik = dane_uzytkownika()
    instaluj(folder)
    instaluj(folder)  # aktualizacja
    assert (folder / "MojeProcesy.exe").is_file()
    assert rejestr.klucze[instalator.UNINSTALL_KEY]["InstallLocation"] == str(folder)
    instalator.odinstaluj(str(folder), False, lambda *a: None)
    assert not folder.exists()
    assert os.path.isfile(plik)  # dane zostają
    assert instalator.UNINSTALL_KEY not in rejestr.klucze


def test_nowy_uzytkownik_nie_dostaje_cudzych_procesow(paczka, tmp_path):
    instaluj(tmp_path / "MojeProcesy")
    assert not os.path.exists(os.path.join(instalator.KAT_DANYCH, "procesy.json"))
    assert "8 procesów" in instalator.opis_danych()[0]


def test_instalacja_nie_niszczy_cudzego_folderu(tmp_path, paczka):
    cudzy = tmp_path / "InnyProgram"
    (cudzy / "_internal").mkdir(parents=True)
    (cudzy / "_internal" / "wazne.dll").write_bytes(b"x")
    with pytest.raises(ValueError, match="inne pliki"):
        instaluj(cudzy)
    assert (cudzy / "_internal" / "wazne.dll").exists()


def test_deinstalacja_zostawia_obce_pliki(tmp_path, paczka):
    folder = tmp_path / "MojeProcesy"
    instaluj(folder)
    (folder / "moje-notatki.txt").write_text("ważne", encoding="utf-8")
    instalator.odinstaluj(str(folder), False, lambda *a: None)
    assert os.listdir(folder) == ["moje-notatki.txt"]


def test_po_nieudanym_usuwaniu_folder_nadal_jest_rozpoznany(tmp_path, paczka, monkeypatch):
    folder = tmp_path / "MojeProcesy"
    instaluj(folder)
    monkeypatch.setattr(instalator, "usun_folder", lambda *a: False)  # pliki zablokowane
    instalator.usun_pliki_programu(str(folder))
    instalator.sprawdz_folder_instalacji(str(folder))  # bez wyjątku


def test_deinstalator_nie_kasuje_folderu_tylko_za_nazwe(tmp_path):
    folder = tmp_path / "MojeProcesy"
    folder.mkdir()
    (folder / "projekt.py").write_text("kod", encoding="utf-8")
    instalator.odinstaluj(str(folder), False, lambda *a: None)
    assert (folder / "projekt.py").exists()


def test_deinstalator_nie_kasuje_folderu_danych_bez_zgody():
    plik = dane_uzytkownika()
    instalator.odinstaluj(instalator.KAT_DANYCH, False, lambda *a: None)
    assert os.path.isfile(plik)


def test_dane_usuwane_tylko_na_zyczenie(tmp_path):
    dane_uzytkownika()
    instalator.odinstaluj(None, True, lambda *a: None)
    assert not os.path.exists(instalator.KAT_DANYCH)


def test_wersja_bez_znacznika_tez_sie_odinstaluje(tmp_path):
    folder = tmp_path / "MojeProcesy"
    (folder / "_internal").mkdir(parents=True)
    (folder / "MojeProcesy.exe").write_bytes(b"x")
    instalator.odinstaluj(str(folder), False, lambda *a: None)
    assert not folder.exists()


@pytest.mark.parametrize("zly", ["wzgledny", "dysk", "dane", "nad_danymi", "plik"])
def test_niebezpieczny_folder_instalacji(tmp_path, zly):
    (tmp_path / "plik.txt").write_text("x", encoding="utf-8")
    sciezki = {
        "wzgledny": "MojeProcesy",
        "dysk": os.path.splitdrive(str(tmp_path))[0] + os.sep,
        "dane": instalator.KAT_DANYCH,
        "nad_danymi": os.path.dirname(instalator.KAT_DANYCH),
        "plik": str(tmp_path / "plik.txt"),
    }
    with pytest.raises(ValueError):
        instalator.sprawdz_folder_instalacji(sciezki[zly])


@pytest.mark.skipif(shutil.which("powershell") is None, reason="wymaga Windows PowerShell")
def test_apostrofy_w_sciezce_nie_wstrzykuja_kodu():
    zlosliwa = "a'; Write-Output WSTRZYKNIETE; '\u2019; Write-Output WSTRZYKNIETE; \u2018b"
    skrypt = (f"$t = {instalator.ps(zlosliwa)}; "
              "[Convert]::ToBase64String([Text.Encoding]::UTF8.GetBytes($t))")
    wynik = instalator.powershell(skrypt)
    import base64
    assert base64.b64decode(wynik.stdout.strip()).decode("utf-8") == zlosliwa


def test_narzedzia_systemowe_wywolywane_pelna_sciezka(monkeypatch):
    wywolania = []
    monkeypatch.setattr(subprocess, "run", lambda polecenie, **kw: wywolania.append(polecenie))
    instalator.powershell("1")
    assert os.path.isabs(wywolania[0][0]) and os.path.isabs(instalator.TASKKILL)


def test_aplikacja_startuje_w_czystym_srodowisku(tmp_path, monkeypatch):
    wywolania = []
    monkeypatch.setattr(subprocess, "Popen", lambda cmd, **kw: wywolania.append((cmd, kw)))
    monkeypatch.setenv("_PYI_ARCHIVE_FILE", "x")
    (tmp_path / instalator.EXE).write_bytes(b"x")
    instalator.uruchom_aplikacje(str(tmp_path))
    polecenie, opcje = wywolania[0]
    assert polecenie == [str(tmp_path / instalator.EXE)]
    assert "_PYI_ARCHIVE_FILE" not in opcje["env"] and opcje["close_fds"]


def test_zamkniecie_aplikacji_uzywa_tokenu():
    assert instalator.wiadomosc_zamkniecia() == b"zakoncz"  # starsza wersja bez tokenu
    os.makedirs(instalator.KAT_DANYCH)
    with open(os.path.join(instalator.KAT_DANYCH, "instancja.token"), "w") as f:
        f.write("abc123")
    assert instalator.wiadomosc_zamkniecia() == b"abc123 zakoncz"
