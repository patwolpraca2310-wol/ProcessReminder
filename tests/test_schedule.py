"""Obliczanie terminów: przełomy miesięcy i lat, rok przestępny, co 2 tygodnie."""
from datetime import date, timedelta

import pytest

import app


def proces(czestotliwosc):
    return {"id": "p1", "nazwa": "x", "czestotliwosc": czestotliwosc}


def dni(od, do):
    d = od
    while d <= do:
        yield d
        d += timedelta(days=1)


@pytest.mark.parametrize("czestotliwosc", app.KOLEJNOSC)
def test_terminy_zgodne_z_pelnym_kalendarzem(czestotliwosc):
    """Dla każdego dnia z 2027-2029 (z lutym przestępnym) porównujemy z brutalnym przeglądem."""
    p = proces(czestotliwosc)
    terminy = [d for d in dni(date(2025, 12, 1), date(2031, 1, 31)) if app.proces_dzisiaj(p, d)]
    for dzien in dni(date(2027, 1, 1), date(2029, 12, 31)):
        assert app.ostatnia_data_naleznosci(p, dzien) == max(t for t in terminy if t <= dzien)
        assert app.nastepny_termin(p, dzien) == min(t for t in terminy if t > dzien)


@pytest.mark.parametrize("czestotliwosc, dzien, oczekiwana", [
    ("miesiecznie_15", date(2027, 1, 3), date(2026, 12, 15)),
    ("miesiecznie_15", date(2028, 3, 14), date(2028, 2, 15)),
    ("miesiecznie", date(2028, 2, 29), date(2028, 2, 1)),
    ("codziennie", date(2028, 2, 29), date(2028, 2, 29)),
    ("tygodniowo", date(2027, 1, 1), date(2026, 12, 28)),
    ("tygodniowo_wt", date(2027, 1, 4), date(2026, 12, 29)),
    ("co_3_miesiace", date(2026, 12, 31), date(2026, 10, 1)),
    ("co_6_miesiecy", date(2027, 6, 30), date(2027, 1, 1)),
])
def test_ostatni_termin_na_przelomach(czestotliwosc, dzien, oczekiwana):
    assert app.ostatnia_data_naleznosci(proces(czestotliwosc), dzien) == oczekiwana


def test_co_2_tygodnie_rowno_co_14_dni_przez_rok_z_53_tygodniami():
    assert date(2026, 12, 31).isocalendar().week == 53
    terminy = [d for d in dni(date(2026, 1, 1), date(2028, 12, 31))
               if app.proces_dzisiaj(proces("co_2_tygodnie"), d)]
    assert terminy[0] == date(2026, 1, 5)
    assert {(b - a).days for a, b in zip(terminy, terminy[1:], strict=False)} == {14}
    assert all(t.weekday() == 0 for t in terminy)


def test_nieznana_czestotliwosc_nie_ma_terminu():
    assert not app.proces_dzisiaj(proces("co_godzine"), date(2027, 1, 1))
    assert app.nastepny_termin(proces("co_godzine"), date(2027, 1, 1)) is None


@pytest.mark.parametrize("n, forma", [(1, "dzień"), (2, "dni-a"), (5, "dni-w"), (12, "dni-w"),
                                      (22, "dni-a")])
def test_odmiana_polska(n, forma):
    assert app.odmiana(n, "dzień", "dni-a", "dni-w") == forma
