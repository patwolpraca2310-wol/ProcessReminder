"""
Instalator (i deinstalator) aplikacji Moje Procesy.

Instaluje dla bieżącego użytkownika (bez uprawnień administratora) do:
    %LOCALAPPDATA%\\Programs\\MojeProcesy
Dane użytkownika trzyma w %APPDATA%\\MojeProcesy (nie są ruszane przy aktualizacji).

Zbudowany Instalator.exe zawiera spakowaną aplikację (app.zip) - patrz zbuduj_instalator.py.
Uruchomiony z parametrem --odinstaluj (lub jako Odinstaluj.exe) działa jako deinstalator.
"""
import base64
import ctypes
import json
import os
import queue
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import tkinter as tk
import zipfile
from tkinter import filedialog

import customtkinter as ctk
from PIL import Image, ImageDraw, ImageFont

from domyslne_procesy import przykladowe_procesy

try:
    import winreg
except ImportError:  # pragma: no cover - tylko Windows
    winreg = None

APP_NAZWA = "Moje Procesy"
WERSJA = "2.0.0"
APP_ID = "MojeProcesy"
EXE = "MojeProcesy.exe"
PORT_INSTANCJI = 47615
NO_WINDOW = 0x08000000

ZAMROZONY = getattr(sys, "frozen", False)
ZASOBY = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
KAT_INSTALATORA = os.path.dirname(sys.executable if ZAMROZONY else os.path.abspath(__file__))
LOCALAPPDATA = os.environ.get("LOCALAPPDATA", os.path.expanduser(r"~\AppData\Local"))
APPDATA = os.environ.get("APPDATA", os.path.expanduser(r"~\AppData\Roaming"))
DOMYSLNY_FOLDER = os.path.join(LOCALAPPDATA, "Programs", APP_ID)
KAT_DANYCH = os.path.join(APPDATA, APP_ID)
UNINSTALL_KEY = r"Software\Microsoft\Windows\CurrentVersion\Uninstall\MojeProcesy"
RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
STARY_SKROT_AUTOSTARTU = os.path.join(
    APPDATA, r"Microsoft\Windows\Start Menu\Programs\Startup\Moje Procesy.lnk")
# Plik-znacznik: "ten folder należy do naszej instalacji".
ZNACZNIK = "zainstalowane.txt"
# Pełne ścieżki: inaczej Windows szukałby np. powershell.exe najpierw obok instalatora
# (folder Pobrane), gdzie ktoś mógłby podłożyć własny plik.
SYSTEM32 = os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "System32")
POWERSHELL = os.path.join(SYSTEM32, "WindowsPowerShell", "v1.0", "powershell.exe")
TASKKILL = os.path.join(SYSTEM32, "taskkill.exe")
CMD = os.path.join(SYSTEM32, "cmd.exe")

PRIMARY = "#6366f1"
PRIMARY_HOVER = "#4f46e5"
BLAD = "#ef4444"
SUKCES = "#22c55e"
C_TLO = ("#ffffff", "#151821")
C_TEKST = ("#161827", "#e9ebf3")
C_PRZYGASZONY = ("#6b7088", "#8a90a6")
C_RAMKA = ("#e5e7f0", "#262b39")
C_POLE = ("#f6f7fb", "#11141b")
C_HOVER = ("#f0f1f8", "#1f2430")


# ======================================================================
#  Operacje systemowe
# ======================================================================

def _uruchom(polecenie, **kw):
    # polecenie to lista (bez powłoki), program wskazany pełną ścieżką systemową
    return subprocess.run(polecenie, creationflags=NO_WINDOW, capture_output=True,  # nosec B603
                          timeout=90, **kw)


def powershell(skrypt):
    zakodowany = base64.b64encode(skrypt.encode("utf-16-le")).decode("ascii")
    return _uruchom([POWERSHELL, "-NoProfile", "-NonInteractive", "-ExecutionPolicy",
                     "Bypass", "-EncodedCommand", zakodowany])


def ps(tekst):
    """Literał tekstowy PowerShella (także apostrofy typograficzne kończą taki napis)."""
    tekst = str(tekst)
    for znak in "'\u2018\u2019\u201a\u201b":
        tekst = tekst.replace(znak, znak * 2)
    return "'" + tekst + "'"


