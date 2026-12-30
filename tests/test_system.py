"""Adresy URL, pojedyncza instancja i autostart."""
import queue
import socket
from types import SimpleNamespace

import pytest

import app

# ---------- adresy ----------


@pytest.mark.parametrize("wejscie, wynik", [
    ("", ""),
    ("  example.com/a?b=1 ", "https://example.com/a?b=1"),
    ("http://example.com", "http://example.com"),
    ("localhost:8080", "https://localhost:8080"),
    ("https://zażółć.example.com/ś", "https://zażółć.example.com/ś"),
])
def test_dozwolone_adresy(wejscie, wynik):
    assert app.popraw_link(wejscie) == wynik


@pytest.mark.parametrize("wejscie", [
    "file:///C:/Windows/System32/calc.exe",
    r"\\serwer\udzial\program.exe",
    r"C:\Windows\System32\calc.exe",
    "javascript:alert(1)",
    "ms-msdt://cos",
    "mailto:ktos@example.com",
    "https://zaufana.example@zla.example",
    "https://example.com/a b",
    "https://",
    "https://[zle",
])
def test_niedozwolone_adresy(wejscie):
    assert app.popraw_link(wejscie) is None


def test_link_z_pliku_danych_nie_uruchamia_programu(monkeypatch):
    otwarte, komunikaty = [], []
    monkeypatch.setattr(app.webbrowser, "open", otwarte.append)
    a = SimpleNamespace(pokaz_snackbar=komunikaty.append)
    app.App.otworz_link(a, "file:///C:/Windows/System32/calc.exe")
    app.App.otworz_link(a, "example.com")
    assert otwarte == ["https://example.com"]
    assert len(komunikaty) == 1


# ---------- pojedyncza instancja ----------

@pytest.fixture
def serwer(monkeypatch):
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    s.listen(5)
    monkeypatch.setattr(app, "PORT_INSTANCJI", s.getsockname()[1])
    kolejka = queue.Queue()
    app.uruchom_nasluch(s, app.token_instancji(), kolejka)
    yield kolejka
    s.close()


def test_token_jest_staly_i_losowy(izolowane_dane):
    token = app.token_instancji()
    assert len(token) == 32 and app.token_instancji() == token
    (izolowane_dane / "instancja.token").write_text("", encoding="ascii")
    assert app.token_instancji() not in ("", token)


@pytest.mark.parametrize("polecenie", ["pokaz", "zakoncz"])
def test_wlasna_instancja_przyjmuje_polecenie(serwer, polecenie):
    assert app.wyslij_do_instancji(polecenie, app.token_instancji())
    assert serwer.get(timeout=2) == polecenie


@pytest.mark.parametrize("dane", [
    b"zakoncz", b"0" * 32 + b" zakoncz", b"", b"GET / HTTP/1.1\r\n", b"\xff\xfe zakoncz"])
def test_obcy_proces_nie_steruje_aplikacja(serwer, dane):
    with socket.create_connection(("127.0.0.1", app.PORT_INSTANCJI), timeout=2) as c:
        c.sendall(dane)
        c.shutdown(socket.SHUT_WR)
        assert c.recv(2) == b""
    assert serwer.empty()


def test_drugi_bind_na_tym_samym_porcie_sie_nie_udaje(monkeypatch):
    monkeypatch.setattr(app, "PORT_INSTANCJI", 0)
    pierwszy = app.zajmij_instancje()
    monkeypatch.setattr(app, "PORT_INSTANCJI", pierwszy.getsockname()[1])
    try:
        assert app.zajmij_instancje() is None
    finally:
        pierwszy.close()


@pytest.mark.parametrize("argumenty, potwierdzone, start_okna", [
    (["app.py"], True, False),            # nasza instancja działa -> tylko ją pokaż
    (["app.py"], False, True),            # port zajął ktoś inny -> i tak się uruchom
    (["app.py", "--zakoncz"], False, False),
])
def test_start_gdy_port_zajety(monkeypatch, argumenty, potwierdzone, start_okna):
    okna = []
    monkeypatch.setattr(app.sys, "argv", argumenty)
    monkeypatch.setattr(app.ctypes, "windll", None, raising=False)
    monkeypatch.setattr(app, "zajmij_instancje", lambda: None)
    monkeypatch.setattr(app, "wyslij_do_instancji", lambda *a: potwierdzone)
    monkeypatch.setattr(app, "App", lambda *a: okna.append(a) or SimpleNamespace(
        mainloop=lambda: None))
    app.main()
    assert bool(okna) is start_okna


# ---------- autostart ----------

def test_autostart_ze_sciezka_z_polskimi_znakami(monkeypatch, rejestr):
    monkeypatch.setattr(app, "ZAMROZONY", True)
    monkeypatch.setattr(app.sys, "executable", r"C:\Użytkownicy\Zażółć Test\MojeProcesy.exe")
    assert not app.autostart_wlaczony()
    app.ustaw_autostart(True)
    assert rejestr.klucze[app.RUN_KEY] == {
        "MojeProcesy": r'"C:\Użytkownicy\Zażółć Test\MojeProcesy.exe"'}
    assert app.autostart_wlaczony()
    app.ustaw_autostart(False)
    assert not app.autostart_wlaczony()


def test_wlaczenie_autostartu_usuwa_stary_skrot(tmp_path):
    (tmp_path / "stary.lnk").write_bytes(b"x")
    app.ustaw_autostart(True)
    assert not (tmp_path / "stary.lnk").exists()
