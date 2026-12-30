"""
Moje Procesy 2.0 – nowoczesny przypominacz powtarzalnych procesów pracy.

Interfejs: CustomTkinter (jasny / ciemny motyw), ikona w zasobniku (pystray),
własne powiadomienia w rogu ekranu. Dane: %APPDATA%\\MojeProcesy\\*.json
"""
import ctypes
import json
import os
import queue
import secrets
import shutil
import socket
import sys
import threading
import tkinter as tk
import tkinter.font as tkfont
import uuid
import webbrowser
from datetime import date, datetime, timedelta
from tkinter import filedialog
from urllib.parse import urlsplit

import customtkinter as ctk
from PIL import Image, ImageDraw, ImageFont, ImageTk

from domyslne_procesy import przykladowe_procesy

try:
    import pystray
except Exception:  # brak biblioteki -> aplikacja dziala bez zasobnika
    pystray = None

try:
    import winreg
except ImportError:
    winreg = None

try:
    import winsound
except ImportError:
    winsound = None


# ======================================================================
#  Ścieżki i stałe
# ======================================================================

APP_NAZWA = "Moje Procesy"
WERSJA = "2.0.0"
APP_ID = "MojeProcesy"
PORT_INSTANCJI = 47615

ZAMROZONY = getattr(sys, "frozen", False)
KATALOG_PROGRAMU = os.path.dirname(
    sys.executable if ZAMROZONY else os.path.abspath(__file__)
)
KATALOG_ZASOBOW = getattr(sys, "_MEIPASS", KATALOG_PROGRAMU)
KATALOG_DANYCH = os.environ.get("MOJEPROCESY_DANE") or os.path.join(
    os.environ.get("APPDATA") or KATALOG_PROGRAMU, APP_ID
)

PROCESY_PATH = os.path.join(KATALOG_DANYCH, "procesy.json")
STAN_PATH = os.path.join(KATALOG_DANYCH, "stan.json")
USTAWIENIA_PATH = os.path.join(KATALOG_DANYCH, "ustawienia.json")
TOKEN_PATH = os.path.join(KATALOG_DANYCH, "instancja.token")
IKONA_ICO = os.path.join(KATALOG_ZASOBOW, "ikona.ico")
IKONA_PNG = os.path.join(KATALOG_ZASOBOW, "ikona.png")

RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
STARY_SKROT_AUTOSTARTU = os.path.join(
    os.environ.get("APPDATA", ""),
    r"Microsoft\Windows\Start Menu\Programs\Startup\Moje Procesy.lnk",
)

# klucz -> (krótka etykieta, pełny opis, kolor)
CZESTOTLIWOSCI = {
    "codziennie": ("Codziennie", "Codziennie", "#06b6d4"),
    "tygodniowo": ("Pon. co tydzień", "Co tydzień – w poniedziałek", "#6366f1"),
    "tygodniowo_wt": ("Wt. co tydzień", "Co tydzień – we wtorek", "#3b82f6"),
    "co_2_tygodnie": ("Co 2 tygodnie", "Co 2 tygodnie – w poniedziałek", "#14b8a6"),
    "miesiecznie": ("1. dnia mies.", "Co miesiąc – 1. dnia", "#8b5cf6"),
    "miesiecznie_15": ("15. dnia mies.", "Co miesiąc – 15. dnia", "#d946ef"),
    "co_3_miesiace": ("Kwartalnie", "Co kwartał – 1 sty, kwi, lip, paź", "#f59e0b"),
    "co_6_miesiecy": ("Co pół roku", "Co pół roku – 1 stycznia i 1 lipca", "#ec4899"),
}
KOLEJNOSC = list(CZESTOTLIWOSCI)

# Kotwica dla "co 2 tygodnie": poniedziałek parzystego tygodnia ISO (5.01.2026).
# Liczenie od kotwicy zamiast parzystości numeru tygodnia - bez "dziury"
# na przełomie lat z 53 tygodniami.
KOTWICA_2_TYG = date(2026, 1, 5)

DNI_PL = ["poniedziałek", "wtorek", "środa", "czwartek", "piątek", "sobota", "niedziela"]
DNI_KROTKO = ["pon.", "wt.", "śr.", "czw.", "pt.", "sob.", "niedz."]
MIESIACE_PL = [
    "stycznia", "lutego", "marca", "kwietnia", "maja", "czerwca",
    "lipca", "sierpnia", "września", "października", "listopada", "grudnia",
]

# ---------- Paleta (jasny, ciemny) ----------
C_TLO = ("#f4f5fb", "#0e1016")
C_PANEL = ("#ffffff", "#151821")
C_KARTA = ("#ffffff", "#1a1e29")
C_KARTA_ZROBIONA = ("#f8f9fc", "#161a23")
C_RAMKA = ("#e5e7f0", "#262b39")
C_RAMKA_HOVER = ("#c7caf5", "#3d4380")
C_TEKST = ("#161827", "#e9ebf3")
C_PRZYGASZONY = ("#6b7088", "#8a90a6")
C_HOVER = ("#f0f1f8", "#1f2430")
C_AKTYWNY = ("#eceeff", "#232850")
C_POLE = ("#f6f7fb", "#11141b")
PRIMARY = "#6366f1"
PRIMARY_HOVER = "#4f46e5"
SUKCES = "#22c55e"
BLAD = "#ef4444"
OSTRZEZENIE = "#f59e0b"
KARTA_JASNA = "#ffffff"
KARTA_CIEMNA = "#1a1e29"


# ======================================================================
#  Dane
# ======================================================================

def nowy_id():
    return uuid.uuid4().hex[:12]


# Błędy oznaczające "tego pliku nie da się użyć" (brak dostępu, zła treść).
BLEDY_ODCZYTU = (OSError, ValueError, RecursionError)


def _czytaj_plik_json(sciezka, typ=object):
    # utf-8-sig: Notatnik i PowerShell potrafią dopisać BOM przy ręcznej edycji
    with open(sciezka, "r", encoding="utf-8-sig") as f:
        dane = json.load(f)
    if not isinstance(dane, typ):
        raise ValueError("nieoczekiwana struktura pliku")
    return dane


def _zapisz_json(sciezka, dane):
    """Bezpieczny zapis: najpierw plik tymczasowy, kopia .bak, potem podmiana."""
    os.makedirs(os.path.dirname(sciezka), exist_ok=True)
    tmp = sciezka + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(dane, f, ensure_ascii=False, indent=2)
        f.flush()
        os.fsync(f.fileno())
    if os.path.exists(sciezka):
        try:
            _czytaj_plik_json(sciezka)  # uszkodzony plik nie może nadpisać dobrej kopii
            shutil.copy2(sciezka, sciezka + ".bak")
        except BLEDY_ODCZYTU:
            pass
    os.replace(tmp, sciezka)


def _nazwa_z_znacznikiem(sciezka, etykieta):
    rdzen, rozszerzenie = os.path.splitext(sciezka)
    znacznik = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    return f"{rdzen}.{etykieta}-{znacznik}{rozszerzenie}"


def _wczytaj_json(sciezka, typ=object):
    """Zwraca (dane, komunikat). dane=None gdy pliku brak lub nie da się odczytać."""
    if not os.path.exists(sciezka):
        return None, None
    try:
        return _czytaj_plik_json(sciezka, typ), None
    except BLEDY_ODCZYTU:
        pass
    nazwa = os.path.basename(sciezka)
    uszkodzony = _nazwa_z_znacznikiem(sciezka, "uszkodzony")
    try:
        os.replace(sciezka, uszkodzony)
    except OSError:
        uszkodzony = sciezka
    zachowano = f"Uszkodzony plik zachowano jako: {os.path.basename(uszkodzony)}"
    kopia = sciezka + ".bak"
    try:
        dane = _czytaj_plik_json(kopia, typ)
    except BLEDY_ODCZYTU:
        return None, f"Plik {nazwa} był uszkodzony i nie dało się go odczytać.\n{zachowano}"
    if uszkodzony != sciezka:
        try:
            shutil.copy2(kopia, sciezka)
        except OSError:
            pass
    return dane, (f"Plik {nazwa} był uszkodzony – wczytano automatyczną kopię zapasową.\n"
                  f"{zachowano}")


def migruj_stare_dane():
    """Przy pierwszym uruchomieniu kopiuje procesy/stan z folderu programu (stara wersja)."""
    if os.path.exists(PROCESY_PATH):
        return
    if os.path.normcase(KATALOG_PROGRAMU) == os.path.normcase(KATALOG_DANYCH):
        return
    zrodlo = os.path.join(KATALOG_PROGRAMU, "procesy.json")
    if os.path.exists(zrodlo):
        os.makedirs(KATALOG_DANYCH, exist_ok=True)
        for nazwa in ("procesy.json", "stan.json"):
            sciezka = os.path.join(KATALOG_PROGRAMU, nazwa)
            if os.path.exists(sciezka):
                shutil.copy2(sciezka, os.path.join(KATALOG_DANYCH, nazwa))


def _zapisz_przy_starcie(sciezka, dane, ostrzezenia):
    try:
        _zapisz_json(sciezka, dane)
    except OSError as e:
        ostrzezenia.append(f"Nie udało się zapisać pliku {os.path.basename(sciezka)}: {e}")


def _normalizuj_procesy(dane):
    """Naprawia typy pól i identyfikatory. Zwraca (procesy, odrzucone, czy_zmieniono)."""
    procesy, odrzucone, zmieniono, uzyte = [], 0, False, set()
    for wpis in dane:
        nazwa = wpis.get("nazwa") if isinstance(wpis, dict) else None
        if not isinstance(nazwa, (str, int, float)) or not str(nazwa).strip():
            odrzucone += 1
            continue
        p = dict(wpis)
        p["nazwa"] = str(nazwa)
        czest = p.get("czestotliwosc")
        if not isinstance(czest, str) or czest not in CZESTOTLIWOSCI:
            p["czestotliwosc"] = "codziennie"
        for pole in ("link", "uwagi"):
            if not isinstance(p.get(pole), str):
                p[pole] = ""
        pid = str(p.get("id") or "")
        if not pid or pid in uzyte:  # duplikat dzieliłby historię wykonania
            pid = nowy_id()
        p["id"] = pid
        uzyte.add(pid)
        zmieniono = zmieniono or p != wpis
        procesy.append(p)
    return procesy, odrzucone, zmieniono


def wczytaj_procesy(ostrzezenia):
    dane, komunikat = _wczytaj_json(PROCESY_PATH, list)
    if komunikat:
        ostrzezenia.append(komunikat)
    if dane is None:
        procesy = przykladowe_procesy()
        for p in procesy:
            p["id"] = nowy_id()
            p["dodano"] = str(date.today())  # bez "zaległości" sprzed instalacji
        _zapisz_przy_starcie(PROCESY_PATH, procesy, ostrzezenia)
        return procesy
    procesy, odrzucone, zmieniono = _normalizuj_procesy(dane)
    if odrzucone:
        kopia = _nazwa_z_znacznikiem(PROCESY_PATH, "odrzucone")
        try:
            shutil.copy2(PROCESY_PATH, kopia)
        except OSError:
            return procesy  # bez kopii nie nadpisujemy oryginału
        ostrzezenia.append(
            f"Pominięto błędne wpisy w pliku procesów: {odrzucone}.\n"
            f"Oryginał zachowano jako: {os.path.basename(kopia)}")
    if odrzucone or zmieniono:
        # zapis od razu: nadane identyfikatory muszą przetrwać restart
        _zapisz_przy_starcie(PROCESY_PATH, procesy, ostrzezenia)
    return procesy


def wczytaj_stan(ostrzezenia):
    stan, komunikat = _wczytaj_json(STAN_PATH, dict)
    if komunikat:
        ostrzezenia.append(komunikat)
    if stan is None:
        return {"ostatnio_zrobione": {}}
    # Migracja ze starego formatu {"data": ..., "zrobione": [...]}
    if isinstance(stan.get("zrobione"), list) and "ostatnio_zrobione" not in stan:
        data_str = stan.get("data", str(date.today()))
        stan = {"ostatnio_zrobione": {str(pid): data_str for pid in stan["zrobione"]}}
    if not isinstance(stan.get("ostatnio_zrobione"), dict):
        stan["ostatnio_zrobione"] = {}
    return stan


USTAWIENIA_DOMYSLNE = {
    "motyw": "System",            # System / Light / Dark
    "przypomnienia": True,
    "przypomnienia_min": 90,
    "do_zasobnika": True,         # zamknięcie okna chowa do zasobnika
    "pokazano_info_zasobnik": False,
}