def czysta_srodowisko():
    """Środowisko bez zmiennych PyInstallera instalatora (żeby aplikacja wystartowała czysto)."""
    env = {k: v for k, v in os.environ.items()
           if not k.startswith("_PYI") and not k.startswith("_MEI")
           and k not in ("TCL_LIBRARY", "TK_LIBRARY")}
    env["PYINSTALLER_RESET_ENVIRONMENT"] = "1"
    return env


def istniejaca_instalacja():
    if winreg is None:
        return None, None
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, UNINSTALL_KEY) as k:
            folder = winreg.QueryValueEx(k, "InstallLocation")[0]
            try:
                wersja = winreg.QueryValueEx(k, "DisplayVersion")[0]
            except OSError:
                wersja = None
            return folder, wersja
    except OSError:
        return None, None


def liczba_procesow(sciezka):
    try:
        with open(sciezka, encoding="utf-8") as f:
            dane = json.load(f)
        return len(dane) if isinstance(dane, list) else 0
    except Exception:
        return 0


def opis_danych():
    """(tekst, kolor) - co stanie się z danymi użytkownika."""
    istniejace = os.path.join(KAT_DANYCH, "procesy.json")
    if os.path.exists(istniejace):
        n = liczba_procesow(istniejace)
        return f"Twoje dane zostaną zachowane ({n} {odmiana(n)}).", SUKCES
    stare = os.path.join(KAT_INSTALATORA, "procesy.json")
    if os.path.exists(stare):
        n = liczba_procesow(stare)
        return (f"Znaleziono {n} {odmiana(n)} z poprzedniej wersji – zostaną przeniesione "
                "razem z postępem."), SUKCES
    n = len(przykladowe_procesy())
    return f"Aplikacja startuje z listą przykładową ({n} {odmiana(n)}).", PRIMARY


def odmiana(n):
    if n == 1:
        return "proces"
    if 2 <= n % 10 <= 4 and not 12 <= n % 100 <= 14:
        return "procesy"
    return "procesów"


def port_zajety():
    try:
        with socket.create_connection(("127.0.0.1", PORT_INSTANCJI), timeout=0.5):
            return True
    except OSError:
        return False


def wiadomosc_zamkniecia():
    """Polecenie dla działającej aplikacji, z jej tokenem (starsze wersje go nie mają)."""
    try:
        with open(os.path.join(KAT_DANYCH, "instancja.token"), "rb") as f:
            token = f.read().strip()
    except OSError:
        token = b""
    return token + b" zakoncz" if token else b"zakoncz"


def zamknij_aplikacje():
    # 1) poproś działającą aplikację o zamknięcie
    try:
        with socket.create_connection(("127.0.0.1", PORT_INSTANCJI), timeout=2) as c:
            c.sendall(wiadomosc_zamkniecia())
    except OSError:
        pass
    koniec = time.time() + 6
    while time.time() < koniec and port_zajety():
        time.sleep(0.3)
    # 2) na wszelki wypadek wymuś zamknięcie zainstalowanej wersji
    _uruchom([TASKKILL, "/F", "/IM", EXE])
    time.sleep(0.8)


def usun_folder(sciezka, proby=8):
    for i in range(proby):
        try:
            if os.path.exists(sciezka):
                shutil.rmtree(sciezka)
            return True
        except OSError:
            time.sleep(0.5 + i * 0.3)
    shutil.rmtree(sciezka, ignore_errors=True)
    return not os.path.exists(sciezka)


def _porownawcza(sciezka):
    return os.path.normcase(os.path.realpath(sciezka))


def _wewnatrz(sciezka, katalog):
    """Czy `sciezka` to `katalog` albo coś w jego środku."""
    try:
        return os.path.commonpath([sciezka, katalog]) == katalog
    except ValueError:  # np. różne dyski
        return False


def czy_nasza_instalacja(folder):
    if not folder or not os.path.isabs(folder):
        return False
    if os.path.isfile(os.path.join(folder, ZNACZNIK)):
        return True
    # wersja 2.0.0 sprzed wprowadzenia znacznika
    return (os.path.isfile(os.path.join(folder, EXE))
            and os.path.isdir(os.path.join(folder, "_internal")))


