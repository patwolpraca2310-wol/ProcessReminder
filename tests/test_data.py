"""Zapis i odczyt JSON, kopie zapasowe, odzyskiwanie i walidacja danych."""
import json
from datetime import date

import pytest

import app
import domyslne_procesy


def zapisz(sciezka, tresc, encoding="utf-8"):
    with open(sciezka, "w", encoding=encoding) as f:
        f.write(tresc if isinstance(tresc, str) else json.dumps(tresc, ensure_ascii=False))


def odczytaj(sciezka):
    with open(sciezka, encoding="utf-8") as f:
        return json.load(f)


# ---------- procesy przykładowe ----------

def test_osiem_przykladow_po_jednym_na_czestotliwosc():
    assert [(p["nazwa"], p["czestotliwosc"]) for p in domyslne_procesy.PRZYKLADOWE_PROCESY] == [
        ("Przegląd bieżących zadań", "codziennie"),
        ("Planowanie tygodnia", "tygodniowo"),
        ("Aktualizacja dokumentacji", "tygodniowo_wt"),
        ("Przegląd postępów projektu", "co_2_tygodnie"),
        ("Przygotowanie raportu miesięcznego", "miesiecznie"),
        ("Przegląd harmonogramu", "miesiecznie_15"),
        ("Przegląd procedur i uprawnień", "co_3_miesiace"),
        ("Przegląd i aktualizacja procesów", "co_6_miesiecy"),
    ]
    for p in domyslne_procesy.PRZYKLADOWE_PROCESY:
        assert p["uwagi"]
        assert p["link"] == "" or p["link"].startswith("https://example.com/")


def test_pierwsze_uruchomienie_tworzy_przyklady_z_pusta_historia():
    ostrzezenia = []
    procesy = app.wczytaj_procesy(ostrzezenia)
    stan = app.wczytaj_stan(ostrzezenia)
    assert not ostrzezenia
    assert len(procesy) == len({p["id"] for p in procesy}) == 8
    assert stan == {"ostatnio_zrobione": {}}
    assert {p["dodano"] for p in procesy} == {str(date.today())}
    assert odczytaj(app.PROCESY_PATH) == procesy


def test_usuniete_przyklady_nie_wracaja():
    app.wczytaj_procesy([])
    app._zapisz_json(app.PROCESY_PATH, [])
    assert app.wczytaj_procesy([]) == []


def test_polskie_znaki_zapisywane_bez_sekwencji_ucieczki():
    app._zapisz_json(app.PROCESY_PATH, [{"id": "1", "nazwa": "Zażółć gęślą jaźń"}])
    with open(app.PROCESY_PATH, encoding="utf-8") as f:
        assert "Zażółć gęślą jaźń" in f.read()


# ---------- kopie i odzyskiwanie ----------

def test_zapis_tworzy_kopie_poprzedniej_wersji():
    app._zapisz_json(app.STAN_PATH, {"v": 1})
    app._zapisz_json(app.STAN_PATH, {"v": 2})
    assert odczytaj(app.STAN_PATH) == {"v": 2}
    assert odczytaj(app.STAN_PATH + ".bak") == {"v": 1}


def test_uszkodzony_plik_nie_nadpisuje_dobrej_kopii():
    zapisz(app.STAN_PATH + ".bak", {"v": "dobra"})
    zapisz(app.STAN_PATH, "{urwany")
    app._zapisz_json(app.STAN_PATH, {"v": "nowa"})
    assert odczytaj(app.STAN_PATH + ".bak") == {"v": "dobra"}


@pytest.mark.parametrize("uszkodzenie", ["{urwany", "", '{"to": "nie lista"}', "null"])
def test_uszkodzony_plik_procesow_odzyskiwany_z_kopii(izolowane_dane, uszkodzenie):
    dobre = [{"id": "1", "nazwa": "Mój proces", "czestotliwosc": "codziennie",
              "link": "", "uwagi": ""}]
    zapisz(app.PROCESY_PATH + ".bak", dobre)
    zapisz(app.PROCESY_PATH, uszkodzenie)
    ostrzezenia = []
    assert app.wczytaj_procesy(ostrzezenia) == dobre
    assert "kopię zapasową" in ostrzezenia[0]
    assert odczytaj(app.PROCESY_PATH) == dobre  # przywrócony od razu
    zachowane = list(izolowane_dane.glob("procesy.uszkodzony-*.json"))
    assert [p.read_text(encoding="utf-8") for p in zachowane] == [uszkodzenie]