def _ustawienie_poprawne(klucz, wartosc):
    if klucz == "motyw":
        return wartosc in ("System", "Light", "Dark")
    if klucz == "przypomnienia_min":
        return type(wartosc) is int and 1 <= wartosc <= 24 * 60
    return isinstance(wartosc, bool)


def wczytaj_ustawienia():
    dane, _ = _wczytaj_json(USTAWIENIA_PATH, dict)
    ust = dict(USTAWIENIA_DOMYSLNE)
    if dane:
        ust.update({k: v for k, v in dane.items()
                    if k in USTAWIENIA_DOMYSLNE and _ustawienie_poprawne(k, v)})
    return ust


def popraw_link(link):
    """Bezpieczny adres http(s), "" dla pustego pola albo None dla niedozwolonego.

    Inne schematy (file:, ścieżki sieciowe, protokoły programów) Windows
    potrafi uruchomić jako program, więc nie są przekazywane do systemu.
    """
    link = (link or "").strip()
    if not link:
        return ""
    if "\\" in link or any(z.isspace() or not z.isprintable() for z in link):
        return None
    if "://" not in link:
        link = "https://" + link
    try:
        czesci = urlsplit(link)
        czesci.port  # noqa: B018 - ValueError dla niepoprawnego portu
    except ValueError:
        return None
    if czesci.scheme not in ("http", "https") or not czesci.hostname or "@" in czesci.netloc:
        return None
    return link


# ======================================================================
#  Logika terminów
# ======================================================================

