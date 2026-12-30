"""
Buduje Instalator.exe:
  1. PyInstaller: app.py -> folder MojeProcesy (MojeProcesy.exe + _internal)
  2. pakuje ten folder do app.zip
  3. PyInstaller: instalator.py (+ app.zip, ikona) -> dist/Instalator.exe

Procesy przykładowe pochodzą z modułu domyslne_procesy.py (dołączany automatycznie).

Użycie:  python zbuduj_instalator.py
Wymaga:  pip install -r requirements-dev.txt
"""
import os
import shutil
import subprocess
import sys
import tempfile
import zipfile

TU = os.path.dirname(os.path.abspath(__file__))
WYNIK = os.path.join(TU, "dist")
BUD = os.path.join(tempfile.gettempdir(), "MojeProcesy_budowanie")
WERSJA = (2, 0, 0, 0)


def plik_wersji(nazwa_pliku, opis):
    w = ", ".join(map(str, WERSJA))
    ws = ".".join(map(str, WERSJA[:3]))
    tekst = f"""VSVersionInfo(
  ffi=FixedFileInfo(filevers=({w}), prodvers=({w}), mask=0x3f, flags=0x0, OS=0x40004,
                    fileType=0x1, subtype=0x0, date=(0, 0)),
  kids=[
    StringFileInfo([StringTable('041504B0', [
      StringStruct('CompanyName', 'Moje Procesy'),
      StringStruct('FileDescription', '{opis}'),
      StringStruct('FileVersion', '{ws}'),
      StringStruct('InternalName', '{nazwa_pliku}'),
      StringStruct('OriginalFilename', '{nazwa_pliku}.exe'),
      StringStruct('ProductName', 'Moje Procesy'),
      StringStruct('ProductVersion', '{ws}')])]),
    VarFileInfo([VarStruct('Translation', [1045, 1200])])
  ]
)
"""
    sciezka = os.path.join(BUD, f"wersja_{nazwa_pliku}.txt")
    with open(sciezka, "w", encoding="utf-8") as f:
        f.write(tekst)
    return sciezka


def pyinstaller(*argumenty):
    polecenie = [sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean", "--windowed",
                 "--exclude-module", "numpy",
                 "--workpath", os.path.join(BUD, "work"), "--specpath", BUD, *argumenty]
    print(">", " ".join(polecenie[3:]))
    # stałe argumenty skryptu budującego
    subprocess.run(polecenie, check=True)  # nosec B603


def main():
    shutil.rmtree(BUD, ignore_errors=True)
    os.makedirs(BUD)
    ico = os.path.join(TU, "ikona.ico")
    png = os.path.join(TU, "ikona.png")
    sep = os.pathsep

    # 1. aplikacja (folder, szybki start)
    pyinstaller(
        "--onedir", "--name", "MojeProcesy", "--icon", ico,
        "--version-file", plik_wersji("MojeProcesy", "Moje Procesy"),
        "--add-data", f"{ico}{sep}.", "--add-data", f"{png}{sep}.",
        "--collect-data", "customtkinter", "--hidden-import", "pystray._win32",
        "--distpath", os.path.join(BUD, "dist"),
        os.path.join(TU, "app.py"),
    )

    # 2. app.zip
    folder_app = os.path.join(BUD, "dist", "MojeProcesy")
    zip_app = os.path.join(BUD, "app.zip")
    with zipfile.ZipFile(zip_app, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as z:
        for korzen, _, pliki in os.walk(folder_app):
            for p in pliki:
                pelna = os.path.join(korzen, p)
                z.write(pelna, os.path.relpath(pelna, folder_app))
    print("app.zip:", round(os.path.getsize(zip_app) / 1e6, 1), "MB")

    # 3. Instalator.exe (jeden plik)
    pyinstaller(
        "--onefile", "--name", "Instalator", "--icon", ico,
        "--version-file", plik_wersji("Instalator", "Instalator - Moje Procesy"),
        "--add-data", f"{zip_app}{sep}.", "--add-data", f"{ico}{sep}.",
        "--add-data", f"{png}{sep}.",
        "--collect-data", "customtkinter",
        "--distpath", WYNIK,
        os.path.join(TU, "instalator.py"),
    )
    print("\nGotowe:", os.path.join(WYNIK, "Instalator.exe"))


if __name__ == "__main__":
    main()
