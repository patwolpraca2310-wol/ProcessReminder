"""Fikcyjne procesy demonstracyjne - po jednym dla każdej częstotliwości.

To jedyne źródło domyślnych danych: korzysta z niego aplikacja (pierwsze
uruchomienie) i instalator, a PyInstaller dołącza ten moduł do obu plików EXE.
"""

PRZYKLADOWE_PROCESY = (
    {"nazwa": "Przegląd bieżących zadań", "czestotliwosc": "codziennie", "link": "",
     "uwagi": "Krótki przegląd listy zadań i ustalenie priorytetów na dziś."},
    {"nazwa": "Planowanie tygodnia", "czestotliwosc": "tygodniowo", "link": "",
     "uwagi": "Cele na tydzień, terminy i rezerwacja czasu w kalendarzu."},
    {"nazwa": "Aktualizacja dokumentacji", "czestotliwosc": "tygodniowo_wt",
     "link": "https://example.com/docs",
     "uwagi": "Dopisanie zmian z poprzedniego tygodnia i usunięcie nieaktualnych informacji."},
    {"nazwa": "Przegląd postępów projektu", "czestotliwosc": "co_2_tygodnie", "link": "",
     "uwagi": "Co zrobione, co blokuje prace i jaki jest następny krok."},
    {"nazwa": "Przygotowanie raportu miesięcznego", "czestotliwosc": "miesiecznie",
     "link": "https://example.com/reports",
     "uwagi": "Zebranie najważniejszych wskaźników za poprzedni miesiąc."},
    {"nazwa": "Przegląd harmonogramu", "czestotliwosc": "miesiecznie_15", "link": "",
     "uwagi": "Sprawdzenie terminów na drugą połowę miesiąca."},
    {"nazwa": "Przegląd procedur i uprawnień", "czestotliwosc": "co_3_miesiace", "link": "",
     "uwagi": "Weryfikacja, kto ma dostęp do czego i czy instrukcje są aktualne."},
    {"nazwa": "Przegląd i aktualizacja procesów", "czestotliwosc": "co_6_miesiecy", "link": "",
     "uwagi": "Usunięcie zbędnych procesów i dodanie nowych."},
)


def przykladowe_procesy():
    """Świeża kopia listy - bez identyfikatorów i bez historii wykonania."""
    return [dict(p) for p in PRZYKLADOWE_PROCESY]