def _tydzien_parzysty(poniedzialek):
    return ((poniedzialek - KOTWICA_2_TYG).days // 7) % 2 == 0


def proces_dzisiaj(proces, dzien=None):
    """Czy proces przypada na podany dzień."""
    dzien = dzien or date.today()
    f = proces["czestotliwosc"]
    if f == "codziennie":
        return True
    if f == "tygodniowo":
        return dzien.weekday() == 0
    if f == "tygodniowo_wt":
        return dzien.weekday() == 1
    if f == "co_2_tygodnie":
        return dzien.weekday() == 0 and _tydzien_parzysty(dzien)
    if f == "miesiecznie":
        return dzien.day == 1
    if f == "miesiecznie_15":
        return dzien.day == 15
    if f == "co_3_miesiace":
        return dzien.day == 1 and dzien.month in (1, 4, 7, 10)
    if f == "co_6_miesiecy":
        return dzien.day == 1 and dzien.month in (1, 7)
    return False


def ostatnia_data_naleznosci(proces, dzien=None):
    """Najnowsza data (≤ dziś), na którą przypadał proces."""
    dzien = dzien or date.today()
    f = proces["czestotliwosc"]
    if f == "codziennie":
        return dzien
    if f == "tygodniowo":
        return dzien - timedelta(days=dzien.weekday())
    if f == "tygodniowo_wt":
        return dzien - timedelta(days=(dzien.weekday() - 1) % 7)
    if f == "co_2_tygodnie":
        pon = dzien - timedelta(days=dzien.weekday())
        return pon if _tydzien_parzysty(pon) else pon - timedelta(weeks=1)
    if f == "miesiecznie":
        return date(dzien.year, dzien.month, 1)
    if f == "miesiecznie_15":
        if dzien.day >= 15:
            return date(dzien.year, dzien.month, 15)
        if dzien.month == 1:
            return date(dzien.year - 1, 12, 15)
        return date(dzien.year, dzien.month - 1, 15)
    if f == "co_3_miesiace":
        for m in (10, 7, 4, 1):
            d = date(dzien.year, m, 1)
            if d <= dzien:
                return d
        return date(dzien.year - 1, 10, 1)
    if f == "co_6_miesiecy":
        for m in (7, 1):
            d = date(dzien.year, m, 1)
            if d <= dzien:
                return d
        return date(dzien.year - 1, 7, 1)
    return dzien


def nastepny_termin(proces, dzien=None):
    """Najbliższy termin PO podanym dniu."""
    dzien = dzien or date.today()
    for i in range(1, 400):
        d = dzien + timedelta(days=i)
        if proces_dzisiaj(proces, d):
            return d
    return None


def ostatnio_zrobiony(proces, stan):
    wartosc = stan.get("ostatnio_zrobione", {}).get(str(proces["id"]))
    try:
        return date.fromisoformat(wartosc) if wartosc else None
    except (TypeError, ValueError):
        return None


def proces_oczekuje(proces, stan, dzien=None):
    """Czy proces jest zaległy lub dziś wymagany i jeszcze nieodhaczony.
    Niezrobione zadania nie znikają z dniem - zostają aż do odhaczenia.
    Nowo dodany proces nie jest zaległy za terminy sprzed swojego dodania."""
    dzien = dzien or date.today()
    naleznosc = ostatnia_data_naleznosci(proces, dzien)
    ostatni = ostatnio_zrobiony(proces, stan)
    if ostatni is None:
        dodano = proces.get("dodano")
        try:
            if dodano and date.fromisoformat(dodano) > naleznosc:
                return False
        except (TypeError, ValueError):
            pass
        return True
    return ostatni < naleznosc


def zrobiony_dzisiaj(proces, stan):
    return ostatnio_zrobiony(proces, stan) == date.today()


def data_dluga(d):
    return f"{DNI_PL[d.weekday()].capitalize()}, {d.day} {MIESIACE_PL[d.month - 1]} {d.year}"


def data_krotka(d):
    dzis = date.today()
    if d == dzis:
        return "dziś"
    if d == dzis + timedelta(days=1):
        return "jutro"
    if d == dzis - timedelta(days=1):
        return "wczoraj"
    rok = "" if d.year == dzis.year else f".{d.year}"
    return f"{DNI_KROTKO[d.weekday()]} {d.day:02d}.{d.month:02d}{rok}"


def odmiana(n, jeden, kilka, wiele):
    if n == 1:
        return jeden
    if 2 <= n % 10 <= 4 and not 12 <= n % 100 <= 14:
        return kilka
    return wiele


# ======================================================================
#  System: autostart, pojedyncza instancja, okna Windows
# ======================================================================

def polecenie_autostartu():
    if ZAMROZONY:
        return f'"{sys.executable}"'
    pythonw = os.path.join(os.path.dirname(sys.executable), "pythonw.exe")
    return f'"{pythonw}" "{os.path.abspath(__file__)}"'


def autostart_wlaczony():
    if os.path.exists(STARY_SKROT_AUTOSTARTU):
        return True
    if winreg is None:
        return False
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as k:
            winreg.QueryValueEx(k, APP_ID)
            return True
    except OSError:
        return False


def ustaw_autostart(wlacz):
    if winreg is None:
        return
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as k:
        if wlacz:
            winreg.SetValueEx(k, APP_ID, 0, winreg.REG_SZ, polecenie_autostartu())
        else:
            try:
                winreg.DeleteValue(k, APP_ID)
            except OSError:
                pass
    # stary skrót usuwamy zawsze - razem z wpisem Run uruchamiałby aplikację dwa razy
    if os.path.exists(STARY_SKROT_AUTOSTARTU):
        try:
            os.remove(STARY_SKROT_AUTOSTARTU)
        except OSError:
            pass


def zajmij_instancje():
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
        s.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
    try:
        s.bind(("127.0.0.1", PORT_INSTANCJI))
        s.listen(5)
        return s
    except OSError:
        s.close()
        return None


def token_instancji():
    """Sekret bieżącego użytkownika: tylko jego procesy mogą sterować aplikacją."""
    try:
        os.makedirs(KATALOG_DANYCH, exist_ok=True)
        try:
            with open(TOKEN_PATH, "r", encoding="ascii") as f:
                token = f.read().strip()
        except (FileNotFoundError, UnicodeDecodeError):
            token = ""  # nosec B105
        if len(token) != 32:
            token = secrets.token_hex(16)
            with open(TOKEN_PATH, "w", encoding="ascii") as f:
                f.write(token)
        return token
    except OSError:
        return ""


def wyslij_do_instancji(wiadomosc, token):
    """True tylko wtedy, gdy nasza działająca instancja potwierdziła polecenie."""
    try:
        with socket.create_connection(("127.0.0.1", PORT_INSTANCJI), timeout=2) as c:
            c.sendall(f"{token} {wiadomosc}".encode("utf-8"))
            return c.recv(2) == b"OK"
    except OSError:
        return False


def obsluz_polaczenie(polaczenie, token):
    """Zwraca polecenie z poprawnie uwierzytelnionego połączenia albo None."""
    try:
        polaczenie.settimeout(2)
        czesci = polaczenie.recv(128).split()
        if (len(czesci) == 2 and secrets.compare_digest(czesci[0], token.encode("ascii"))
                and czesci[1] in (b"pokaz", b"zakoncz")):
            polaczenie.sendall(b"OK")
            return czesci[1].decode("ascii")
    except OSError:
        pass
    return None


def uruchom_nasluch(gniazdo, token, kolejka):
    """Wątek przyjmujący polecenia od kolejnych uruchomień i od instalatora."""
    def petla():
        while True:
            try:
                polaczenie, _ = gniazdo.accept()
            except OSError:
                return
            with polaczenie:
                polecenie = obsluz_polaczenie(polaczenie, token)
            if polecenie:
                kolejka.put(polecenie)

    threading.Thread(target=petla, daemon=True).start()


def obszar_roboczy():
    """Prostokąt pulpitu bez paska zadań (lewo, góra, prawo, dół)."""
    try:
        class RECT(ctypes.Structure):
            _fields_ = [("l", ctypes.c_long), ("t", ctypes.c_long),
                        ("r", ctypes.c_long), ("b", ctypes.c_long)]
        r = RECT()
        ctypes.windll.user32.SystemParametersInfoW(0x30, 0, ctypes.byref(r), 0)
        return r.l, r.t, r.r, r.b
    except Exception:
        return None


def zaokraglij_okno(okno):
    """Windows 11: zaokrąglone rogi okna bez ramki."""
    try:
        hwnd = ctypes.windll.user32.GetParent(okno.winfo_id()) or okno.winfo_id()
        wartosc = ctypes.c_int(2)  # DWMWCP_ROUND
        ctypes.windll.dwmapi.DwmSetWindowAttribute(
            hwnd, 33, ctypes.byref(wartosc), ctypes.sizeof(wartosc)
        )
    except Exception:
        pass


# ======================================================================
#  Grafika pomocnicza
# ======================================================================

def _hex_rgb(k):
    k = k.lstrip("#")
    return tuple(int(k[i:i + 2], 16) for i in (0, 2, 4))


def mieszaj(k1, k2, t):
    a, b = _hex_rgb(k1), _hex_rgb(k2)
    return "#%02x%02x%02x" % tuple(round(a[i] + (b[i] - a[i]) * t) for i in range(3))


def kolory_chipa(kolor):
    """(tło, tekst) chipa - jasny i ciemny wariant."""
    tlo = (mieszaj(kolor, KARTA_JASNA, 0.87), mieszaj(kolor, KARTA_CIEMNA, 0.80))
    tekst = (mieszaj(kolor, "#000000", 0.25), mieszaj(kolor, "#ffffff", 0.35))
    return tlo, tekst


def obraz_pierscienia(procent, rozmiar, kolor_toru, kolor, grubosc=10):
    skala = 4
    s = rozmiar * skala
    grubosc = grubosc * skala
    img = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    pole = (grubosc // 2, grubosc // 2, s - grubosc // 2 - 1, s - grubosc // 2 - 1)
    d.ellipse(pole, outline=kolor_toru, width=grubosc)
    if procent > 0:
        import math
        koniec = -90 + 360 * min(procent, 1.0)
        d.arc(pole, start=-90, end=koniec, fill=kolor, width=grubosc)
        if procent < 1:
            r = (s - grubosc) / 2
            c = s / 2
            for kat in (-90, koniec):
                x = c + r * math.cos(math.radians(kat))
                y = c + r * math.sin(math.radians(kat))
                d.ellipse((x - grubosc / 2, y - grubosc / 2, x + grubosc / 2, y + grubosc / 2),
                          fill=kolor)
    return img.resize((rozmiar, rozmiar), Image.LANCZOS)


def wczytaj_ikone_png(rozmiar):
    try:
        return Image.open(IKONA_PNG).convert("RGBA").resize((rozmiar, rozmiar), Image.LANCZOS)
    except Exception:
        img = Image.new("RGBA", (rozmiar, rozmiar), (0, 0, 0, 0))
        ImageDraw.Draw(img).rounded_rectangle((0, 0, rozmiar - 1, rozmiar - 1),
                                              radius=rozmiar // 4, fill=PRIMARY)
        return img


def obraz_zasobnika(liczba):
    img = wczytaj_ikone_png(64)
    if liczba > 0:
        d = ImageDraw.Draw(img)
        d.ellipse((30, 30, 64, 64), fill="#ef4444", outline="white", width=3)
        tekst = str(liczba) if liczba < 100 else "99"
        try:
            font = ImageFont.truetype("segoeuib.ttf", 24 if len(tekst) == 1 else 19)
        except OSError:
            font = ImageFont.load_default()
        d.text((47, 47), tekst, fill="white", font=font, anchor="mm")
    return img


# ======================================================================
#  Czcionki
# ======================================================================

_RODZINA_NAGLOWKI = "Segoe UI"
_RODZINA_TEKST = "Segoe UI"
_CZCIONKI = {}


def ustaw_rodziny_czcionek():
    global _RODZINA_NAGLOWKI, _RODZINA_TEKST
    dostepne = set(tkfont.families())
    if "Segoe UI Variable Display" in dostepne:
        _RODZINA_NAGLOWKI = "Segoe UI Variable Display"
    if "Segoe UI Variable Text" in dostepne:
        _RODZINA_TEKST = "Segoe UI Variable Text"


def F(rozmiar, gruba=False, przekreslona=False, naglowek=False):
    klucz = (rozmiar, gruba, przekreslona, naglowek)
    if klucz not in _CZCIONKI:
        _CZCIONKI[klucz] = ctk.CTkFont(
            family=_RODZINA_NAGLOWKI if naglowek else _RODZINA_TEKST,
            size=rozmiar,
            weight="bold" if gruba else "normal",
            overstrike=przekreslona,
        )
    return _CZCIONKI[klucz]


# --- Lekkie elementy (zwykły Tk + grafika z Pillow) --------------------
# Listy kart budujemy ze zwykłych widżetów Tk, bo widżety CustomTkinter są
# przy kilkuset sztukach bardzo wolne. Zaokrąglone kształty rysuje Pillow
# (z wygładzaniem), więc wyglądają nawet lepiej.

_SKALA = 1.0
_FT = {}
_OBRAZY = {}


def px(v):
    return max(1, round(v * _SKALA))


def FT(rozmiar, gruba=False, przekreslona=False, naglowek=False):
    """Czcionka dla zwykłych widżetów Tk (przeskalowana do DPI)."""
    klucz = (rozmiar, gruba, przekreslona, naglowek)
    if klucz not in _FT:
        _FT[klucz] = tkfont.Font(
            family=_RODZINA_NAGLOWKI if naglowek else _RODZINA_TEKST,
            size=-px(rozmiar), weight="bold" if gruba else "normal",
            overstrike=przekreslona,
        )
    return _FT[klucz]


def K(kolor):
    """Kolor dla bieżącego motywu (para jasny/ciemny -> jeden kolor)."""
    if isinstance(kolor, (tuple, list)):
        return kolor[1] if ctk.get_appearance_mode() == "Dark" else kolor[0]
    return kolor


def _obraz(klucz, tworz):
    if klucz not in _OBRAZY:
        _OBRAZY[klucz] = ImageTk.PhotoImage(tworz())
    return _OBRAZY[klucz]


def img_prostokat(w, h, r, fill, outline=None, grubosc=0):
    """Zaokrąglony prostokąt (wymiary w pikselach fizycznych)."""
    def tworz():
        ss = 4
        im = Image.new("RGBA", (w * ss, h * ss), (0, 0, 0, 0))
        ImageDraw.Draw(im).rounded_rectangle(
            (0, 0, w * ss - 1, h * ss - 1), radius=r * ss, fill=fill,
            outline=outline, width=grubosc * ss)
        return im.resize((w, h), Image.LANCZOS)
    return _obraz(("rr", w, h, r, fill, outline, grubosc), tworz)


def img_checkbox(rozmiar, zaznaczony, kolor, ramka, tlo_pola):
    def tworz():
        ss = 4
        S = rozmiar * ss
        im = Image.new("RGBA", (S, S), (0, 0, 0, 0))
        d = ImageDraw.Draw(im)
        gr = max(2, round(rozmiar / 11)) * ss
        d.rounded_rectangle((ss, ss, S - ss - 1, S - ss - 1), radius=round(rozmiar * 0.3) * ss,
                            fill=kolor if zaznaczony else tlo_pola,
                            outline=kolor if zaznaczony else ramka, width=gr)
        if zaznaczony:
            pkt = [(0.28 * S, 0.52 * S), (0.44 * S, 0.67 * S), (0.73 * S, 0.36 * S)]
            szer = round(S * 0.105)
            d.line(pkt, fill="white", width=szer, joint="curve")
            for x, y in (pkt[0], pkt[-1]):
                d.ellipse((x - szer / 2, y - szer / 2, x + szer / 2, y + szer / 2), fill="white")
        return im.resize((rozmiar, rozmiar), Image.LANCZOS)
    return _obraz(("cb", rozmiar, zaznaczony, kolor, ramka, tlo_pola), tworz)


def img_kolo(rozmiar, kolor):
    def tworz():
        ss = 4
        im = Image.new("RGBA", (rozmiar * ss, rozmiar * ss), (0, 0, 0, 0))
        ImageDraw.Draw(im).ellipse((0, 0, rozmiar * ss - 1, rozmiar * ss - 1), fill=kolor)
        return im.resize((rozmiar, rozmiar), Image.LANCZOS)
    return _obraz(("kolo", rozmiar, kolor), tworz)


def img_rog(r, fill, ramka, b, cwiartka):
    """Ćwiartka zaokrąglonego prostokąta z obramowaniem (do składania kart z kawałków)."""
    def tworz():
        ss = 4
        S = 2 * r * ss
        im = Image.new("RGBA", (S, S), (0, 0, 0, 0))
        ImageDraw.Draw(im).rounded_rectangle((0, 0, S - 1, S - 1), radius=r * ss,
                                             fill=fill, outline=ramka, width=b * ss)
        im = im.resize((2 * r, 2 * r), Image.LANCZOS)
        x, y = (cwiartka % 2) * r, (cwiartka // 2) * r
        return im.crop((x, y, x + r, y + r))
    return _obraz(("rog", r, fill, ramka, b, cwiartka), tworz)


class PasekPrzewijania(tk.Canvas):
    """Smukły, zaokrąglony pasek przewijania."""

    def __init__(self, master, bg, canvas):
        super().__init__(master, width=px(10), bg=bg, highlightthickness=0, bd=0)
        self.cel = canvas
        self.lo, self.hi = 0.0, 1.0
        self.hover = False
        self._start = (0, 0.0)
        self.bind("<Configure>", lambda e: self._rysuj())
        self.bind("<Enter>", lambda e: self._ustaw_hover(True))
        self.bind("<Leave>", lambda e: self._ustaw_hover(False))
        self.bind("<Button-1>", self._klik)
        self.bind("<B1-Motion>", self._przeciagnij)

    def set(self, lo, hi):
        self.lo, self.hi = float(lo), float(hi)
        self._rysuj()

    def _ustaw_hover(self, h):
        self.hover = h
        self._rysuj()

    def _rysuj(self):
        self.delete("all")
        if self.lo <= 0 and self.hi >= 1:
            return
        h, w = self.winfo_height(), self.winfo_width()
        y1, y2 = self.lo * h, self.hi * h
        if y2 - y1 < px(30):
            y2 = y1 + px(30)
        szer = px(6) if self.hover else px(4)
        x1, x2 = (w - szer) / 2, (w + szer) / 2
        kolor = K(("#b4b8cc", "#4a5064")) if self.hover else K(("#d3d6e3", "#30364a"))
        r = szer / 2
        self.create_oval(x1, y1, x2, y1 + szer, fill=kolor, outline=kolor)
        self.create_oval(x1, y2 - szer, x2, y2, fill=kolor, outline=kolor)
        self.create_rectangle(x1, y1 + r, x2, y2 - r, fill=kolor, outline=kolor)

    def _klik(self, e):
        h = max(1, self.winfo_height())
        if not self.lo * h <= e.y <= self.hi * h:
            self.cel.yview_moveto(e.y / h - (self.hi - self.lo) / 2)
        self._start = (e.y, self.cel.yview()[0])

    def _przeciagnij(self, e):
        y0, lo0 = self._start
        self.cel.yview_moveto(lo0 + (e.y - y0) / max(1, self.winfo_height()))


class ListaKart(tk.Frame):
    """Cała lista (statystyki, sekcje, karty) rysowana na jednym Canvas.
    Elementy rysunku są setki razy tańsze niż osobne widżety, więc nawet
    na wolnym komputerze lista przebudowuje się natychmiast."""

    def __init__(self, master, app):
        super().__init__(master, bg=K(C_TLO))
        self.app = app
        self.c = tk.Canvas(self, bg=K(C_TLO), highlightthickness=0, bd=0,
                           yscrollincrement=px(24))
        self.pasek = PasekPrzewijania(self, K(C_TLO), self.c)
        self.c.configure(yscrollcommand=self.pasek.set)
        self.c.grid(row=0, column=0, sticky="nsew")
        self.pasek.grid(row=0, column=1, sticky="ns", padx=(px(2), px(4)), pady=px(6))
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(0, weight=1)
        self.elementy = []
        self._szer = 0
        self._wys = 0
        self._po = None
        self._tymczasowe = []
        self.c.bind("<Configure>", self._zmiana_rozmiaru)

    # ---------- API ----------

    def ustaw(self, elementy, na_gore=True):
        self.elementy = elementy
        self.rysuj()
        if na_gore:
            self.c.yview_moveto(0)

    def przewin(self, delta):
        if self.c.yview() != (0.0, 1.0):
            self.c.yview_scroll(int(-delta / 120 * 2), "units")

    def zmien_motyw(self):
        bg = K(C_TLO)
        for w in (self, self.c, self.pasek):
            w.configure(bg=bg)
        self.rysuj()

    # ---------- rysowanie ----------

    def _zmiana_rozmiaru(self, e):
        if e.width != self._szer:
            self._szer = e.width
            if self._po:
                self.after_cancel(self._po)
            self._po = self.after(25, self.rysuj)
        else:
            self._region()

    def _region(self):
        h = max(self._wys, self.c.winfo_height())
        self.c.configure(scrollregion=(0, 0, self.c.winfo_width(), h))

    def rysuj(self):
        self._po = None
        c = self.c
        c.delete("all")
        c.configure(cursor="")
        self._tymczasowe = []
        self._n = 0
        W = c.winfo_width()
        if W < 100:
            return
        x1, x2 = px(12), W - px(10)
        y = px(4)
        for el in self.elementy:
            typ = el[0]
            if typ == "statystyki":
                y = self._statystyki(x1, x2, y)
            elif typ == "sekcja":
                y = self._sekcja(x1, y, *el[1:])
            elif typ == "karta":
                y = self._karta(x1, x2, y, el[1], el[2])
            elif typ == "pusty":
                y = self._pusty(x1, x2, y, *el[1:])
        self._wys = y + px(28)
        self._region()

    def _tlo(self, x1, y1, x2, y2, r, fill, ramka, tag):
        """Zaokrąglone tło z obramowaniem: 4 wygładzone narożniki + prostokąty."""
        c, b = self.c, px(1)
        x1, y1, x2, y2 = int(x1), int(y1), int(x2), int(y2)
        t = (tag, tag + "_tlo")
        bok = [
            c.create_rectangle(x1 + r, y1, x2 - r, y1 + b, fill=ramka, outline="", tags=t),
            c.create_rectangle(x1 + r, y2 - b, x2 - r, y2, fill=ramka, outline="", tags=t),
            c.create_rectangle(x1, y1 + r, x1 + b, y2 - r, fill=ramka, outline="", tags=t),
            c.create_rectangle(x2 - b, y1 + r, x2, y2 - r, fill=ramka, outline="", tags=t),
        ]
        c.create_rectangle(x1 + r, y1 + b, x2 - r, y2 - b, fill=fill, outline="", tags=t)
        c.create_rectangle(x1 + b, y1 + r, x2 - b, y2 - r, fill=fill, outline="", tags=t)
        narozniki = [(x1, y1), (x2 - r, y1), (x1, y2 - r), (x2 - r, y2 - r)]
        rogi = [c.create_image(x, y, image=img_rog(r, fill, ramka, b, q), anchor="nw", tags=t)
                for q, (x, y) in enumerate(narozniki)]
        c.tag_lower(tag + "_tlo")
        return bok, rogi, r, fill, b

    def _ustaw_ramke(self, info, ramka):
        bok, rogi, r, fill, b = info
        for i in bok:
            self.c.itemconfigure(i, fill=ramka)
        for q, i in enumerate(rogi):
            self.c.itemconfigure(i, image=img_rog(r, fill, ramka, b, q))

    def _klikalny(self, tag, polecenie, na_wejscie=None, na_wyjscie=None):
        c = self.c

        def wej(e):
            c.configure(cursor="hand2")
            if na_wejscie:
                na_wejscie()

        def wyj(e):
            c.configure(cursor="")
            if na_wyjscie:
                na_wyjscie()

        c.tag_bind(tag, "<Enter>", wej)
        c.tag_bind(tag, "<Leave>", wyj)
        c.tag_bind(tag, "<ButtonRelease-1>", lambda e: self.after_idle(polecenie))

    def _chip(self, x, y, tekst, kolor, tag, polecenie=None):
        c = self.c
        f = FT(11, True)
        w, h = f.measure(tekst) + px(18), px(24)
        tlo, fg = kolory_chipa(kolor)
        tid = self._nowy_tag()
        im = c.create_image(x, y, image=img_prostokat(w, h, px(7), K(tlo)), anchor="nw",
                            tags=(tag, tid))
        c.create_text(x + w / 2, y + h / 2, text=tekst, font=f, fill=K(fg), tags=(tag, tid))
        if polecenie:
            hover = img_prostokat(w, h, px(7), K((mieszaj(kolor, KARTA_JASNA, 0.72),
                                                  mieszaj(kolor, KARTA_CIEMNA, 0.6))))
            normal = img_prostokat(w, h, px(7), K(tlo))
            self._klikalny(tid, polecenie, lambda: c.itemconfigure(im, image=hover),
                           lambda: c.itemconfigure(im, image=normal))
        return w

    def _nowy_tag(self):
        self._n += 1
        return f"e{self._n}"

    def _karta(self, x1, x2, y, proces, tryb_dzis):
        c, app = self.c, self.app
        tag = self._nowy_tag()
        kolor = CZESTOTLIWOSCI.get(proces["czestotliwosc"], ("", "", PRIMARY))[2]
        oczekuje = proces_oczekuje(proces, app.stan)
        zrobione = tryb_dzis and not oczekuje
        bg = K(C_KARTA)
        pad = px(16)

        x_paska = x1 + px(18)
        x = x_paska + px(16)
        if tryb_dzis:
            cb_tag = self._nowy_tag()
            rozm = px(24)
            cb = c.create_image(x, y + pad, anchor="nw", tags=(tag, cb_tag), image=img_checkbox(
                rozm, zrobione, kolor, K(("#9aa0b8", "#5b6278")), K(C_POLE)))
            hover = img_checkbox(rozm, zrobione, kolor, kolor, K(C_POLE))
            normal = c.itemcget(cb, "image")

            def przelacz():
                self._przelacz(proces, not zrobione)

            self._klikalny(cb_tag, przelacz, lambda: c.itemconfigure(cb, image=hover),
                           lambda: c.itemconfigure(cb, image=normal))
            x += rozm + px(14)
        else:
            x += px(2)

        x_akcji = x2 - px(14) - px(32) * 2 - px(4)
        szer = max(px(120), x_akcji - px(14) - x)

        # tytuł + uwagi
        t = c.create_text(x, y + pad, text=proces["nazwa"], anchor="nw", width=szer,
                          font=FT(14, not zrobione, zrobione),
                          fill=K(C_PRZYGASZONY if zrobione else C_TEKST), tags=(tag,))
        if tryb_dzis:
            ttag = self._nowy_tag()
            c.addtag_withtag(ttag, t)
            self._klikalny(ttag, lambda: self._przelacz(proces, not zrobione))
        dol = c.bbox(t)[3]
        uwagi = (proces.get("uwagi") or "").strip()
        if uwagi:
            u = c.create_text(x, dol + px(3), text=uwagi, anchor="nw", width=szer,
                              font=FT(12), fill=K(C_PRZYGASZONY), tags=(tag,))
            dol = c.bbox(u)[3]

        # chipy (zawijane do kolejnych linii)
        ly = dol + px(11)
        cx = x
        h_chip = px(24)

        def miejsce(w):
            nonlocal cx, ly
            if cx > x and cx + w > x + szer:
                cx = x
                ly += h_chip + px(6)

        dzis = date.today()
        chipy = []
        czest = CZESTOTLIWOSCI.get(proces["czestotliwosc"])
        chipy.append((czest[0] if czest else proces["czestotliwosc"], kolor, None))
        if oczekuje:
            nalezn = ostatnia_data_naleznosci(proces)
            if nalezn < dzis:
                dni = (dzis - nalezn).days
                chipy.append((f"⚠  Zaległe od {data_krotka(nalezn)}  ·  {dni} "
                              f"{odmiana(dni, 'dzień', 'dni', 'dni')}", OSTRZEZENIE, None))
            elif not tryb_dzis:
                chipy.append(("●  Do zrobienia dziś", PRIMARY, None))
        else:
            ostatni = ostatnio_zrobiony(proces, app.stan)
            if ostatni:
                chipy.append((f"✓  Zrobione {data_krotka(ostatni)}", SUKCES, None))
        link = (proces.get("link") or "").strip()
        if link:
            chipy.append(("↗  Otwórz link", PRIMARY, lambda: app.otworz_link(link)))
        elif "UZUPEŁNIJ LINK" in (proces.get("uwagi") or ""):
            chipy.append(("+  Dodaj brakujący link", BLAD, lambda: app.edytuj_proces(proces)))

        f = FT(11, True)
        for tekst, kol, polecenie in chipy:
            miejsce(f.measure(tekst) + px(18))
            cx += self._chip(cx, ly, tekst, kol, tag, polecenie) + px(6)
        if not tryb_dzis and not oczekuje:
            nast = nastepny_termin(proces)
            if nast:
                tekst = f"Następny termin: {data_krotka(nast)}"
                miejsce(FT(11).measure(tekst) + px(6))
                c.create_text(cx + px(4), ly + h_chip / 2, text=tekst, anchor="w", font=FT(11),
                              fill=K(C_PRZYGASZONY), tags=(tag,))
        dol = ly + h_chip

        # przyciski edytuj / usuń
        ay = y + pad - px(4)
        for j, (symbol, polecenie, tlo_h, fg_h, czc) in enumerate([
                ("✎", lambda: app.edytuj_proces(proces), C_HOVER, C_TEKST, FT(15)),
                ("✕", lambda: app.usun_proces(proces), ("#fde8e8", "#3a1d24"), BLAD, FT(13))]):
            bx = x_akcji + j * (px(32) + px(4))
            btag = self._nowy_tag()
            normal = img_prostokat(px(32), px(32), px(9), bg)
            hover = img_prostokat(px(32), px(32), px(9), K(tlo_h))
            im = c.create_image(bx, ay, image=normal, anchor="nw", tags=(tag, btag))
            tx = c.create_text(bx + px(16), ay + px(16), text=symbol, font=czc,
                               fill=K(C_PRZYGASZONY), tags=(tag, btag))
            self._klikalny(
                btag, polecenie,
                lambda im=im, tx=tx, h=hover, fh=fg_h: (c.itemconfigure(im, image=h),
                                                       c.itemconfigure(tx, fill=K(fh))),
                lambda im=im, tx=tx, n=normal: (c.itemconfigure(im, image=n),
                                                c.itemconfigure(tx, fill=K(C_PRZYGASZONY))))

        y2 = max(dol, ay + px(32)) + pad
        c.create_line(x_paska, y + px(19), x_paska, y2 - px(19), width=px(4),
                      fill=K(C_RAMKA) if zrobione else kolor, capstyle="round", tags=(tag,))
        info = self._tlo(x1, y, x2, y2, px(14), bg, K(C_RAMKA), tag)
        c.tag_bind(tag, "<Enter>", lambda e: self._ustaw_ramke(info, K(C_RAMKA_HOVER)), add="+")
        c.tag_bind(tag, "<Leave>", lambda e: self._ustaw_ramke(info, K(C_RAMKA)), add="+")
        return y2 + px(10)

    def _przelacz(self, proces, zrobione):
        self.app.ustaw_zrobione(proces, zrobione)
        self.rysuj()

    def _sekcja(self, x1, y, nazwa, n, kolor):
        c = self.c
        y += px(14)
        srodek = y + px(10)
        c.create_image(x1 + px(8), srodek, image=img_kolo(px(8), kolor), anchor="w")
        f = FT(11, True)
        tekst = nazwa.upper()
        c.create_text(x1 + px(24), srodek, text=tekst, anchor="w", font=f,
                      fill=K(C_PRZYGASZONY))
        x = x1 + px(24) + f.measure(tekst) + px(10)
        tlo, fg = kolory_chipa(kolor)
        f2 = FT(10, True)
        w = max(px(22), f2.measure(str(n)) + px(12))
        c.create_image(x, srodek, image=img_prostokat(w, px(19), px(6), K(tlo)), anchor="w")
        c.create_text(x + w / 2, srodek, text=str(n), font=f2, fill=K(fg))
        return y + px(20) + px(8)

    def _pusty(self, x1, x2, y, symbol, tytul, opis):
        c = self.c
        sx = (x1 + x2) / 2
        y += px(60)
        tlo, fg = kolory_chipa(SUKCES if symbol == "✓" else PRIMARY)
        c.create_image(sx, y, image=img_kolo(px(76), K(tlo)), anchor="n")
        c.create_text(sx, y + px(38), text=symbol, font=FT(30, True), fill=K(fg))
        c.create_text(sx, y + px(96), text=tytul, font=FT(19, True, naglowek=True),
                      fill=K(C_TEKST), anchor="n")
        c.create_text(sx, y + px(128), text=opis, font=FT(13), fill=K(C_PRZYGASZONY),
                      anchor="n", width=x2 - x1 - px(40), justify="center")
        return y + px(170)

    def _statystyki(self, x1, x2, y):
        c, app = self.c, self.app
        oczek, zalegle, zrobione = app._policz_dzis()
        wszystkie = len(oczek) + zrobione
        procent = zrobione / wszystkie if wszystkie else 1.0
        kolor = SUKCES if procent >= 1 else PRIMARY
        bg = K(C_KARTA)
        odstep = px(12)
        jedn = (x2 - x1 - 3 * odstep) / 9
        szer = [3 * jedn, 2 * jedn, 2 * jedn, 2 * jedn]
        tag = self._nowy_tag()

        # karta postępu
        k1, k2 = x1, x1 + szer[0]
        rozm = px(84)
        obraz = ImageTk.PhotoImage(
            obraz_pierscienia(procent, rozm, K(("#e8e9f3", "#272c3b")), kolor, px(9)))
        self._tymczasowe.append(obraz)
        tx = k1 + px(20) + rozm + px(18)
        tw = max(px(80), k2 - px(18) - tx)
        a = c.create_text(tx, y + px(24), text="Postęp dnia", anchor="nw", font=FT(12, True),
                          fill=K(C_PRZYGASZONY), width=tw, tags=(tag,))
        b = c.create_text(tx, c.bbox(a)[3] + px(2), text=f"{zrobione} z {wszystkie}",
                          anchor="nw", font=FT(26, True, naglowek=True), fill=K(C_TEKST),
                          width=tw, tags=(tag,))
        if not wszystkie:
            mot = "Dziś nie ma zaplanowanych zadań."
        elif procent >= 1:
            mot = "Wszystko odhaczone – świetna robota!"
        elif len(oczek) == 1:
            mot = "Zostało już tylko jedno zadanie."
        else:
            n = len(oczek)
            mot = (f"{odmiana(n, 'Zostało', 'Zostały', 'Zostało')} {n} "
                   f"{odmiana(n, 'zadanie', 'zadania', 'zadań')}.")
        m = c.create_text(tx, c.bbox(b)[3] + px(3), text=mot, anchor="nw", font=FT(12),
                          fill=K(C_PRZYGASZONY), width=tw, tags=(tag,))
        H = max(px(124), c.bbox(m)[3] - y + px(24))
        c.create_image(k1 + px(20), y + H / 2, image=obraz, anchor="w", tags=(tag,))
        c.create_text(k1 + px(20) + rozm / 2, y + H / 2, text=f"{round(procent * 100)}%",
                      font=FT(17, True, naglowek=True), fill=K(C_TEKST), tags=(tag,))
        # przesuń tekst w pionie na środek karty
        blok = c.bbox(m)[3] - c.bbox(a)[1]
        c.move(a, 0, (H - blok) / 2 - px(24))
        c.move(b, 0, (H - blok) / 2 - px(24))
        c.move(m, 0, (H - blok) / 2 - px(24))
        self._tlo(k1, y, k2, y + H, px(16), bg, K(C_RAMKA), tag + "a")

        kx = k2 + odstep
        for i, (tytul, wartosc, kol, wyrozniony) in enumerate([
                ("Zaległe", zalegle, OSTRZEZENIE, zalegle > 0),
                ("Na dziś", len(oczek) - zalegle, PRIMARY, False),
                ("Zrobione dziś", zrobione, SUKCES, zrobione > 0)], start=1):
            kx2 = kx + szer[i]
            c.create_image(kx + px(20), y + px(30), image=img_kolo(px(8), kol), anchor="w")
            c.create_text(kx + px(34), y + px(30), text=tytul, anchor="w", font=FT(12, True),
                          fill=K(C_PRZYGASZONY))
            c.create_text(kx + px(19), y + H - px(20), text=str(wartosc), anchor="sw",
                          font=FT(34, True, naglowek=True),
                          fill=K(kol if wyrozniony else C_TEKST))
            self._tlo(kx, y, kx2, y + H, px(16), bg, K(C_RAMKA), f"{tag}s{i}")
            kx = kx2 + odstep
        return y + H + px(6)


# ======================================================================
#  Komponenty
# ======================================================================

def podepnij_hover(widget, na_wejscie, na_wyjscie):
    """Hover na całym widżecie łącznie z dziećmi (bez migania przy przejściach)."""
    stan = {"w_srodku": False}

    def sprawdz(_=None):
        try:
            x, y = widget.winfo_pointerxy()
            wx, wy = widget.winfo_rootx(), widget.winfo_rooty()
            w_srodku = wx <= x < wx + widget.winfo_width() and wy <= y < wy + widget.winfo_height()
        except tk.TclError:
            return
        if w_srodku != stan["w_srodku"]:
            stan["w_srodku"] = w_srodku
            (na_wejscie if w_srodku else na_wyjscie)()

    def podepnij(w):
        try:
            w.bind("<Enter>", sprawdz, add="+")
            w.bind("<Leave>", lambda e: widget.after(15, sprawdz), add="+")
        except (NotImplementedError, ValueError, tk.TclError):
            pass
        for dziecko in w.winfo_children():
            podepnij(dziecko)

    podepnij(widget)


def podepnij_klik(widget, polecenie):
    def podepnij(w):
        try:
            w.bind("<Button-1>", lambda e: polecenie(), add="+")
            w.configure(cursor="hand2")
        except (NotImplementedError, ValueError, tk.TclError):
            pass
        for dziecko in w.winfo_children():
            podepnij(dziecko)

    podepnij(widget)


class ElementMenu(ctk.CTkFrame):
    """Pozycja w panelu bocznym: kropka/ikona, nazwa, licznik."""

    def __init__(self, master, tekst, polecenie, kolor=None, symbol=None):
        super().__init__(master, fg_color="transparent", corner_radius=10, height=38)
        self.aktywny = False
        self.kolor = kolor
        self.grid_columnconfigure(1, weight=1)
        self.grid_propagate(False)
        self.ikona = ctk.CTkLabel(
            self, text=symbol or "●", width=22,
            font=F(15 if symbol else 11), text_color=kolor or C_PRZYGASZONY,
        )
        self.ikona.grid(row=0, column=0, padx=(10, 6), pady=7)
        self.etykieta = ctk.CTkLabel(self, text=tekst, anchor="w", font=F(13), text_color=C_TEKST)
        self.etykieta.grid(row=0, column=1, sticky="w")
        self.licznik = ctk.CTkLabel(
            self, text="", font=F(11, True), text_color=C_PRZYGASZONY,
            fg_color="transparent", corner_radius=8, height=20, padx=6,
        )
        self.licznik.grid(row=0, column=2, padx=(4, 10))
        self.grid_rowconfigure(0, weight=1)
        podepnij_klik(self, polecenie)
        podepnij_hover(self, self._wejscie, self._wyjscie)

    def _wejscie(self):
        if not self.aktywny:
            self.configure(fg_color=C_HOVER)

    def _wyjscie(self):
        if not self.aktywny:
            self.configure(fg_color="transparent")

    def ustaw_aktywny(self, aktywny):
        if aktywny == self.aktywny and getattr(self, "_zainicjowany", False):
            return
        self._zainicjowany = True
        self.aktywny = aktywny
        self.configure(fg_color=C_AKTYWNY if aktywny else "transparent")
        self.etykieta.configure(
            font=F(13, aktywny), text_color=(PRIMARY, "#a5b4fc") if aktywny else C_TEKST
        )
        if not self.kolor:
            self.ikona.configure(text_color=(PRIMARY, "#a5b4fc") if aktywny else C_PRZYGASZONY)

    def ustaw_licznik(self, n, wyroznij=False):
        if getattr(self, "_licznik_stan", None) == (n, wyroznij):
            return
        self._licznik_stan = (n, wyroznij)
        if wyroznij and n:
            self.licznik.configure(text=str(n), fg_color=BLAD, text_color="white")
        else:
            self.licznik.configure(text=str(n) if n else "", fg_color="transparent",
                                   text_color=C_PRZYGASZONY)


class Dialog(ctk.CTkToplevel):
    """Nowoczesne okno komunikatu / potwierdzenia."""

    def __init__(self, master, tytul, tresc, przyciski, ikona="i", kolor=PRIMARY):
        super().__init__(master)
        self.wynik = None
        self.title(tytul)
        self.resizable(False, False)
        self.configure(fg_color=C_PANEL)
        _ikona_okna(self)
        self.transient(master)

        ramka = ctk.CTkFrame(self, fg_color="transparent")
        ramka.pack(fill="both", expand=True, padx=26, pady=(24, 20))
        tlo, tekst = kolory_chipa(kolor)
        ctk.CTkLabel(ramka, text=ikona, width=44, height=44, corner_radius=22,
                     fg_color=tlo, text_color=tekst, font=F(20, True)).grid(
            row=0, column=0, rowspan=2, sticky="n", padx=(0, 16))
        ctk.CTkLabel(ramka, text=tytul, font=F(17, True, naglowek=True),
                     text_color=C_TEKST, anchor="w").grid(row=0, column=1, sticky="w")
        ctk.CTkLabel(ramka, text=tresc, font=F(13), text_color=C_PRZYGASZONY,
                     anchor="w", justify="left", wraplength=360).grid(
            row=1, column=1, sticky="w", pady=(4, 0))

        dol = ctk.CTkFrame(self, fg_color="transparent")
        dol.pack(fill="x", padx=26, pady=(0, 22))
        for tekst_p, wartosc, styl in reversed(przyciski):
            if styl == "glowny":
                kw = dict(fg_color=kolor, hover_color=mieszaj(kolor, "#000000", 0.15),
                          text_color="white")
            else:
                kw = dict(fg_color=C_HOVER, hover_color=C_RAMKA, text_color=C_TEKST)
            ctk.CTkButton(dol, text=tekst_p, height=36, corner_radius=10, font=F(13, True),
                          width=110, command=lambda w=wartosc: self._zamknij(w), **kw).pack(
                side="right", padx=(8, 0))
        self.bind("<Escape>", lambda e: self._zamknij(None))
        self.bind("<Return>", lambda e: self._zamknij(przyciski[-1][1]))
        self.protocol("WM_DELETE_WINDOW", lambda: self._zamknij(None))
        _wysrodkuj(self, master)
        self.after(60, self._modalny)

    def _modalny(self):
        try:
            self.lift()
            self.focus_force()
            self.grab_set()
        except tk.TclError:
            pass

    def _zamknij(self, wartosc):
        self.wynik = wartosc
        self.grab_release()
        self.destroy()

    def pokaz(self):
        self.wait_window()
        return self.wynik


def _ikona_okna(okno):
    if os.path.exists(IKONA_ICO):
        try:
            okno.iconbitmap(IKONA_ICO)
            okno.after(250, lambda: okno.iconbitmap(IKONA_ICO))
        except tk.TclError:
            pass


def _wysrodkuj(okno, rodzic):
    okno.update_idletasks()
    w, h = okno.winfo_reqwidth(), okno.winfo_reqheight()
    try:
        if rodzic.winfo_viewable():
            x = rodzic.winfo_rootx() + (rodzic.winfo_width() - w) // 2
            y = rodzic.winfo_rooty() + (rodzic.winfo_height() - h) // 3
        else:
            raise tk.TclError
    except tk.TclError:
        x = (okno.winfo_screenwidth() - w) // 2
        y = (okno.winfo_screenheight() - h) // 3
    okno.geometry(f"+{max(0, x)}+{max(0, y)}")


class FormularzProcesu(ctk.CTkToplevel):
    """Okno dodawania / edycji procesu."""

    def __init__(self, master, on_save, proces=None):
        super().__init__(master)
        self.on_save = on_save
        self.title("Edytuj proces" if proces else "Nowy proces")
        self.resizable(False, False)
        self.configure(fg_color=C_PANEL)
        _ikona_okna(self)
        self.transient(master)

        ramka = ctk.CTkFrame(self, fg_color="transparent")
        ramka.pack(fill="both", expand=True, padx=28, pady=(24, 8))
        ramka.grid_columnconfigure(0, weight=1)

        ctk.CTkLabel(ramka, text="Edytuj proces" if proces else "Nowy proces",
                     font=F(22, True, naglowek=True), text_color=C_TEKST).grid(
            row=0, column=0, sticky="w")
        ctk.CTkLabel(ramka, text="Zadanie, o którym aplikacja ma Ci przypominać.",
                     font=F(12), text_color=C_PRZYGASZONY).grid(row=1, column=0, sticky="w",
                                                               pady=(0, 14))

        def etykieta(tekst, wiersz):
            ctk.CTkLabel(ramka, text=tekst, font=F(12, True), text_color=C_TEKST).grid(
                row=wiersz, column=0, sticky="w", pady=(10, 4))

        styl_pola = dict(height=38, corner_radius=10, border_width=1, border_color=C_RAMKA,
                         fg_color=C_POLE, text_color=C_TEKST, font=F(13))

        etykieta("Nazwa", 2)
        self.nazwa = ctk.CTkEntry(ramka, width=440, placeholder_text="np. Sprawdzenie faktur",
                                  **styl_pola)
        self.nazwa.grid(row=3, column=0, sticky="ew")
        if proces:
            self.nazwa.insert(0, proces["nazwa"])

        etykieta("Jak często", 4)
        self.opisy = {v[1]: k for k, v in CZESTOTLIWOSCI.items()}
        biezaca = proces["czestotliwosc"] if proces else "codziennie"
        self.czest = ctk.CTkOptionMenu(
            ramka, values=list(self.opisy), height=38, corner_radius=10, font=F(13),
            dropdown_font=F(13), fg_color=C_POLE, button_color=PRIMARY,
            button_hover_color=PRIMARY_HOVER, text_color=C_TEKST,
            dropdown_fg_color=C_PANEL, dropdown_text_color=C_TEKST,
            dropdown_hover_color=C_AKTYWNY, command=lambda _: self._podpowiedz(),
        )
        self.czest.set(CZESTOTLIWOSCI.get(biezaca, CZESTOTLIWOSCI["codziennie"])[1])
        self.czest.grid(row=5, column=0, sticky="ew")
        self.podpowiedz = ctk.CTkLabel(ramka, text="", font=F(11), text_color=C_PRZYGASZONY)
        self.podpowiedz.grid(row=6, column=0, sticky="w", pady=(4, 0))
        self._podpowiedz()

        etykieta("Link (opcjonalnie)", 7)
        self.link = ctk.CTkEntry(ramka, placeholder_text="https://…", **styl_pola)
        self.link.grid(row=8, column=0, sticky="ew")
        if proces and proces.get("link"):
            self.link.insert(0, proces["link"])

        etykieta("Uwagi (opcjonalnie)", 9)
        self.uwagi = ctk.CTkTextbox(ramka, height=110, corner_radius=10, border_width=1,
                                    border_color=C_RAMKA, fg_color=C_POLE, text_color=C_TEKST,
                                    font=F(13), wrap="word")
        self.uwagi.grid(row=10, column=0, sticky="ew")
        if proces and proces.get("uwagi"):
            self.uwagi.insert("1.0", proces["uwagi"])

        self.blad = ctk.CTkLabel(ramka, text="", font=F(12), text_color=BLAD)
        self.blad.grid(row=11, column=0, sticky="w", pady=(6, 0))

        dol = ctk.CTkFrame(self, fg_color="transparent")
        dol.pack(fill="x", padx=28, pady=(4, 24))
        ctk.CTkButton(dol, text="Zapisz", width=120, height=38, corner_radius=10,
                      font=F(13, True), fg_color=PRIMARY, hover_color=PRIMARY_HOVER,
                      command=self._zapisz).pack(side="right")
        ctk.CTkButton(dol, text="Anuluj", width=100, height=38, corner_radius=10,
                      font=F(13, True), fg_color=C_HOVER, hover_color=C_RAMKA,
                      text_color=C_TEKST, command=self.destroy).pack(side="right", padx=8)

        self.bind("<Escape>", lambda e: self.destroy())
        self.nazwa.bind("<Return>", lambda e: self._zapisz())
        self.link.bind("<Return>", lambda e: self._zapisz())
        _wysrodkuj(self, master)
        self.after(60, self._start)

    def _start(self):
        try:
            self.lift()
            self.focus_force()
            self.grab_set()
            self.nazwa.focus_set()
        except tk.TclError:
            pass

    def _podpowiedz(self):
        klucz = self.opisy[self.czest.get()]
        proba = {"czestotliwosc": klucz}
        dzis = date.today()
        termin = dzis if proces_dzisiaj(proba, dzis) else nastepny_termin(proba, dzis)
        if termin:
            self.podpowiedz.configure(text=f"Najbliższy termin: {data_dluga(termin).lower()}")

    def _zapisz(self):
        nazwa = self.nazwa.get().strip()
        if not nazwa:
            self.nazwa.configure(border_color=BLAD)
            self.blad.configure(text="Podaj nazwę procesu.")
            self.nazwa.focus_set()
            return
        link = popraw_link(self.link.get())
        if link is None:
            self.link.configure(border_color=BLAD)
            self.blad.configure(text="Podaj adres strony (http:// lub https://).")
            self.link.focus_set()
            return
        self.on_save({
            "nazwa": nazwa,
            "czestotliwosc": self.opisy[self.czest.get()],
            "link": link,
            "uwagi": self.uwagi.get("1.0", "end").strip(),
        })
        self.destroy()


class OknoUstawien(ctk.CTkToplevel):
    def __init__(self, app):
        super().__init__(app)
        self.app = app
        self.title("Ustawienia")
        self.resizable(False, False)
        self.configure(fg_color=C_PANEL)
        _ikona_okna(self)
        self.transient(app)
        u = app.ustawienia

        r = ctk.CTkFrame(self, fg_color="transparent")
        r.pack(fill="both", expand=True, padx=28, pady=24)
        r.grid_columnconfigure(0, weight=1)
        ctk.CTkLabel(r, text="Ustawienia", font=F(22, True, naglowek=True),
                     text_color=C_TEKST).grid(row=0, column=0, columnspan=2, sticky="w",
                                              pady=(0, 12))

        def wiersz(i, tytul, opis, widget):
            box = ctk.CTkFrame(r, fg_color="transparent")
            box.grid(row=i, column=0, sticky="w", pady=10)
            ctk.CTkLabel(box, text=tytul, font=F(13, True), text_color=C_TEKST).pack(anchor="w")
            ctk.CTkLabel(box, text=opis, font=F(11), text_color=C_PRZYGASZONY,
                         wraplength=290, justify="left").pack(anchor="w")
            widget.grid(row=i, column=1, sticky="e", padx=(20, 0))

        mapa_motywow = {"Jasny": "Light", "Ciemny": "Dark", "Systemowy": "System"}
        odwrotnie = {v: k for k, v in mapa_motywow.items()}
        motyw = ctk.CTkSegmentedButton(
            r, values=list(mapa_motywow), font=F(12, True), height=32, corner_radius=9,
            selected_color=(("#ffffff", "#2f3546")), selected_hover_color=(("#ffffff", "#353c50")),
            fg_color=C_HOVER, unselected_color=C_HOVER, unselected_hover_color=C_RAMKA,
            text_color=C_TEKST,
            command=lambda v: app.zmien_ustawienie("motyw", mapa_motywow[v]),
        )
        motyw.set(odwrotnie.get(u["motyw"], "Systemowy"))
        wiersz(1, "Motyw", "Wygląd aplikacji.", motyw)

        styl_sw = dict(text="", progress_color=PRIMARY, switch_width=44, switch_height=22,
                       fg_color=C_RAMKA, button_color=("#2b2f45", "#f1f2f8"),
                       button_hover_color=("#1e2030", "#ffffff"))

        sw_przyp = ctk.CTkSwitch(r, command=lambda: app.zmien_ustawienie(
            "przypomnienia", bool(sw_przyp.get())), **styl_sw)
        if u["przypomnienia"]:
            sw_przyp.select()
        wiersz(2, "Przypomnienia", "Okienko w rogu ekranu, gdy masz niezrobione zadania.", sw_przyp)

        opcje = {"30 min": 30, "1 godz.": 60, "1,5 godz.": 90, "2 godz.": 120, "3 godz.": 180}
        odw = {v: k for k, v in opcje.items()}
        interwal = ctk.CTkOptionMenu(
            r, values=list(opcje), width=120, height=32, corner_radius=9, font=F(12),
            dropdown_font=F(12), fg_color=C_POLE, button_color=PRIMARY,
            button_hover_color=PRIMARY_HOVER, text_color=C_TEKST,
            dropdown_fg_color=C_PANEL, dropdown_text_color=C_TEKST,
            dropdown_hover_color=C_AKTYWNY,
            command=lambda v: app.zmien_ustawienie("przypomnienia_min", opcje[v]),
        )
        interwal.set(odw.get(u["przypomnienia_min"], "1,5 godz."))
        wiersz(3, "Przypominaj co", "Jak często pokazywać przypomnienie.", interwal)

        sw_auto = ctk.CTkSwitch(r, command=lambda: app.zmien_autostart(bool(sw_auto.get())),
                                **styl_sw)
        if autostart_wlaczony():
            sw_auto.select()
        wiersz(4, "Uruchamiaj z Windows", "Aplikacja startuje po zalogowaniu.", sw_auto)

        sw_tray = ctk.CTkSwitch(r, command=lambda: app.zmien_ustawienie(
            "do_zasobnika", bool(sw_tray.get())), **styl_sw)
        if u["do_zasobnika"]:
            sw_tray.select()
        if pystray is None:
            sw_tray.configure(state="disabled")
        wiersz(5, "Działaj w tle", "Zamknięcie okna chowa aplikację do zasobnika "
               "(obok zegara) – przypomnienia dalej działają.", sw_tray)

        ctk.CTkFrame(r, height=1, fg_color=C_RAMKA).grid(row=6, column=0, columnspan=2,
                                                         sticky="ew", pady=14)
        przyciski = ctk.CTkFrame(r, fg_color="transparent")
        przyciski.grid(row=7, column=0, columnspan=2, sticky="ew")
        styl_b = dict(height=34, corner_radius=9, font=F(12, True), fg_color=C_HOVER,
                      hover_color=C_RAMKA, text_color=C_TEKST)
        ctk.CTkButton(przyciski, text="Folder z danymi", command=app.otworz_folder_danych,
                      **styl_b).pack(side="left")
        ctk.CTkButton(przyciski, text="Eksportuj kopię…", command=app.eksportuj,
                      **styl_b).pack(side="left", padx=8)
        ctk.CTkLabel(r, text=f"{APP_NAZWA} {WERSJA}  ·  dane: {KATALOG_DANYCH}",
                     font=F(10), text_color=C_PRZYGASZONY).grid(
            row=8, column=0, columnspan=2, sticky="w", pady=(14, 0))

        self.bind("<Escape>", lambda e: self.destroy())
        _wysrodkuj(self, app)
        self.after(60, lambda: (self.lift(), self.focus_force(), self.grab_set()))


class Powiadomienie(tk.Toplevel):
    """Powiadomienie w prawym dolnym rogu ekranu (zawsze na wierzchu)."""

    def __init__(self, app, oczekujace, zalegle):
        super().__init__(app)
        self.app = app
        ciemny = ctk.get_appearance_mode() == "Dark"
        tlo = C_PANEL[1] if ciemny else C_PANEL[0]
        self.overrideredirect(True)
        self.attributes("-topmost", True)
        self.attributes("-alpha", 0.0)
        self.configure(bg=tlo)

        ramka = ctk.CTkFrame(self, fg_color=C_PANEL, corner_radius=0, border_width=1,
                             border_color=C_RAMKA, bg_color=tlo)
        ramka.pack(fill="both", expand=True)
        wnetrze = ctk.CTkFrame(ramka, fg_color="transparent")
        wnetrze.pack(fill="both", expand=True, padx=18, pady=16)
        wnetrze.grid_columnconfigure(1, weight=1)

        self._ikona = ctk.CTkImage(wczytaj_ikone_png(64), size=(36, 36))
        ctk.CTkLabel(wnetrze, image=self._ikona, text="").grid(row=0, column=0, rowspan=2,
                                                              padx=(0, 12), sticky="n")
        n = len(oczekujace)
        ctk.CTkLabel(wnetrze, text="Przypomnienie", font=F(15, True, naglowek=True),
                     text_color=C_TEKST, anchor="w").grid(row=0, column=1, sticky="w")
        opis = f"Masz {n} {odmiana(n, 'zadanie', 'zadania', 'zadań')} do zrobienia"
        if zalegle:
            opis += f" ({zalegle} {odmiana(zalegle, 'zaległe', 'zaległe', 'zaległych')})"
        ctk.CTkLabel(wnetrze, text=opis, font=F(12), text_color=C_PRZYGASZONY,
                     anchor="w").grid(row=1, column=1, sticky="w")
        ctk.CTkButton(wnetrze, text="✕", width=28, height=28, corner_radius=8, font=F(12),
                      fg_color="transparent", hover_color=C_HOVER, text_color=C_PRZYGASZONY,
                      command=self.zamknij).grid(row=0, column=2, sticky="ne")

        lista = ctk.CTkFrame(wnetrze, fg_color=C_TLO, corner_radius=10)
        lista.grid(row=2, column=0, columnspan=3, sticky="ew", pady=(12, 12))
        for p in oczekujace[:5]:
            kolor = CZESTOTLIWOSCI.get(p["czestotliwosc"], ("", "", PRIMARY))[2]
            w = ctk.CTkFrame(lista, fg_color="transparent")
            w.pack(fill="x", padx=12, pady=(6, 0))
            ctk.CTkLabel(w, text="●", font=F(10), text_color=kolor, width=14).pack(side="left")
            nazwa = p["nazwa"] if len(p["nazwa"]) <= 46 else p["nazwa"][:44] + "…"
            ctk.CTkLabel(w, text=nazwa, font=F(12), text_color=C_TEKST, anchor="w").pack(
                side="left", padx=(4, 0))
        if n > 5:
            ctk.CTkLabel(lista, text=f"… i {n - 5} więcej", font=F(11),
                         text_color=C_PRZYGASZONY).pack(anchor="w", padx=30)
        ctk.CTkFrame(lista, height=6, fg_color="transparent").pack()

        przyciski = ctk.CTkFrame(wnetrze, fg_color="transparent")
        przyciski.grid(row=3, column=0, columnspan=3, sticky="ew")
        ctk.CTkButton(przyciski, text="Pokaż listę", height=34, corner_radius=9,
                      font=F(12, True), fg_color=PRIMARY, hover_color=PRIMARY_HOVER,
                      command=self._pokaz).pack(side="left", fill="x", expand=True)
        ctk.CTkButton(przyciski, text="Za 15 min", height=34, corner_radius=9,
                      font=F(12, True), fg_color=C_HOVER, hover_color=C_RAMKA,
                      text_color=C_TEKST, command=self._drzemka).pack(
            side="left", fill="x", expand=True, padx=(8, 0))

        self.update_idletasks()
        szer = max(380, self.winfo_reqwidth())
        wys = self.winfo_reqheight()
        obszar = obszar_roboczy() or (
            0, 0, self.winfo_screenwidth(), self.winfo_screenheight() - 48)
        self._x = obszar[2] - szer - 16
        self._y_cel = obszar[3] - wys - 16
        self.geometry(f"{szer}x{wys}+{self._x}+{self._y_cel + 30}")
        zaokraglij_okno(self)
        self._animuj(0)
        self._auto = self.after(3 * 60 * 1000, self.zamknij)

    def _animuj(self, krok):
        if krok > 10:
            return
        t = krok / 10
        e = 1 - (1 - t) ** 3
        try:
            self.attributes("-alpha", e)
            self.geometry(f"+{self._x}+{int(self._y_cel + 30 * (1 - e))}")
        except tk.TclError:
            return
        self.after(16, lambda: self._animuj(krok + 1))

    def _pokaz(self):
        self.zamknij()
        self.app.pokaz_okno("dzis")

    def _drzemka(self):
        self.app.odloz_przypomnienie(15)
        self.zamknij()

    def zamknij(self):
        try:
            self.after_cancel(self._auto)
        except (tk.TclError, ValueError):
            pass
        if self.app.powiadomienie is self:
            self.app.powiadomienie = None
        try:
            self.destroy()
        except tk.TclError:
            pass


# ======================================================================
#  Aplikacja
# ======================================================================

class App(ctk.CTk):
    def __init__(self, gniazdo, kolejka=None):
        self.ustawienia = wczytaj_ustawienia()
        ctk.set_appearance_mode(self.ustawienia["motyw"])
        ctk.set_default_color_theme("blue")
        super().__init__(fg_color=C_TLO)
        ustaw_rodziny_czcionek()
        global _SKALA
        _SKALA = ctk.ScalingTracker.get_window_scaling(self)
        self._tryb = ctk.get_appearance_mode()

        self.gniazdo = gniazdo
        self.kolejka = kolejka or queue.Queue()
        self.ostrzezenia = []
        migruj_stare_dane()
        self.procesy = wczytaj_procesy(self.ostrzezenia)
        self.stan = wczytaj_stan(self.ostrzezenia)
        self._poprzednie = {}          # pid -> poprzednia data (cofnięcie odhaczenia)
        self.dzien = date.today()
        self.widok = None
        self.powiadomienie = None
        self.snackbar = None
        self.ikona_zasobnika = None
        self.nastepne_przypomnienie = datetime.now() + timedelta(seconds=4)

        self.title(APP_NAZWA)
        self.geometry("1120x740")
        self.minsize(980, 620)
        _ikona_okna(self)

        self._buduj_ui()
        self.pokaz_widok("dzis")
        self._uruchom_zasobnik()

        self.protocol("WM_DELETE_WINDOW", self.zamknij_okno)
        self.bind_all("<Control-n>", lambda e: self.dodaj_proces())
        self.bind_all("<Control-f>", lambda e: self.szukaj.focus_set())
        self.bind_all("<MouseWheel>", self._na_kolko, add="+")
        self.after(150, self._petla_kolejki)
        self.after(30_000, self._tik)
        if self.ostrzezenia:
            self.after(400, lambda: Dialog(self, "Uwaga", "\n\n".join(self.ostrzezenia),
                                           [("OK", True, "glowny")], ikona="!",
                                           kolor=OSTRZEZENIE).pokaz())
        self.after(6000, self._sprawdz_przypomnienie)

    # ---------- budowa interfejsu ----------

    def _buduj_ui(self):
        self.grid_columnconfigure(1, weight=1)
        self.grid_rowconfigure(0, weight=1)

        # --- panel boczny ---
        bok = ctk.CTkFrame(self, width=250, corner_radius=0, fg_color=C_PANEL)
        bok.grid(row=0, column=0, sticky="nsw")
        bok.grid_propagate(False)
        bok.grid_columnconfigure(0, weight=1)
        bok.grid_rowconfigure(20, weight=1)
        ctk.CTkFrame(self, width=1, corner_radius=0, fg_color=C_RAMKA).grid(
            row=0, column=0, sticky="nse")

        logo = ctk.CTkFrame(bok, fg_color="transparent")
        logo.grid(row=0, column=0, sticky="ew", padx=18, pady=(22, 18))
        self._logo_img = ctk.CTkImage(wczytaj_ikone_png(96), size=(38, 38))
        ctk.CTkLabel(logo, image=self._logo_img, text="").pack(side="left")
        tekst_logo = ctk.CTkFrame(logo, fg_color="transparent")
        tekst_logo.pack(side="left", padx=10)
        ctk.CTkLabel(tekst_logo, text=APP_NAZWA, font=F(17, True, naglowek=True),
                     text_color=C_TEKST, height=20).pack(anchor="w")
        ctk.CTkLabel(tekst_logo, text="Twoje powtarzalne zadania", font=F(11),
                     text_color=C_PRZYGASZONY, height=16).pack(anchor="w")

        self.menu = {}
        self.menu["dzis"] = ElementMenu(bok, "Dziś", lambda: self.pokaz_widok("dzis"), symbol="◉")
        self.menu["dzis"].grid(row=1, column=0, sticky="ew", padx=12, pady=1)
        self.menu["wszystkie"] = ElementMenu(bok, "Wszystkie procesy",
                                             lambda: self.pokaz_widok("wszystkie"), symbol="☰")
        self.menu["wszystkie"].grid(row=2, column=0, sticky="ew", padx=12, pady=1)

        ctk.CTkLabel(bok, text="CZĘSTOTLIWOŚĆ", font=F(10, True), text_color=C_PRZYGASZONY,
                     anchor="w").grid(row=3, column=0, sticky="w", padx=26, pady=(18, 4))
        for i, (klucz, (krotka, _, kolor)) in enumerate(CZESTOTLIWOSCI.items()):
            e = ElementMenu(bok, krotka, lambda k=klucz: self.pokaz_widok(k), kolor=kolor)
            e.grid(row=4 + i, column=0, sticky="ew", padx=12, pady=1)
            self.menu[klucz] = e

        dol = ctk.CTkFrame(bok, fg_color="transparent")
        dol.grid(row=21, column=0, sticky="ew", padx=12, pady=(8, 16))
        self.przycisk_motywu = ctk.CTkButton(
            dol, text="", width=40, height=36, corner_radius=10, font=F(15),
            fg_color=C_HOVER, hover_color=C_RAMKA, text_color=C_TEKST,
            command=self.przelacz_motyw,
        )
        self.przycisk_motywu.pack(side="left")
        ctk.CTkButton(
            dol, text="⚙  Ustawienia", height=36, corner_radius=10, font=F(12, True),
            fg_color=C_HOVER, hover_color=C_RAMKA, text_color=C_TEKST, anchor="w",
            command=lambda: OknoUstawien(self),
        ).pack(side="left", fill="x", expand=True, padx=(8, 0))
        self._odswiez_przycisk_motywu()

        # --- część główna ---
        glowna = ctk.CTkFrame(self, fg_color="transparent")
        glowna.grid(row=0, column=1, sticky="nsew")
        glowna.grid_columnconfigure(0, weight=1)
        glowna.grid_rowconfigure(1, weight=1)
        self.glowna = glowna
        self.lista = ListaKart(glowna, self)
        self.lista.grid(row=1, column=0, sticky="nsew", padx=(px(20), 0))

        naglowek = ctk.CTkFrame(glowna, fg_color="transparent")
        naglowek.grid(row=0, column=0, sticky="ew", padx=32, pady=(26, 14))
        naglowek.grid_columnconfigure(0, weight=1)
        self.tytul = ctk.CTkLabel(naglowek, text="", font=F(28, True, naglowek=True),
                                  text_color=C_TEKST, anchor="w", height=36)
        self.tytul.grid(row=0, column=0, sticky="w")
        self.podtytul = ctk.CTkLabel(naglowek, text="", font=F(13), text_color=C_PRZYGASZONY,
                                     anchor="w")
        self.podtytul.grid(row=1, column=0, sticky="w")

        self.szukaj = ctk.CTkEntry(
            naglowek, width=240, height=38, corner_radius=10, border_width=1,
            border_color=C_RAMKA, fg_color=C_PANEL, text_color=C_TEKST, font=F(13),
            placeholder_text="⌕  Szukaj…   (Ctrl+F)", placeholder_text_color=C_PRZYGASZONY,
        )
        self.szukaj.grid(row=0, column=1, rowspan=2, padx=(12, 10))
        self._szukaj_po = None
        self._ostatnia_fraza = ""
        self.szukaj.bind("<KeyRelease>", lambda e: self._zaplanuj_szukanie())
        self.szukaj.bind("<Escape>", lambda e: self._wyczysc_szukanie())

        ctk.CTkButton(
            naglowek, text="+  Nowy proces", height=38, corner_radius=10, font=F(13, True),
            fg_color=PRIMARY, hover_color=PRIMARY_HOVER, command=self.dodaj_proces,
        ).grid(row=0, column=2, rowspan=2)

    def _odswiez_przycisk_motywu(self):
        ciemny = ctk.get_appearance_mode() == "Dark"
        self.przycisk_motywu.configure(text="☀" if ciemny else "☾")

    def przelacz_motyw(self):
        nowy = "Light" if ctk.get_appearance_mode() == "Dark" else "Dark"
        self.zmien_ustawienie("motyw", nowy)

    # ---------- widoki ----------

    def _na_kolko(self, e):
        if str(e.widget).startswith(str(self.lista)):
            self.lista.przewin(e.delta)

    def pokaz_widok(self, klucz, na_gore=None):
        if na_gore is None:
            na_gore = klucz != self.widok
        self.widok = klucz
        for k, e in self.menu.items():
            e.ustaw_aktywny(k == klucz)
        self._odswiez_naglowek()
        self.lista.ustaw(self._elementy(klucz), na_gore=na_gore)
        self._odswiez_liczniki()

    def odswiez(self):
        self.pokaz_widok(self.widok, na_gore=False)

    def _odswiez_naglowek(self):
        k = self.widok
        if k == "dzis":
            self.tytul.configure(text="Dziś")
            self.podtytul.configure(text=data_dluga(self.dzien))
        elif k == "wszystkie":
            n = len(self.procesy)
            self.tytul.configure(text="Wszystkie procesy")
            self.podtytul.configure(text=f"{n} {odmiana(n, 'proces', 'procesy', 'procesów')}")
        else:
            krotka, dluga, _ = CZESTOTLIWOSCI[k]
            n = sum(1 for p in self.procesy if p["czestotliwosc"] == k)
            self.tytul.configure(text=krotka)
            self.podtytul.configure(
                text=f"{dluga}  ·  {n} {odmiana(n, 'proces', 'procesy', 'procesów')}")

    def _pasuje(self, p, fraza):
        return not fraza or fraza in p["nazwa"].lower() or fraza in (p.get("uwagi") or "").lower()

    def _elementy(self, klucz):
        """Lista elementów do narysowania dla danego widoku."""
        fraza = self._fraza()
        el = []
        if klucz == "dzis":
            el.append(("statystyki",))
            oczek = [p for p in self.procesy if proces_oczekuje(p, self.stan)]
            zalegle = [p for p in oczek if ostatnia_data_naleznosci(p) < self.dzien]
            na_dzis = [p for p in oczek if p not in zalegle]
            zrobione = [p for p in self.procesy
                        if zrobiony_dzisiaj(p, self.stan) and p not in oczek]
            zalegle.sort(key=lambda p: ostatnia_data_naleznosci(p))
            for nazwa, lista, kolor in [("Zaległe", zalegle, OSTRZEZENIE),
                                        ("Na dziś", na_dzis, PRIMARY),
                                        ("Zrobione dziś", zrobione, SUKCES)]:
                lista = [p for p in lista if self._pasuje(p, fraza)]
                if lista:
                    el.append(("sekcja", nazwa, len(lista), kolor))
                    el += [("karta", p, True) for p in lista]
            if len(el) == 1:
                if fraza:
                    el.append(("pusty", "⌕", "Nic nie znaleziono",
                               f"Brak zadań na dziś pasujących do „{fraza}”."))
                else:
                    el.append(("pusty", "✓", "Wszystko zrobione!",
                               "Na dziś nie ma już nic do odhaczenia. Dobra robota."))
            return el
        if klucz == "wszystkie":
            lista = sorted(self.procesy, key=lambda p: (
                KOLEJNOSC.index(p["czestotliwosc"]) if p["czestotliwosc"] in KOLEJNOSC else 99))
        else:
            lista = [p for p in self.procesy if p["czestotliwosc"] == klucz]
        lista = [p for p in lista if self._pasuje(p, fraza)]
        if not lista:
            if fraza:
                el.append(("pusty", "⌕", "Nic nie znaleziono",
                           f"Brak procesów pasujących do „{fraza}”."))
            else:
                el.append(("pusty", "+", "Brak procesów",
                           "Dodaj pierwszy proces przyciskiem „Nowy proces”."))
        return el + [("karta", p, False) for p in lista]

    def _policz_dzis(self):
        oczek = [p for p in self.procesy if proces_oczekuje(p, self.stan)]
        zalegle = sum(1 for p in oczek if ostatnia_data_naleznosci(p) < self.dzien)
        zrobione = sum(1 for p in self.procesy
                       if zrobiony_dzisiaj(p, self.stan) and not proces_oczekuje(p, self.stan))
        return oczek, zalegle, zrobione

    def _odswiez_liczniki(self):
        oczek, _, _ = self._policz_dzis()
        self.menu["dzis"].ustaw_licznik(len(oczek), wyroznij=True)
        self.menu["wszystkie"].ustaw_licznik(len(self.procesy))
        for k in CZESTOTLIWOSCI:
            self.menu[k].ustaw_licznik(sum(1 for p in self.procesy if p["czestotliwosc"] == k))
        n = len(oczek)
        tytul = f"{APP_NAZWA} – {n} do zrobienia" if n else f"{APP_NAZWA} – wszystko zrobione"
        self.title(tytul)
        if self.ikona_zasobnika:
            try:
                self.ikona_zasobnika.icon = obraz_zasobnika(n)
                self.ikona_zasobnika.title = tytul
            except Exception:
                pass

    def _fraza(self):
        return self.szukaj.get().strip().lower()

    def _wyczysc_szukanie(self):
        self.szukaj.delete(0, "end")
        self.focus_set()
        self._zaplanuj_szukanie()

    def _zaplanuj_szukanie(self):
        if self._fraza() == self._ostatnia_fraza:
            return
        self._ostatnia_fraza = self._fraza()
        if self._szukaj_po:
            self.after_cancel(self._szukaj_po)
        self._szukaj_po = self.after(200, self.odswiez)

    # ---------- akcje na procesach ----------

    def ustaw_zrobione(self, proces, zrobione):
        pid = str(proces["id"])
        zrob = self.stan.setdefault("ostatnio_zrobione", {})
        if zrobione:
            if pid not in self._poprzednie:
                self._poprzednie[pid] = zrob.get(pid)
            zrob[pid] = str(date.today())
        else:
            poprzednia = self._poprzednie.pop(pid, None)
            if poprzednia and poprzednia != str(date.today()):
                zrob[pid] = poprzednia
            else:
                zrob.pop(pid, None)
        self._zapisz_stan()
        self._odswiez_liczniki()

    def dodaj_proces(self):
        def zapisz(dane):
            dane["id"] = nowy_id()
            dane["dodano"] = str(date.today())
            self.procesy.append(dane)
            self._zapisz_procesy()
            self.odswiez()
            self.pokaz_snackbar(f"Dodano „{dane['nazwa']}”")

        FormularzProcesu(self, zapisz)

    def edytuj_proces(self, proces):
        def zapisz(dane):
            proces.update(dane)
            self._zapisz_procesy()
            self.odswiez()
            self.pokaz_snackbar("Zapisano zmiany")

        FormularzProcesu(self, zapisz, proces=proces)

    def usun_proces(self, proces):
        ok = Dialog(self, "Usunąć proces?",
                    f"„{proces['nazwa']}” zostanie usunięty z listy.",
                    [("Anuluj", False, "drugi"), ("Usuń", True, "glowny")],
                    ikona="✕", kolor=BLAD).pokaz()
        if not ok:
            return
        indeks = self.procesy.index(proces)
        data = self.stan.get("ostatnio_zrobione", {}).pop(str(proces["id"]), None)
        self.procesy.remove(proces)
        self._zapisz_procesy()
        self._zapisz_stan()
        self.odswiez()

        def cofnij():
            self.procesy.insert(indeks, proces)
            if data:
                self.stan.setdefault("ostatnio_zrobione", {})[str(proces["id"])] = data
            self._zapisz_procesy()
            self._zapisz_stan()
            self.odswiez()

        self.pokaz_snackbar("Usunięto proces", "Cofnij", cofnij)

    def _zapisz_procesy(self):
        try:
            _zapisz_json(PROCESY_PATH, self.procesy)
        except OSError as e:
            self._blad_zapisu(e)

    def _zapisz_stan(self):
        try:
            _zapisz_json(STAN_PATH, self.stan)
        except OSError as e:
            self._blad_zapisu(e)

    def _blad_zapisu(self, e):
        Dialog(self, "Nie udało się zapisać", f"{e}", [("OK", True, "glowny")],
               ikona="!", kolor=BLAD).pokaz()

    def otworz_link(self, link):
        adres = popraw_link(link)
        if adres:
            webbrowser.open(adres)
        else:
            self.pokaz_snackbar("Nie otwarto: dozwolone są tylko adresy http i https")

    def otworz_folder_danych(self):
        os.makedirs(KATALOG_DANYCH, exist_ok=True)
        # zawsze własny folder danych
        os.startfile(KATALOG_DANYCH)  # nosec B606

    def eksportuj(self):
        sciezka = filedialog.asksaveasfilename(
            parent=self, title="Zapisz kopię procesów", defaultextension=".json",
            initialfile=f"moje-procesy-{date.today()}.json",
            filetypes=[("Plik JSON", "*.json")])
        if sciezka:
            try:
                _zapisz_json(sciezka, self.procesy)
                self.pokaz_snackbar("Zapisano kopię procesów")
            except OSError as e:
                self._blad_zapisu(e)

    # ---------- ustawienia ----------

    def zmien_ustawienie(self, klucz, wartosc):
        self.ustawienia[klucz] = wartosc
        try:
            _zapisz_json(USTAWIENIA_PATH, self.ustawienia)
        except OSError:
            pass
        if klucz == "motyw":
            ctk.set_appearance_mode(wartosc)
            self._sprawdz_motyw()
        if klucz in ("przypomnienia", "przypomnienia_min"):
            self.nastepne_przypomnienie = datetime.now() + timedelta(
                minutes=self.ustawienia["przypomnienia_min"])

    def zmien_autostart(self, wlacz):
        try:
            ustaw_autostart(wlacz)
        except OSError as e:
            self._blad_zapisu(e)

    # ---------- snackbar ----------

    def pokaz_snackbar(self, tekst, akcja=None, polecenie=None):
        if self.snackbar:
            try:
                self.snackbar.destroy()
            except tk.TclError:
                pass
        sb = ctk.CTkFrame(self.glowna, fg_color=("#1e2030", "#2a2f40"), corner_radius=12)
        ctk.CTkLabel(sb, text=tekst, font=F(13), text_color="#f1f2f8").pack(
            side="left", padx=(18, 12), pady=10)
        if akcja:
            def wykonaj():
                sb.destroy()
                polecenie()
            ctk.CTkButton(sb, text=akcja, width=70, height=30, corner_radius=8, font=F(12, True),
                          fg_color="transparent", hover_color="#3a3f55", text_color="#a5b4fc",
                          command=wykonaj).pack(side="left", padx=(0, 8))
        sb.place(relx=0.5, rely=1.0, y=-24, anchor="s")
        self.snackbar = sb
        self.after(6000, lambda: sb.winfo_exists() and sb.destroy())

    # ---------- okno, zasobnik, przypomnienia ----------

    def pokaz_okno(self, widok=None):
        self._sprawdz_dzien()
        self.deiconify()
        if self.state() == "iconic":
            self.state("normal")
        self.lift()
        self.attributes("-topmost", True)
        self.after(200, lambda: self.attributes("-topmost", False))
        self.focus_force()
        if widok:
            self.pokaz_widok(widok)

    def zamknij_okno(self):
        if self.ikona_zasobnika and self.ustawienia["do_zasobnika"]:
            self.withdraw()
            if not self.ustawienia.get("pokazano_info_zasobnik"):
                self.zmien_ustawienie("pokazano_info_zasobnik", True)
                try:
                    self.ikona_zasobnika.notify(
                        "Aplikacja działa dalej w tle i będzie przypominać o zadaniach. "
                        "Kliknij ikonę obok zegara, aby ją otworzyć.", APP_NAZWA)
                except Exception:
                    pass
        else:
            self.zakoncz()

    def zakoncz(self):
        if self.ikona_zasobnika:
            try:
                self.ikona_zasobnika.stop()
            except Exception:
                pass
        if self.gniazdo:
            try:
                self.gniazdo.close()
            except OSError:
                pass
        self.destroy()

    def _uruchom_zasobnik(self):
        if pystray is None:
            return
        try:
            menu = pystray.Menu(
                pystray.MenuItem("Pokaż", lambda: self.kolejka.put("pokaz"), default=True),
                pystray.MenuItem("Dodaj proces", lambda: self.kolejka.put("dodaj")),
                pystray.Menu.SEPARATOR,
                pystray.MenuItem("Zakończ", lambda: self.kolejka.put("zakoncz")),
            )
            oczek, _, _ = self._policz_dzis()
            self.ikona_zasobnika = pystray.Icon(APP_ID, obraz_zasobnika(len(oczek)),
                                                APP_NAZWA, menu)
            self.ikona_zasobnika.run_detached()
        except Exception:
            self.ikona_zasobnika = None

    def _petla_kolejki(self):
        try:
            while True:
                polecenie = self.kolejka.get_nowait()
                if polecenie == "pokaz":
                    self.pokaz_okno()
                elif polecenie == "dodaj":
                    self.pokaz_okno()
                    self.dodaj_proces()
                elif polecenie == "zakoncz":
                    self.zakoncz()
                    return
        except queue.Empty:
            pass
        self.after(150, self._petla_kolejki)

    def _sprawdz_dzien(self):
        if date.today() != self.dzien:
            self.dzien = date.today()
            self._poprzednie.clear()
            self.odswiez()
            self.nastepne_przypomnienie = datetime.now() + timedelta(minutes=1)

    def _sprawdz_motyw(self):
        """Elementy Tk mają kolory "na sztywno" - po zmianie motywu przebuduj widoki."""
        tryb = ctk.get_appearance_mode()
        if tryb != self._tryb:
            self._tryb = tryb
            self._odswiez_przycisk_motywu()
            self.lista.zmien_motyw()

    def _tik(self):
        self._sprawdz_motyw()
        self._sprawdz_dzien()
        self._sprawdz_przypomnienie()
        self.after(30_000, self._tik)

    def odloz_przypomnienie(self, minuty):
        self.nastepne_przypomnienie = datetime.now() + timedelta(minutes=minuty)

    def _sprawdz_przypomnienie(self):
        if datetime.now() < self.nastepne_przypomnienie:
            return
        self.nastepne_przypomnienie = datetime.now() + timedelta(
            minutes=self.ustawienia["przypomnienia_min"])
        if not self.ustawienia["przypomnienia"]:
            return
        # Nie przeszkadzaj, gdy użytkownik właśnie patrzy na aplikację.
        try:
            if self.state() in ("normal", "zoomed") and self.focus_get() is not None:
                return
        except (tk.TclError, KeyError):
            pass
        oczek, zalegle, _ = self._policz_dzis()
        if not oczek:
            return
        oczek.sort(key=lambda p: ostatnia_data_naleznosci(p))
        if self.powiadomienie:
            self.powiadomienie.zamknij()
        if winsound:
            try:
                winsound.MessageBeep(winsound.MB_ICONASTERISK)
            except RuntimeError:
                pass
        self.powiadomienie = Powiadomienie(self, oczek, zalegle)


def main():
    try:
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("MojeProcesy.App")
    except Exception:
        pass
    gniazdo = zajmij_instancje()
    token = token_instancji()
    zakoncz = "--zakoncz" in sys.argv
    if gniazdo is None:
        if wyslij_do_instancji("zakoncz" if zakoncz else "pokaz", token) or zakoncz:
            return
        # Port zajęty przez obcy program lub innego użytkownika komputera:
        # uruchamiamy się bez blokady pojedynczej instancji.
    elif zakoncz:
        gniazdo.close()
        return
    kolejka = queue.Queue()
    if gniazdo:
        uruchom_nasluch(gniazdo, token, kolejka)  # przed budową okna, żeby od razu odpowiadać
    app = App(gniazdo, kolejka)
    app.mainloop()


if __name__ == "__main__":
    main()