def test_uszkodzony_plik_bez_kopii_jest_zachowany_i_zgloszony(izolowane_dane):
    zapisz(app.PROCESY_PATH, "śmieci")
    ostrzezenia = []
    assert len(app.wczytaj_procesy(ostrzezenia)) == 8
    assert "nie dało się go odczytać" in ostrzezenia[0]
    zachowany = next(izolowane_dane.glob("procesy.uszkodzony-*.json"))
    assert zachowany.read_text(encoding="utf-8") == "śmieci"


def test_plik_z_bom_z_notatnika_jest_poprawny():
    zapisz(app.PROCESY_PATH, [{"id": "1", "nazwa": "a"}], encoding="utf-8-sig")
    ostrzezenia = []
    assert app.wczytaj_procesy(ostrzezenia)[0]["nazwa"] == "a"
    assert not ostrzezenia


# ---------- walidacja ----------

def test_bledne_typy_pol_sa_naprawiane():
    zapisz(app.PROCESY_PATH, [
        {"id": 5, "nazwa": 123, "czestotliwosc": ["x"], "link": None, "uwagi": 7},
        {"id": 5, "nazwa": "duplikat id"},
    ])
    a, b = app.wczytaj_procesy([])
    assert (a["id"], a["nazwa"], a["czestotliwosc"], a["link"], a["uwagi"]) == (
        "5", "123", "codziennie", "", "")
    assert b["id"] != "5"


def test_nadane_identyfikatory_przetrwaja_restart():
    zapisz(app.PROCESY_PATH, [{"nazwa": "dopisany ręcznie"}])
    assert app.wczytaj_procesy([])[0]["id"] == app.wczytaj_procesy([])[0]["id"]


def test_odrzucone_wpisy_sa_zachowane_w_kopii(izolowane_dane):
    oryginal = [{"nazwa": "ok"}, {"nazwa": "   "}, "tekst"]
    zapisz(app.PROCESY_PATH, oryginal)
    ostrzezenia = []
    assert [p["nazwa"] for p in app.wczytaj_procesy(ostrzezenia)] == ["ok"]
    assert "Pominięto błędne wpisy" in ostrzezenia[0]
    assert odczytaj(next(izolowane_dane.glob("procesy.odrzucone-*.json"))) == oryginal


def test_migracja_starego_formatu_stanu():
    zapisz(app.STAN_PATH, {"data": "2027-01-04", "zrobione": ["a"]})
    assert app.wczytaj_stan([]) == {"ostatnio_zrobione": {"a": "2027-01-04"}}


@pytest.mark.parametrize("zawartosc", [{"ostatnio_zrobione": []}, {"zrobione": 5}, {}])
def test_stan_o_zlej_strukturze(zawartosc):
    zapisz(app.STAN_PATH, zawartosc)
    assert app.wczytaj_stan([])["ostatnio_zrobione"] == {}


def test_bledne_ustawienia_wracaja_do_domyslnych():
    zapisz(app.USTAWIENIA_PATH, {"motyw": "Neon", "przypomnienia_min": "90",
                                 "przypomnienia": "nie", "do_zasobnika": False, "obce": 1})
    ust = app.wczytaj_ustawienia()
    assert ust == {**app.USTAWIENIA_DOMYSLNE, "do_zasobnika": False}


@pytest.mark.parametrize("minuty", [0, -5, True, 10**9])
def test_interwal_przypomnien_poza_zakresem(minuty):
    zapisz(app.USTAWIENIA_PATH, {"przypomnienia_min": minuty})
    assert app.wczytaj_ustawienia()["przypomnienia_min"] == 90