def sprawdz_folder_instalacji(folder):
    """ValueError, gdy instalacja w tym miejscu mogłaby zniszczyć cudze pliki."""
    if not os.path.isabs(folder):
        raise ValueError("Podaj pełną ścieżkę folderu instalacji.")
    cel, dane = _porownawcza(folder), _porownawcza(KAT_DANYCH)
    if os.path.dirname(cel) == cel:
        raise ValueError("Nie można instalować bezpośrednio w katalogu głównym dysku.")
    if _wewnatrz(cel, dane) or _wewnatrz(dane, cel):
        raise ValueError("Folder instalacji nie może obejmować folderu z Twoimi danymi.")
    if os.path.isfile(folder):
        raise ValueError("Wskazana ścieżka to plik, a nie folder.")
    if os.path.isdir(folder) and os.listdir(folder) and not czy_nasza_instalacja(folder):
        raise ValueError("Wybrany folder zawiera inne pliki. Wybierz pusty lub nowy folder.")


def usun_pliki_programu(folder):
    """Usuwa wyłącznie to, co wgrał instalator. Pozostałe pliki zostają."""
    if not czy_nasza_instalacja(folder):
        return False
    usuniete = usun_folder(os.path.join(folder, "_internal"))
    # znacznik zostaje, jeśli coś zostało: ponowna instalacja nadal rozpozna folder
    for nazwa in (EXE, "Odinstaluj.exe", *((ZNACZNIK,) if usuniete else ())):
        try:
            os.remove(os.path.join(folder, nazwa))
        except OSError:
            pass
    try:
        os.rmdir(folder)  # tylko gdy pusty
    except OSError:
        pass
    return True


def usun_dane_uzytkownika():
    if os.path.isabs(KAT_DANYCH) and os.path.basename(KAT_DANYCH) == APP_ID:
        usun_folder(KAT_DANYCH)


def skrypt_sciezek():
    return ("$pulpit = [Environment]::GetFolderPath('Desktop')\n"
            "$menu = [Environment]::GetFolderPath('Programs')\n")


def utworz_skroty(folder, pulpit, menu_start):
    exe = os.path.join(folder, EXE)
    ikona = os.path.join(folder, "_internal", "ikona.ico")
    if not os.path.exists(ikona):
        ikona = exe
    s = skrypt_sciezek() + f"""
$ws = New-Object -ComObject WScript.Shell
function Skrot($sciezka) {{
    $s = $ws.CreateShortcut($sciezka)
    $s.TargetPath = {ps(exe)}
    $s.WorkingDirectory = {ps(folder)}
    $s.IconLocation = {ps(ikona + ",0")}
    $s.Description = 'Przypominacz powtarzalnych procesów pracy'
    $s.Save()
}}
$p = Join-Path $pulpit 'Moje Procesy.lnk'
$m = Join-Path $menu 'Moje Procesy.lnk'
"""
    usun = "Remove-Item -LiteralPath {} -Force -ErrorAction SilentlyContinue\n"
    s += "Skrot $p\n" if pulpit else usun.format("$p")
    s += "Skrot $m\n" if menu_start else usun.format("$m")
    wynik = powershell(s)
    if wynik.returncode != 0:
        raise RuntimeError("Nie udało się utworzyć skrótów:\n"
                           + wynik.stderr.decode("utf-8", "ignore")[:400])


def usun_skroty():
    powershell(skrypt_sciezek() + """
Remove-Item -LiteralPath (Join-Path $pulpit 'Moje Procesy.lnk') -Force -ErrorAction SilentlyContinue
Remove-Item -LiteralPath (Join-Path $menu 'Moje Procesy.lnk') -Force -ErrorAction SilentlyContinue
""")


def ustaw_autostart(folder, wlacz):
    if os.path.exists(STARY_SKROT_AUTOSTARTU):
        try:
            os.remove(STARY_SKROT_AUTOSTARTU)
        except OSError:
            pass
    if winreg is None:
        return
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as k:
        if wlacz and folder:
            winreg.SetValueEx(k, APP_ID, 0, winreg.REG_SZ, f'"{os.path.join(folder, EXE)}"')
        else:
            try:
                winreg.DeleteValue(k, APP_ID)
            except OSError:
                pass


