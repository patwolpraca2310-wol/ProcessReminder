"""Zaległe zadania, odhaczanie i przypomnienia."""
from datetime import date, datetime, timedelta
from types import SimpleNamespace

import pytest

import app

DZIS = date(2027, 3, 17)  # środa


def proces(czestotliwosc="tygodniowo", **pola):
    return {"id": "p1", "nazwa": "x", "czestotliwosc": czestotliwosc, **pola}


def stan(data=None):
    return {"ostatnio_zrobione": {"p1": data} if data else {}}


@pytest.mark.parametrize("zrobione, oczekuje", [
    (None, True),
    ("2027-03-14", True),   # przed poniedziałkowym terminem
    ("2027-03-15", False),  # w dniu terminu
    ("2027-03-16", False),
])
def test_zadanie_czeka_az_zostanie_odhaczone(zrobione, oczekuje):
    assert app.proces_oczekuje(proces(), stan(zrobione), DZIS) is oczekuje


def test_nowy_proces_nie_jest_zalegly_za_terminy_sprzed_dodania():
    p = proces("co_6_miesiecy", dodano="2027-03-17")
    assert not app.proces_oczekuje(p, stan(), DZIS)
    assert app.proces_oczekuje(p, stan(), date(2027, 7, 1))


@pytest.mark.parametrize("zla_wartosc", ["wczoraj", 20270101, ["2027-01-01"]])
def test_bledne_daty_w_plikach_nie_wywracaja_programu(zla_wartosc):
    assert app.proces_oczekuje(proces(dodano=zla_wartosc), stan(), DZIS)
    assert app.proces_oczekuje(proces(), stan(zla_wartosc), DZIS)


def aplikacja_bez_okna(zrobione):
    """Atrapa App wystarczająca do wywołania logiki odhaczania bez tworzenia okna."""
    return SimpleNamespace(stan={"ostatnio_zrobione": dict(zrobione)}, _poprzednie={},
                           _zapisz_stan=lambda: None, _odswiez_liczniki=lambda: None)


def test_cofniecie_odhaczenia_przywraca_poprzednia_date():
    a = aplikacja_bez_okna({"p1": "2027-01-04"})
    app.App.ustaw_zrobione(a, proces(), True)
    assert a.stan["ostatnio_zrobione"]["p1"] == str(date.today())
    app.App.ustaw_zrobione(a, proces(), False)
    assert a.stan["ostatnio_zrobione"]["p1"] == "2027-01-04"


@pytest.mark.parametrize("stan_okna, pokaz", [
    ("normal", False), ("zoomed", False), ("withdrawn", True), ("iconic", True)])
def test_przypomnienie_nie_przeszkadza_gdy_uzytkownik_patrzy(monkeypatch, stan_okna, pokaz):
    pokazane = []
    monkeypatch.setattr(app, "winsound", None)
    monkeypatch.setattr(app, "Powiadomienie", lambda *a: pokazane.append(a))
    a = SimpleNamespace(
        nastepne_przypomnienie=datetime.now() - timedelta(seconds=1),
        ustawienia=dict(app.USTAWIENIA_DOMYSLNE), powiadomienie=None,
        state=lambda: stan_okna, focus_get=lambda: object(),
        _policz_dzis=lambda: ([proces("codziennie")], 0, 0))
    app.App._sprawdz_przypomnienie(a)
    assert bool(pokazane) is pokaz
    assert a.nastepne_przypomnienie > datetime.now() + timedelta(minutes=89)