def rozmiar_kb(folder):
    suma = 0
    for korzen, _, pliki in os.walk(folder):
        for p in pliki:
            try:
                suma += os.path.getsize(os.path.join(korzen, p))
            except OSError:
                pass
    return suma // 1024


def zarejestruj(folder):
    deinstalator = os.path.join(folder, "Odinstaluj.exe")
    if ZAMROZONY:
        shutil.copy2(sys.executable, deinstalator)
    if winreg is None:
        return
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, UNINSTALL_KEY) as k:
        wartosci = {
            "DisplayName": APP_NAZWA,
            "DisplayVersion": WERSJA,
            "Publisher": APP_NAZWA,
            "InstallLocation": folder,
            "DisplayIcon": os.path.join(folder, EXE),
            "UninstallString": f'"{deinstalator}" --odinstaluj',
        }
        for nazwa, wartosc in wartosci.items():
            winreg.SetValueEx(k, nazwa, 0, winreg.REG_SZ, wartosc)
        for nazwa in ("NoModify", "NoRepair"):
            winreg.SetValueEx(k, nazwa, 0, winreg.REG_DWORD, 1)
        winreg.SetValueEx(k, "EstimatedSize", 0, winreg.REG_DWORD, rozmiar_kb(folder))


def migruj_dane():
    os.makedirs(KAT_DANYCH, exist_ok=True)
    cel = os.path.join(KAT_DANYCH, "procesy.json")
    if os.path.exists(cel):
        return
    stare = os.path.join(KAT_INSTALATORA, "procesy.json")
    if os.path.exists(stare):
        for nazwa in ("procesy.json", "stan.json"):
            zrodlo = os.path.join(KAT_INSTALATORA, nazwa)
            if os.path.exists(zrodlo):
                shutil.copy2(zrodlo, os.path.join(KAT_DANYCH, nazwa))
    # Nowy użytkownik: listę przykładową utworzy aplikacja przy pierwszym starcie.


def uruchom_aplikacje(folder):
    exe = os.path.join(folder, EXE)
    if os.path.exists(exe):
        subprocess.Popen([exe], cwd=folder, env=czysta_srodowisko(),  # nosec B603
                         close_fds=True,
                         creationflags=0x00000008 | 0x00000200)  # DETACHED | NEW_GROUP


def instaluj(opcje, raport):
    folder = opcje["folder"]
    sprawdz_folder_instalacji(folder)
    raport(0.04, "Zamykanie uruchomionej aplikacji…")
    zamknij_aplikacje()

    raport(0.12, "Kopiowanie plików…")
    os.makedirs(folder, exist_ok=True)
    with open(os.path.join(folder, ZNACZNIK), "w", encoding="utf-8") as f:
        f.write(f"{APP_NAZWA} {WERSJA}\n")
    if not usun_folder(os.path.join(folder, "_internal")):
        raise RuntimeError("Nie można zastąpić starych plików – czy aplikacja jest nadal "
                           "uruchomiona? Zamknij ją i spróbuj ponownie.")
    with zipfile.ZipFile(os.path.join(ZASOBY, "app.zip")) as z:
        pliki = z.infolist()
        for i, info in enumerate(pliki):
            z.extract(info, folder)
            if i % 25 == 0:
                raport(0.12 + 0.58 * i / len(pliki), "Kopiowanie plików…")

    raport(0.74, "Przenoszenie Twoich danych…")
    migruj_dane()
    raport(0.82, "Tworzenie skrótów…")
    utworz_skroty(folder, opcje["pulpit"], opcje["menu"])
    raport(0.90, "Ustawianie autostartu…")
    ustaw_autostart(folder, opcje["autostart"])
    raport(0.95, "Rejestrowanie w systemie…")
    zarejestruj(folder)
    raport(1.0, "Gotowe")


def odinstaluj(folder, usun_dane, raport):
    raport(0.1, "Zamykanie aplikacji…")
    zamknij_aplikacje()
    raport(0.35, "Usuwanie skrótów…")
    usun_skroty()
    ustaw_autostart(None, False)
    raport(0.55, "Usuwanie plików programu…")
    usun_pliki_programu(folder)
    if usun_dane:
        raport(0.8, "Usuwanie danych…")
        usun_dane_uzytkownika()
    if winreg is not None:
        try:
            winreg.DeleteKey(winreg.HKEY_CURRENT_USER, UNINSTALL_KEY)
        except OSError:
            pass
    raport(1.0, "Gotowe")


# ======================================================================
#  Interfejs
# ======================================================================

def F(rozmiar, gruba=False):
    return ctk.CTkFont(family="Segoe UI", size=rozmiar, weight="bold" if gruba else "normal")


def obraz_naglowka(szer, wys, tytul, podtytul, skala=2):
    W, H = szer * skala, wys * skala
    tlo = Image.new("RGB", (2, 2))
    tlo.putdata([(99, 102, 241), (139, 92, 246), (124, 96, 243), (168, 85, 247)])
    im = tlo.resize((W, H), Image.BICUBIC).convert("RGBA")
    warstwa = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(warstwa)
    for cx, cy, r, a in ((W - 70 * skala, -20 * skala, 120 * skala, 28),
                         (W - 10 * skala, H + 10 * skala, 90 * skala, 22),
                         (W - 190 * skala, H - 10 * skala, 40 * skala, 18)):
        d.ellipse((cx - r, cy - r, cx + r, cy + r), fill=(255, 255, 255, a))
    im = Image.alpha_composite(im, warstwa)
    try:
        ikona = Image.open(os.path.join(ZASOBY, "ikona.png")).convert("RGBA")
        rozm = 64 * skala
        ikona = ikona.resize((rozm, rozm), Image.LANCZOS)
        im.alpha_composite(ikona, (32 * skala, (H - rozm) // 2))
    except Exception:
        pass
    d = ImageDraw.Draw(im)
    try:
        f1 = ImageFont.truetype("segoeuib.ttf", 26 * skala)
        f2 = ImageFont.truetype("segoeui.ttf", 13 * skala)
    except OSError:
        f1 = f2 = ImageFont.load_default()
    d.text((114 * skala, H // 2 - 4 * skala), tytul, font=f1, fill="white", anchor="ls")
    d.text((115 * skala, H // 2 + 8 * skala), podtytul, font=f2, fill=(237, 233, 254),
           anchor="lt")
    return ctk.CTkImage(im, size=(szer, wys))


class Okno(ctk.CTk):
    SZER = 620

    def __init__(self, tryb_odinstaluj=False, folder_odinst=None):
        ctk.set_appearance_mode("System")
        super().__init__(fg_color=C_TLO)
        self.title(f"{APP_NAZWA} – {'deinstalacja' if tryb_odinstaluj else 'instalator'}")
        self.resizable(False, False)
        ico = os.path.join(ZASOBY, "ikona.ico")
        if os.path.exists(ico):
            try:
                self.iconbitmap(ico)
            except tk.TclError:
                pass
        self.kolejka = queue.Queue()
        self.pracuje = False
        self.protocol("WM_DELETE_WINDOW", self._zamknij)

        podtytul = "Deinstalacja" if tryb_odinstaluj else f"Instalator  ·  wersja {WERSJA}"
        self._naglowek = obraz_naglowka(self.SZER, 132, APP_NAZWA, podtytul)
        ctk.CTkLabel(self, image=self._naglowek, text="").pack(fill="x")

        self.tresc = ctk.CTkFrame(self, fg_color="transparent")
        self.tresc.pack(fill="both", expand=True, padx=34, pady=(24, 0))
        self.dol = ctk.CTkFrame(self, fg_color="transparent")
        self.dol.pack(fill="x", padx=34, pady=(10, 26))

        self.folder_odinst = folder_odinst
        if tryb_odinstaluj:
            self._strona_odinstaluj()
        else:
            self._strona_start()
        self._wysrodkuj()
        self.after(100, self._petla)

    # ---------- pomocnicze ----------

    def _wyczysc(self):
        for r in (self.tresc, self.dol):
            for w in r.winfo_children():
                w.destroy()

    def _wysrodkuj(self):
        self.update_idletasks()
        w, h = self.winfo_width(), self.winfo_height()
        x = (self.winfo_screenwidth() - w) // 2
        y = (self.winfo_screenheight() - h) // 3
        self.geometry(f"+{x}+{y}")

    def _przycisk(self, tekst, polecenie, glowny=True, kolor=PRIMARY, szer=150):
        if glowny:
            kw = dict(fg_color=kolor, hover_color=PRIMARY_HOVER if kolor == PRIMARY else "#dc2626",
                      text_color="white")
        else:
            kw = dict(fg_color=C_HOVER, hover_color=C_RAMKA, text_color=C_TEKST)
        b = ctk.CTkButton(self.dol, text=tekst, command=polecenie, height=42, width=szer,
                          corner_radius=11, font=F(14, True), **kw)
        b.pack(side="right", padx=(10, 0))
        return b

    def _zamknij(self):
        if not self.pracuje:
            self.destroy()

    def _petla(self):
        try:
            while True:
                typ, *dane = self.kolejka.get_nowait()
                if typ == "postep":
                    self.pasek.set(dane[0])
                    self.status.configure(text=dane[1])
                elif typ == "koniec":
                    self.pracuje = False
                    dane[0]()
        except queue.Empty:
            pass
        self.after(60, self._petla)

    def _w_tle(self, praca, po_sukcesie):
        self.pracuje = True

        def raport(ulamek, tekst):
            self.kolejka.put(("postep", ulamek, tekst))

        def watek():
            try:
                praca(raport)
                self.kolejka.put(("koniec", po_sukcesie))
            except Exception as e:  # noqa: BLE001 - pokazujemy użytkownikowi
                komunikat = str(e) or e.__class__.__name__
                self.kolejka.put(("koniec", lambda: self._strona_blad(komunikat)))

        threading.Thread(target=watek, daemon=True).start()

    # ---------- strony: instalacja ----------

    def _strona_start(self):
        self._wyczysc()
        folder, wersja = istniejaca_instalacja()
        self.aktualizacja = bool(folder)
        t = self.tresc
        tytul = "Aktualizacja aplikacji" if self.aktualizacja else "Witaj!"
        opis = (f"Wykryto zainstalowaną wersję {wersja or ''}. Zostanie zaktualizowana do {WERSJA}."
                if self.aktualizacja else
                "Instalator skonfiguruje aplikację Moje Procesy na tym komputerze. "
                "Nie są potrzebne uprawnienia administratora.")
        ctk.CTkLabel(t, text=tytul, font=F(22, True), text_color=C_TEKST).pack(anchor="w")
        ctk.CTkLabel(t, text=opis, font=F(13), text_color=C_PRZYGASZONY, wraplength=540,
                     justify="left").pack(anchor="w", pady=(4, 18))

        ctk.CTkLabel(t, text="Folder instalacji", font=F(12, True),
                     text_color=C_TEKST).pack(anchor="w", pady=(0, 6))
        wiersz = ctk.CTkFrame(t, fg_color="transparent")
        wiersz.pack(fill="x")
        self.var_folder = tk.StringVar(value=folder or DOMYSLNY_FOLDER)
        ctk.CTkEntry(wiersz, textvariable=self.var_folder, height=38, corner_radius=10,
                     border_width=1, border_color=C_RAMKA, fg_color=C_POLE,
                     text_color=C_TEKST, font=F(12)).pack(side="left", fill="x", expand=True)
        ctk.CTkButton(wiersz, text="Zmień…", width=90, height=38, corner_radius=10,
                      font=F(12, True), fg_color=C_HOVER, hover_color=C_RAMKA,
                      text_color=C_TEKST, command=self._wybierz_folder).pack(
            side="left", padx=(8, 0))

        opcje = ctk.CTkFrame(t, fg_color="transparent")
        opcje.pack(fill="x", pady=(18, 0))
        self.opcje = {}
        for i, (klucz, tekst) in enumerate([
                ("pulpit", "Skrót na pulpicie"),
                ("menu", "Skrót w menu Start"),
                ("autostart", "Uruchamiaj razem z Windows"),
                ("uruchom", "Uruchom aplikację po instalacji")]):
            var = tk.BooleanVar(value=True)
            self.opcje[klucz] = var
            ctk.CTkCheckBox(opcje, text=tekst, variable=var, font=F(13), text_color=C_TEKST,
                            checkbox_width=22, checkbox_height=22, corner_radius=7,
                            border_width=2, fg_color=PRIMARY, hover_color=PRIMARY_HOVER,
                            border_color=C_PRZYGASZONY).grid(
                row=i // 2, column=i % 2, sticky="w", pady=6, padx=(0, 30))

        tekst, kolor = opis_danych()
        info = ctk.CTkFrame(t, fg_color=(("#eefbf3" if kolor == SUKCES else "#eef0ff"),
                                         ("#14261c" if kolor == SUKCES else "#1e2140")),
                            corner_radius=12)
        info.pack(fill="x", pady=(18, 0))
        ctk.CTkLabel(info, text="✓" if kolor == SUKCES else "i", font=F(14, True), width=26,
                     height=26, corner_radius=13, fg_color=kolor, text_color="white").pack(
            side="left", padx=(14, 10), pady=12)
        ctk.CTkLabel(info, text=tekst, font=F(12), text_color=C_TEKST, wraplength=470,
                     justify="left").pack(side="left", pady=12)

        self._przycisk("Zaktualizuj" if self.aktualizacja else "Zainstaluj", self._instaluj)
        self._przycisk("Anuluj", self.destroy, glowny=False, szer=110)

    def _wybierz_folder(self):
        wybrany = filedialog.askdirectory(parent=self, title="Wybierz folder instalacji",
                                          initialdir=os.path.dirname(self.var_folder.get()))
        if wybrany:
            wybrany = os.path.normpath(wybrany)
            if os.path.basename(wybrany).lower() != APP_ID.lower():
                wybrany = os.path.join(wybrany, APP_ID)
            self.var_folder.set(wybrany)

    def _strona_postepu(self, tytul):
        self._wyczysc()
        t = self.tresc
        ctk.CTkLabel(t, text=tytul, font=F(22, True), text_color=C_TEKST).pack(
            anchor="w", pady=(40, 6))
        self.status = ctk.CTkLabel(t, text="Przygotowanie…", font=F(13),
                                   text_color=C_PRZYGASZONY)
        self.status.pack(anchor="w")
        self.pasek = ctk.CTkProgressBar(t, height=10, corner_radius=5, progress_color=PRIMARY,
                                        fg_color=C_RAMKA)
        self.pasek.set(0)
        self.pasek.pack(fill="x", pady=(18, 0))

    def _instaluj(self):
        opcje = {k: v.get() for k, v in self.opcje.items()}
        opcje["folder"] = os.path.normpath(self.var_folder.get().strip() or DOMYSLNY_FOLDER)
        self.wybrane = opcje
        self._strona_postepu("Aktualizowanie…" if self.aktualizacja else "Instalowanie…")
        self._w_tle(lambda r: instaluj(opcje, r), self._strona_gotowe)

    def _strona_gotowe(self):
        self._wyczysc()
        t = self.tresc
        ctk.CTkLabel(t, text="✓", font=F(32, True), width=72, height=72, corner_radius=36,
                     fg_color=("#dcfce7", "#14321f"), text_color=SUKCES).pack(pady=(16, 14))
        ctk.CTkLabel(t, text="Gotowe!", font=F(24, True), text_color=C_TEKST).pack()
        opis = ("Moje Procesy zostały zaktualizowane." if self.aktualizacja
                else "Moje Procesy są zainstalowane.")
        if self.wybrane.get("pulpit"):
            opis += " Skrót znajdziesz na pulpicie."
        ctk.CTkLabel(t, text=opis, font=F(13), text_color=C_PRZYGASZONY, wraplength=520).pack(
            pady=(6, 0))
        self._przycisk("Zakończ", self._zakoncz)

    def _zakoncz(self):
        if self.wybrane.get("uruchom"):
            try:
                uruchom_aplikacje(self.wybrane["folder"])
            except OSError:
                pass
        self.destroy()

    def _strona_blad(self, komunikat):
        self._wyczysc()
        t = self.tresc
        ctk.CTkLabel(t, text="!", font=F(30, True), width=72, height=72, corner_radius=36,
                     fg_color=("#fee2e2", "#3a1d24"), text_color=BLAD).pack(pady=(16, 14))
        ctk.CTkLabel(t, text="Coś poszło nie tak", font=F(22, True), text_color=C_TEKST).pack()
        ctk.CTkLabel(t, text=komunikat, font=F(12), text_color=C_PRZYGASZONY, wraplength=520,
                     justify="center").pack(pady=(6, 0))
        self._przycisk("Zamknij", self.destroy)

    # ---------- strony: deinstalacja ----------

    def _strona_odinstaluj(self):
        self._wyczysc()
        t = self.tresc
        ctk.CTkLabel(t, text="Odinstalować Moje Procesy?", font=F(22, True),
                     text_color=C_TEKST).pack(anchor="w")
        ctk.CTkLabel(t, text="Program, skróty i autostart zostaną usunięte z tego komputera.",
                     font=F(13), text_color=C_PRZYGASZONY, wraplength=540,
                     justify="left").pack(anchor="w", pady=(4, 20))
        self.var_dane = tk.BooleanVar(value=False)
        ctk.CTkCheckBox(t, text="Usuń również moje dane (listę procesów i postęp)",
                        variable=self.var_dane, font=F(13), text_color=C_TEKST,
                        checkbox_width=22, checkbox_height=22, corner_radius=7, border_width=2,
                        fg_color=BLAD, hover_color="#dc2626",
                        border_color=C_PRZYGASZONY).pack(anchor="w")
        ctk.CTkLabel(t, text=f"Dane: {KAT_DANYCH}", font=F(11), text_color=C_PRZYGASZONY).pack(
            anchor="w", padx=(32, 0), pady=(2, 0))
        self._przycisk("Odinstaluj", self._odinstaluj, kolor=BLAD)
        self._przycisk("Anuluj", self.destroy, glowny=False, szer=110)

    def _odinstaluj(self):
        usun = self.var_dane.get()
        folder = self.folder_odinst
        self._strona_postepu("Odinstalowywanie…")
        self._w_tle(lambda r: odinstaluj(folder, usun, r), self._strona_odinstalowano)

    def _strona_odinstalowano(self):
        self._wyczysc()
        t = self.tresc
        ctk.CTkLabel(t, text="✓", font=F(32, True), width=72, height=72, corner_radius=36,
                     fg_color=("#dcfce7", "#14321f"), text_color=SUKCES).pack(pady=(16, 14))
        ctk.CTkLabel(t, text="Odinstalowano", font=F(24, True), text_color=C_TEKST).pack()
        ctk.CTkLabel(t, text="Moje Procesy zostały usunięte z komputera.", font=F(13),
                     text_color=C_PRZYGASZONY).pack(pady=(6, 0))
        self._przycisk("Zamknij", self.destroy)


def main():
    try:
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("MojeProcesy.Instalator")
    except Exception:
        pass
    args = sys.argv[1:]
    nazwa = os.path.basename(sys.executable if ZAMROZONY else __file__).lower()
    odinst = "--odinstaluj" in args or nazwa.startswith("odinstaluj")

    if odinst:
        folder = None
        if "--folder" in args[:-1]:
            folder = args[args.index("--folder") + 1]
        else:
            folder = istniejaca_instalacja()[0] or (KAT_INSTALATORA if ZAMROZONY else None)
        # Deinstalator nie może skasować sam siebie - uruchamia swoją kopię z TEMP.
        if ZAMROZONY and "--z-temp" not in args:
            kopia = os.path.join(tempfile.gettempdir(), "MojeProcesy_odinstaluj.exe")
            try:
                shutil.copy2(sys.executable, kopia)
                polecenie = [kopia, "--odinstaluj", "--z-temp", "--folder", folder or ""]
                # nasza własna kopia, bez powłoki
                subprocess.Popen(polecenie,  # nosec B603
                                 env=czysta_srodowisko(), cwd=tempfile.gettempdir())
                return
            except OSError:
                pass
        okno = Okno(tryb_odinstaluj=True, folder_odinst=folder or None)
        okno.mainloop()
        if (ZAMROZONY and "--z-temp" in args
                and _wewnatrz(_porownawcza(sys.executable), _porownawcza(tempfile.gettempdir()))):
            ping = os.path.join(SYSTEM32, "ping.exe")
            polecenie = f'"{CMD}" /c {ping} 127.0.0.1 -n 4 >nul & del /f /q "{sys.executable}"'
            # sys.executable leży w TEMP
            subprocess.Popen(polecenie,  # nosec B603
                             creationflags=NO_WINDOW, cwd=tempfile.gettempdir())
        return

    Okno().mainloop()


if __name__ == "__main__":
    main()
