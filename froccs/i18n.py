"""
Translations. _("English text") returns the text in the user's language.

The language comes from Preferences (Auto / English / Magyar); "Auto" follows
the system (LANG=hu_HU.UTF-8 -> Hungarian). A missing translation simply
shows the English text. To add a language: add a dict like HU and list it in
LANGUAGES.
"""
from __future__ import annotations

import json
import locale
import os

from .paths import SETTINGS_FILE

HU = {
    # --- install progress
    "Running the installer\nFollow the installer's own window. If it starts the program at the end, close the program to continue.":
        "A telepítő fut\nKövesd a telepítő saját ablakát. Ha a végén elindítja a programot, zárd be a programot a folytatáshoz.",
    "Preparing a private copy for this app": "Saját példány készítése ehhez a programhoz",
    "Looking for the installed program": "A telepített program keresése",
    "Applying program-specific settings": "Programspecifikus beállítások alkalmazása",
    "Preparing the .NET environment": "A .NET-környezet előkészítése",
    "Creating the Windows environment\n(the first time this downloads Proton, a few minutes)":
        "A Windows-környezet létrehozása\n(első alkalommal letölti a Protont, ez pár perc)",
    "Setting display scaling to {pct} %": "Megjelenítési méretezés beállítása: {pct} %",
    "{path} already exists": "{path} már létezik",
    "Installing {what}": "Telepítés: {what}",
    "Waiting for the background preparation to finish…": "Várakozás a háttérben futó előkészítésre…",
    "Could not create the Windows environment.\nSee {log}": "Nem sikerült létrehozni a Windows-környezetet.\nRészletek: {log}",
    # --- components
    "Microsoft core fonts": "Microsoft alapbetűtípusok",
    "Visual C++ runtime": "Visual C++ futtatókörnyezet",
    ".NET Framework 4.8 (slow, about 10 minutes)": ".NET Framework 4.8 (lassú, kb. 10 perc)",
    "MSXML 6": "MSXML 6",
    "GDI+": "GDI+",
    "MFC runtime": "MFC futtatókörnyezet",
    "font smoothing": "betűsimítás",
    "Arial font": "Arial betűtípus",
    "Visual C++ 2005 runtime": "Visual C++ 2005 futtatókörnyezet",
    "Visual C++ 2008 runtime": "Visual C++ 2008 futtatókörnyezet",
    "Visual C++ 2013 runtime": "Visual C++ 2013 futtatókörnyezet",
    # --- graphics / DLL modes
    "Vulkan (DXVK) - fastest, for 3D/CAD": "Vulkan (DXVK) – leggyorsabb, 3D/CAD-hez",
    "OpenGL (WineD3D) - most compatible for 2D tools": "OpenGL (WineD3D) – legkompatibilisebb 2D-s programokhoz",
    "native,builtin": "Windows-os, majd Wine-os",
    "builtin,native": "Wine-os, majd Windows-os",
    "native": "csak Windows-os",
    "builtin": "csak Wine-os",
    "disabled": "kikapcsolva",
    # --- installer analysis
    "Program": "Program",
    "Windows Installer (MSI)": "Windows Installer (MSI)",
    "Inno Setup installer": "Inno Setup telepítő",
    "NSIS installer": "NSIS telepítő",
    "WiX Burn bundle": "WiX Burn csomag",
    "InstallShield installer": "InstallShield telepítő",
    "7-Zip self-extractor": "7-Zip önkicsomagoló",
    "Squirrel (Electron) installer": "Squirrel (Electron) telepítő",
    "Installs Windows hardware drivers. Those can't work under Wine - devices that need them (e.g. USB PLC cables) won't be usable. The rest of the program may still work.":
        "Windows-os hardverillesztőket telepít. Ezek Wine alatt nem működnek, így az ezeket igénylő eszközök (pl. USB-s PLC-kábelek) nem lesznek használhatók. A program többi része ettől még működhet.",
    "Uses DirectX 12: needs a Vulkan-capable GPU driver.": "DirectX 12-t használ: Vulkan-képes videokártya-illesztő kell hozzá.",
    # --- recipes
    "Fusion needs the Fusion extension to work properly. Add it first: Preferences → Extensions.":
        "A Fusion megfelelő működéséhez a Fusion bővítmény kell. Előbb azt add hozzá: Beállítások → Bővítmények.",
    "Loads slowly": "Lassan töltődik be",
    "While it runs, GNOME waits a minute before asking whether a program that isn't responding should be closed.":
        "Amíg fut, a GNOME egy percet vár, mielőtt megkérdezi, hogy bezárja-e a nem válaszoló programot.",
    # --- silent installers
    "The installer is working in the background": "A telepítő a háttérben dolgozik",
    "It has no window of its own. This can take 10 to 30 minutes.":
        "Nincs saját ablaka. 10–30 percig is eltarthat.",
    "{mb} MB installed · {n} minutes": "{mb} MB telepítve · {n} perce fut",
    "The installer hasn't written anything for {n} minutes": "A telepítő ennyi perce nem írt semmit: {n}",
    "It may still be working. If nothing changes for a long time, it is probably stuck.":
        "Lehet, hogy még dolgozik. Ha sokáig nem változik semmi, valószínűleg elakadt.",
    # --- extensions
    "Extensions":
        "Bővítmények",
    "Add extension…":
        "Bővítmény hozzáadása…",
    "Choose an extension":
        "Válassz bővítményt",
    "Add support for one big program, such as Autodesk Fusion. Extensions are separate downloads, so you only have what you use.":
        "Egy-egy nagy program támogatását adják hozzá, például az Autodesk Fusionét. Külön tölthetők le, így csak az van a gépeden, amit használsz.",
    "No extensions yet":
        "Még nincs bővítmény",
    "Download a .froccsext file, then add it here or drop it on the Fröccs window.":
        "Tölts le egy .froccsext fájlt, majd add hozzá itt, vagy húzd a Fröccs ablakára.",
    "Programs installed with it stay, but lose the extras the extension gives them.":
        "A vele telepített programok megmaradnak, de elveszítik a bővítmény nyújtotta többletet.",
    "Install {name}…":
        "{name} telepítése…",
    "Can't add this extension":
        "Ez a bővítmény nem adható hozzá",
    "Update {name}?":
        "Frissíted: {name}?",
    "Add {name}?":
        "Hozzáadod: {name}?",
    "Add":
        "Hozzáadás",
    "Version {version}, by {author}. An extension can do anything your own programs can, so only add ones from a source you trust.":
        "{version} verzió, készítette: {author}. Egy bővítmény bármit megtehet, amit a saját programjaid, ezért csak megbízható forrásból származót adj hozzá.",
    "{name} added":
        "{name} hozzáadva",
    "Adding {name}":
        "{name} hozzáadása",
    "Install {name} now?":
        "Telepíted most: {name}?",
    "You can also do it later from the ☰ menu.":
        "Később is megteheted a ☰ menüből.",
    "This isn't a valid Fröccs extension.":
        "Ez nem érvényes Fröccs-bővítmény.",
    "{name} needs Fröccs {version} or newer.":
        "A(z) {name} bővítményhez legalább a Fröccs {version} verziója kell.",
    "Not enough free disk space for the extension.":
        "Nincs elég szabad hely a bővítményhez.",
    "Getting the program's own Proton version":
        "A program saját Proton-verziójának beszerzése",
    "The Proton version is damaged (checksum mismatch). Try again.":
        "A Proton-verzió sérült (nem egyezik az ellenőrző összeg). Próbáld újra.",
    "Unpacking":
        "Kicsomagolás",
    # --- downloading a program's own installer
    "Downloads the full installer": "A teljes telepítőt tölti le",
    "About {size} MB, directly from the maker.": "Kb. {size} MB, közvetlenül a gyártótól.",
    "Use the full installer instead (recommended)": "Inkább a teljes telepítő használata (ajánlott)",
    "The small web installer often fails under Wine. Fröccs downloads the full one from the maker, about {size} MB.":
        "A kis webes telepítő Wine alatt gyakran hibázik. A Fröccs letölti a gyártótól a teljeset, kb. {size} MB.",
    "Downloading the installer\n{got} of {total} MB": "A telepítő letöltése\n{got} / {total} MB",
    "Not enough free disk space for the download.": "Nincs elég szabad hely a letöltéshez.",
    "Download cancelled": "Letöltés megszakítva",
    "Add a portable program": "Hordozható program hozzáadása",
    "From a folder…": "Mappából…",
    "From a single .exe…": "Egyetlen .exe fájlból…",
    "Choose the program's folder": "Válaszd ki a program mappáját",
    "Portable program: {name}": "Hordozható program: {name}",
    "Copied into its own environment": "Saját környezetbe másolva",
    "{size} MB, {n} files. The original stays where it is.":
        "{size} MB, {n} fájl. Az eredeti a helyén marad.",
    "This is a portable program": "Ez egy hordozható program",
    "It runs without installing. Fröccs copies it and adds it to the apps menu.":
        "Telepítés nélkül fut. A Fröccs lemásolja, és felveszi az alkalmazásmenübe.",
    "That's not a Windows program (.exe).": "Ez nem Windows-program (.exe).",
    "Choose the program's own folder, not one with everything in it.":
        "A program saját mappáját válaszd, ne olyat, amiben minden benne van.",
    "There's no Windows program (.exe) in this folder.":
        "Ebben a mappában nincs Windows-program (.exe).",
    "Not enough free disk space to copy the program.":
        "Nincs elég szabad hely a program másolásához.",
    "Copying the program ({size} MB)": "A program másolása ({size} MB)",
    "The program couldn't be copied: {error}": "A programot nem sikerült lemásolni: {error}",
    "The installer couldn't be downloaded": "A telepítőt nem sikerült letölteni",
    "The program's own Proton version couldn't be added":
        "A program saját Proton-verzióját nem sikerült hozzáadni",
    "Use regular Proton": "Sima Proton használata",
    "Regular Proton may work too, but that isn't tested. You can change the version later in the program's settings.":
        "Sima Protonnal is működhet, de ezt nem teszteltük. A verziót később is módosíthatod a program beállításaiban.",
    "If you already have the file, choose it. You can also download it in a browser or on another computer: {link}":
        "Ha már megvan a fájl, válaszd ki. Letöltheted böngészőben vagy egy másik gépen is: {link}",
    "{file} isn't the right file, or it's damaged. {wanted} is needed.":
        "A(z) {file} nem a megfelelő fájl, vagy sérült. Ez kell: {wanted}.",
    "Choose file…": "Fájl kiválasztása…",
    "Try again": "Újrapróbálás",
    "The download was cut off. Please try again.": "A letöltés megszakadt. Próbáld újra.",
    "Download failed: {error}": "A letöltés nem sikerült: {error}",
    "Setting the Windows version": "A Windows-verzió beállítása",
    "Recent AutoCAD, Inventor and Revit versions often fail to install or start under Wine. It's worth a try, but plan for a Windows VM (WinBoat) if it doesn't work.":
        "Az újabb AutoCAD, Inventor és Revit verziók Wine alatt gyakran nem települnek vagy nem indulnak el. Érdemes megpróbálni, de ha nem megy, számolj Windows-os virtuális géppel (WinBoat).",
    "In the CODESYS installer choose a custom setup and keep only CODESYS itself: deselect Gateway, OPC and Control services. Don't install the SVN plug-in, it breaks the installation.":
        "A CODESYS telepítőben válaszd az egyéni telepítést, és csak magát a CODESYS-t hagyd bejelölve: a Gateway, az OPC és a Control szolgáltatásokat vedd ki. Az SVN bővítményt ne telepítsd, mert tönkreteszi a telepítést.",
    "TIA Portal and STEP 7 need Windows services and drivers that Wine doesn't have, so they almost certainly won't work here. Use a Windows VM (WinBoat) for them.":
        "A TIA Portalhoz és a STEP 7-hez olyan Windows-szolgáltatások és illesztők kellenek, amelyek a Wine-ban nincsenek meg, így itt szinte biztosan nem fognak működni. Ezekhez használj Windows-os virtuális gépet (WinBoat).",
    "Omron's USB drivers can't work under Wine. Connect to the PLC over a USB-serial adapter (map it under Settings → Files → Serial ports) or over Ethernet instead.":
        "Az Omron USB-illesztői Wine alatt nem működnek. Csatlakozz a PLC-hez USB–soros átalakítóval (Beállítások → Fájlok → Soros portok) vagy Etherneten.",
    # --- health check
    "umu-launcher": "umu-launcher",
    "Missing: nothing can run without it.": "Hiányzik: nélküle semmi sem tud futni.",
    "Run install.sh again (without sudo)": "Futtasd újra az install.sh-t (sudo nélkül)",
    "Proton": "Proton",
    "None downloaded yet. The first install downloads GE-Proton automatically (~500 MB).":
        "Még nincs letöltve. Az első telepítés automatikusan letölti a GE-Protont (~500 MB).",
    "Vulkan graphics driver": "Vulkan grafikus illesztő",
    "Not found. DXVK graphics need Vulkan.": "Nem található. A DXVK grafikához Vulkan kell.",
    "Available. Can be turned on per app.": "Elérhető. Programonként bekapcsolható.",
    "Exists but your user can't open /dev/ntsync.": "Létezik, de a felhasználód nem tudja megnyitni a /dev/ntsync-et.",
    "Kernel module not loaded (optional, makes heavy programs faster).":
        "A kernelmodul nincs betöltve (nem kötelező, a nehéz programokat gyorsítja).",
    "Program icons": "Programikonok",
    "icoutils installed": "Az icoutils telepítve van",
    "icoutils missing: shortcuts get a generic icon.": "Hiányzik az icoutils: a parancsikonok általános ikont kapnak.",
    "Power mode": "Energiagazdálkodási mód",
    "Serial ports (PLC cables)": "Soros portok (PLC-kábelek)",
    "Your user isn't in the '{group}' group, so programs can't open USB-serial adapters. Log out and in after the fix.":
        "A felhasználód nincs a „{group}” csoportban, így a programok nem tudják megnyitni az USB–soros átalakítókat. A javítás után jelentkezz ki és be.",
    "System": "Rendszer",
    "read-only system": "csak olvasható rendszer",
    "unknown distribution: package hints may not fit": "ismeretlen disztribúció: a csomagjavaslatok nem biztos, hogy illenek",
    "File system": "Fájlrendszer",
    "Free disk space": "Szabad lemezterület",
    "Installer speed mode": "Gyors telepítési mód",
    "On, but libeatmydata is missing, so it does nothing.": "Be van kapcsolva, de hiányzik a libeatmydata, így nem csinál semmit.",
    "Your browser won't send login links to this program. Open its Settings → Advanced → Scan again.":
        "A böngésződ nem fogja ennek a programnak küldeni a bejelentkezési hivatkozásokat. Nyisd meg a Beállítások → Speciális → Újrakeresés lehetőséget.",
    # --- restore points / backup
    "Manual": "Kézi",
    "Before running another program": "Másik program futtatása előtt",
    "Before changing the Proton version": "A Proton-verzió váltása előtt",
    "Close the program first: Windows keeps its settings in memory while it runs, so a copy now would be incomplete.":
        "Előbb zárd be a programot: futás közben a Windows a memóriában tartja a beállításait, így a másolat most hiányos lenne.",
    "Close the program before exporting it.": "Exportálás előtt zárd be a programot.",
    "That folder doesn't look like a Wine prefix (no drive_c and system.reg inside).":
        "Ez a mappa nem tűnik Wine-prefixnek (nincs benne drive_c és system.reg).",
    # --- window
    "Display scaling": "Megjelenítési méretezés",
    "100 % = normal. Use 125 % or 150 % on laptop screens.": "100 % = normál. Laptopkijelzőn használj 125 %-ot vagy 150 %-ot.",
    "Heads-up": "Figyelem",
    "Checking the installer…": "A telepítő ellenőrzése…",
    "nothing special detected": "semmi különleges",
    "Some installers leave background services running, so Fröccs can't tell when they are done. Click this once the installer window is closed.":
        "Egyes telepítők a háttérben futó szolgáltatásokat hagynak maguk után, így a Fröccs nem tudja megállapítani, mikor végeztek. Kattints ide, ha a telepítő ablaka bezárult.",
    "OK": "OK",
    "Choose the program": "Válaszd ki a programot",
    "Choose a folder": "Válassz mappát",
    "Login & web links": "Bejelentkezés és webes hivatkozások",
    "Logs": "Naplók",
    "None found. If the program logs in through your browser, start it once, then click Scan again.":
        "Nem található. Ha a program a böngészőn keresztül jelentkeztet be, indítsd el egyszer, majd kattints az Újrakeresés gombra.",
    "Export": "Exportálás",
    "Save this program with all its settings as one file. Import it in Fröccs on the other computer.":
        "A program mentése minden beállításával együtt egyetlen fájlba. A másik gépen importáld a Fröccsben.",
    "Cancel": "Mégse",
    "Create": "Létrehozás",
    "Restore": "Visszaállítás",
    "Download the newest GE-Proton": "A legújabb GE-Proton letöltése",
    "About 500 MB": "Kb. 500 MB",
    "Checking…": "Ellenőrzés…",
    "Default display scaling": "Alapértelmezett méretezés",
    "Import a Fröccs file…": "Fröccs-fájl importálása…",
    "Import an existing Wine or Steam folder…": "Meglévő Wine- vagy Steam-mappa importálása…",
    "Proton versions": "Proton-verziók",
    "Health check": "Állapotellenőrzés",
    "Preferences": "Beállítások",
    "About Fröccs": "A Fröccs névjegye",
    "Choose a Windows installer": "Válassz Windows-telepítőt",
    "Choose a Fröccs file": "Válassz Fröccs-fájlt",
    "Importing… this can take a few minutes": "Importálás… ez eltarthat néhány percig",
    "Choose the Wine prefix folder": "Válaszd ki a Wine-prefix mappáját",
    "Run a program in this app's environment": "Program futtatása ennek az alkalmazásnak a környezetében",
    "Log in": "Bejelentkezés",
    "Remove": "Eltávolítás",
    "Add software": "Szoftver hozzáadása",
    "Import": "Importálás",
    "Name in the apps menu": "Név az alkalmazásmenüben",
    "Advanced": "Speciális",
    "Set automatically. Change only if needed.": "Automatikusan beállítva. Csak szükség esetén változtasd.",
    ".NET Framework 4.8": ".NET Framework 4.8",
    "Needed by many engineering and business programs.": "Sok mérnöki és üzleti programnak kell.",
    "Graphics": "Grafika",
    "Install": "Telepítés",
    "The installer is finished": "A telepítő végzett",
    "Which programs go in your apps menu?": "Mely programok kerüljenek az alkalmazásmenübe?",
    "The first ticked one is the main program.": "Az első bejelölt lesz a fő program.",
    "Browse…": "Tallózás…",
    "Add to apps menu": "Hozzáadás a menühöz",
    "Installation failed": "A telepítés sikertelen",
    "No new program was found. Use “Browse…” to pick it yourself.": "Nem található új program. A „Tallózás…” gombbal kiválaszthatod magad.",
    "Choose which programs go in your apps menu.": "Válaszd ki, mely programok kerüljenek az alkalmazásmenübe.",
    "General": "Általános",
    "Name": "Név",
    "Start when I log in": "Indítás bejelentkezéskor",
    "Useful for licence servers and gateways.": "Licencszerverekhez és gatewayekhez hasznos.",
    "Launch options": "Indítási beállítások",
    "Use launch options": "Indítási beállítások használata",
    "Arguments": "Argumentumok",
    "Environment variables (NAME=value …)": "Környezeti változók (NÉV=érték …)",
    "Apps menu entries": "Menübejegyzések",
    "Extra programs from this app, e.g. configuration tools.": "Az alkalmazás további programjai, pl. konfigurációs eszközök.",
    "Add an entry": "Bejegyzés hozzáadása",
    "Change the main program": "A fő program módosítása",
    "Files": "Fájlok",
    "Folders": "Mappák",
    "Use my own folders": "A saját mappáim használata",
    "The program's Documents, Desktop, Downloads… are your real folders. Off: the program gets private ones.":
        "A program Dokumentumok, Asztal, Letöltések… mappái a te valódi mappáid. Kikapcsolva a program saját, külön mappákat kap.",
    "Hide the rest of my system": "A rendszer többi részének elrejtése",
    "Removes drive Z: (your whole Linux system). Your home folder is still reachable as H:.":
        "Eltávolítja a Z: meghajtót (a teljes Linux-rendszered). A saját mappád H:-ként továbbra is elérhető.",
    "Drives": "Meghajtók",
    "Show a folder to the program as a drive letter.": "Egy mappa megjelenítése a program számára meghajtóbetűjelként.",
    "Add a drive": "Meghajtó hozzáadása",
    "File types": "Fájltípusok",
    "Add a file type, e.g. dwg": "Fájltípus hozzáadása, pl. dwg",
    "Serial ports": "Soros portok",
    "Connect PLC cables (USB-serial adapters) to COM ports.": "PLC-kábelek (USB–soros átalakítók) hozzárendelése COM portokhoz.",
    "Not connected": "Nincs hozzárendelve",
    "Compatibility": "Kompatibilitás",
    "Proton version": "Proton-verzió",
    "Pin a version so updates can't break a working program. Valve's own builds installed in Steam are listed too.":
        "Rögzíts egy verziót, hogy a frissítések ne tehessenek tönkre egy működő programot. A Steamben telepített, Valve-féle változatok is itt vannak.",
    "NTSYNC": "NTSYNC",
    "Native Wayland (experimental)": "Natív Wayland (kísérleti)",
    "Sharper on scaled screens, but some programs break.": "Méretezett kijelzőn élesebb, de egyes programok hibásan működnek vele.",
    "DLL overrides": "DLL-felülbírálások",
    "Choose whether Windows' own (native) or Wine's (built-in) version of a DLL is used. Many program fixes are exactly this.":
        "Megadhatod, hogy egy DLL-ből a Windows saját (native) vagy a Wine beépített (builtin) változata legyen használva. Sok programjavítás pontosan ennyi.",
    "Add a DLL, e.g. msvcp140": "DLL hozzáadása, pl. msvcp140",
    "Troubleshooting": "Hibaelhárítás",
    "Scan again": "Újrakeresés",
    "Debug mode": "Hibakereső mód",
    "Writes a detailed log of what Wine does. Slower; turn off when done.": "Részletes naplót ír arról, mit csinál a Wine. Lassabb; ha végeztél, kapcsold ki.",
    "Open": "Megnyitás",
    "Your browser sends these links to this program: {list}": "A böngésződ ezeket a hivatkozásokat küldi ennek a programnak: {list}",
    "Backup": "Mentés",
    "Restore points": "Visszaállítási pontok",
    "A saved copy of the program and its settings. Make one before updates or experiments; go back if something breaks.":
        "A program és beállításainak mentett másolata. Frissítés vagy kísérletezés előtt készíts egyet, és ha valami elromlik, visszatérhetsz rá.",
    "Move to another computer": "Áthelyezés másik gépre",
    "Export…": "Exportálás…",
    "No restore points yet": "Még nincs visszaállítási pont",
    "Before changes": "Módosítások előtt",
    "Create a restore point": "Visszaállítási pont létrehozása",
    "Go back to this restore point?": "Visszatérsz erre a visszaállítási pontra?",
    "The program is closed and everything since then is undone. Files you saved in your own folders are kept.":
        "A program bezárul, és minden azóta történt változás elvész. A saját mappáidba mentett fájlok megmaradnak.",
    "Programs set to “Newest” use the newest version here. Pinned programs keep theirs. Versions in use can't be deleted. Valve's Proton builds installed in Steam (Proton 10.0, Experimental…) can be pinned too; manage those in Steam.":
        "A „Legújabb” beállítású programok az itteni legújabb verziót használják, a rögzítettek megtartják a sajátjukat. Használatban lévő verzió nem törölhető. A Steamben telepített Valve-féle Proton-változatok (Proton 10.0, Experimental…) is rögzíthetők; ezeket a Steamben kezeld.",
    "Download": "Letöltés",
    "Not used": "Nincs használatban",
    "None yet": "Még nincs",
    "The first install downloads one automatically.": "Az első telepítés automatikusan letölt egyet.",
    "New programs": "Új programok",
    "Prepare Windows environments in the background": "Windows-környezetek előkészítése a háttérben",
    "The one-time .NET setup (~15 min) happens before you need it.": "Az egyszeri .NET-telepítés (~15 perc) még azelőtt lezajlik, hogy szükséged lenne rá.",
    "Safety": "Biztonság",
    "Automatic restore points": "Automatikus visszaállítási pontok",
    "Before running another program in an app (installers, updates) and before changing its Proton version. The last 3 are kept.":
        "Másik program (telepítő, frissítés) futtatása előtt egy alkalmazásban, illetve a Proton-verzió váltása előtt. Az utolsó 3 marad meg.",
    "Install speed (experimental)": "Telepítési sebesség (kísérleti)",
    "Faster writes on Btrfs": "Gyorsabb írás Btrfs-en",
    "Turns off copy-on-write for new programs. Uses more disk space; copies are no longer instant.":
        "Az új programoknál kikapcsolja a copy-on-write-ot. Több helyet foglal, és a másolás már nem azonnali.",
    "Skips the constant “save to disk now” calls during installs. Much faster, but a crash mid-install can damage that install. Needs libeatmydata.":
        "Telepítés közben kihagyja az állandó „azonnal lemezre írás” hívásokat. Sokkal gyorsabb, de egy telepítés közbeni összeomlás tönkreteheti azt a telepítést. A libeatmydata kell hozzá.",
    "Grid view": "Rácsnézet",
    "No software yet": "Még nincs szoftver",
    "Pick a Windows installer (.exe or .msi), or drop it here.\nFröccs installs it and puts it in your apps menu.":
        "Válassz egy Windows-telepítőt (.exe vagy .msi), vagy húzd ide.\nA Fröccs telepíti, és felveszi az alkalmazásmenübe.",
    "umu-launcher is missing. Run install.sh again (without sudo).": "Hiányzik az umu-launcher. Futtasd újra az install.sh-t (sudo nélkül).",
    "Start": "Indítás",
    "Settings": "Beállítások",
    "Run another .exe here…": "Másik .exe futtatása itt…",
    "Paste a login link…": "Bejelentkezési hivatkozás beillesztése…",
    "Open C: drive": "C: meghajtó megnyitása",
    "Create restore point": "Visszaállítási pont létrehozása",
    "Force stop": "Kényszerített leállítás",
    "Show log": "Napló megtekintése",
    "Install umu-launcher first (see the bar at the top)": "Előbb telepítsd az umu-launchert (lásd a felső sávot)",
    "Imported program": "Importált program",
    "Exporting… this can take a few minutes": "Exportálás… ez eltarthat néhány percig",
    "Paste the login link": "Illeszd be a bejelentkezési hivatkozást",
    "Creating restore point…": "Visszaállítási pont létrehozása…",
    "This deletes the program, its settings, its restore points and its C: drive. Files in your own folders are kept.":
        "Ez törli a programot, a beállításait, a visszaállítási pontjait és a C: meghajtóját. A saját mappáidban lévő fájlok megmaradnak.",
    "Known-good settings are applied automatically.": "A bevált beállítások automatikusan érvénybe lépnek.",
    "This program uses modern .NET. Most installers bring it along; if the program says it's missing, install the .NET Desktop Runtime from Microsoft with “Run another .exe here”.":
        "Ez a program modern .NET-et használ. A legtöbb telepítő magával hozza; ha a program hiányolja, telepítsd a Microsoft .NET Desktop Runtime-ot a „Másik .exe futtatása itt” menüponttal.",
    "{name} is now in your apps menu": "A(z) {name} bekerült az alkalmazásmenübe",
    "main": "fő",
    "No adapter is plugged in right now.": "Jelenleg nincs csatlakoztatva átalakító.",
    "Faster for heavy, multi-threaded programs.": "Gyorsabb a nehéz, többszálú programoknál.",
    "Turn on": "Bekapcsolás",
    "Makes heavy, multi-threaded programs faster. It's off on this computer.":
        "Gyorsabbá teszi a nehéz, többszálú programokat. Ezen a gépen ki van kapcsolva.",
    "NTSYNC is on. Restart open programs.": "NTSYNC bekapcsolva. Indítsd újra a futó programokat.",
    "NTSYNC is on, but only until the computer restarts.":
        "Az NTSYNC bekapcsolva, de csak a gép újraindításáig.",
    "NTSYNC couldn't be turned on. It needs Linux 6.14 or newer, with the ntsync kernel module.":
        "Az NTSYNC-et nem sikerült bekapcsolni. Linux 6.14 vagy újabb kell hozzá, az ntsync kernelmodullal.",
    "The system didn't allow it: it needs an administrator's password.":
        "A rendszer nem engedte: rendszergazdai jelszó kell hozzá.",
    "Couldn't ask for the password (pkexec is missing). The health check has a command for the terminal.":
        "Nem sikerült jelszót kérni (hiányzik a pkexec). Az állapotellenőrzésben van egy parancs a terminálhoz.",
    "Delete": "Törlés",
    "Restored": "Visszaállítva",
    "You already have the newest version.": "Már a legújabb verzió van meg.",
    "Menu": "Menü",
    "Tip: install icoutils to get program icons ({cmd})": "Tipp: telepítsd az icoutils csomagot a programikonokhoz ({cmd})",
    "Click to start, right-click for more": "Kattintás: indítás, jobb klikk: további lehetőségek",
    "That's not a Windows program (.exe or .msi)": "Ez nem Windows-program (.exe vagy .msi)",
    "Login link sent": "Bejelentkezési hivatkozás elküldve",
    "No log yet": "Még nincs napló",
    "Installer: {name}": "Telepítő: {name}",
    "Your screen runs at {pct} %. 100 % = normal size.": "A kijelződ {pct} %-on fut. 100 % = normál méret.",
    "Recognized: {name}": "Felismerve: {name}",
    "Uses: {list}": "Használja: {list}",
    "{name} is installed": "A(z) {name} telepítve",
    "These files get “Open with {name}” in your file manager.": "Ezeknél a fájloknál a fájlkezelőben megjelenik a „Megnyitás ezzel: {name}” lehetőség.",
    "Newest (currently {name})": "Legújabb (jelenleg {name})",
    "Scaling saved. Restart the program to see it.": "Méretezés mentve. Indítsd újra a programot, hogy lásd.",
    "Used by: {list}": "Használja: {list}",
    "Newest": "Legújabb",
    "Preparing Windows environments in the background:": "Windows-környezetek előkészítése a háttérben:",
    "Export {name}": "{name} exportálása",
    "Starting {name}…": "{name} indítása…",
    "After signing in, the browser tries to open a link like “adskidmgr:/login?code=…”. If nothing happened, copy that link (from the browser's console, F12) and paste it here. {name} must be running.":
        "Bejelentkezés után a böngésző egy „adskidmgr:/login?code=…” formájú hivatkozást próbál megnyitni. Ha nem történt semmi, másold ki ezt a hivatkozást (a böngésző konzoljából, F12) és illeszd be ide. A(z) {name} programnak futnia kell.",
    "Restore point created": "Visszaállítási pont létrehozva",
    "Remove {name}?": "Eltávolítod: {name}?",
    "Run Windows software on Linux with Proton.": "Windows-szoftverek futtatása Linuxon, Protonnal.",
    "Some components failed to install: {names}. The program may still work.": "Néhány összetevőt nem sikerült telepíteni: {names}. A program ettől még működhet.",
    "automatic": "automatikus",
    "Downloaded {name}": "Letöltve: {name}",
    "Restore point made, starting the program…": "Visszaállítási pont kész, a program indul…",
    "Starting the program…": "A program indul…",
    "{name} stopped": "A(z) {name} leállítva",
    "{name} isn't running": "A(z) {name} nem fut",
    "Exported to {path}": "Exportálva ide: {path}",
    "Command copied. Paste it in a terminal.": "Parancs kimásolva. Illeszd be egy terminálba.",
    "{name} removed": "A(z) {name} eltávolítva",
    "{name}: display scaling": "{name}: megjelenítési méretezés",
    "Set to {pct} % in Fröccs, but not applied inside the program's Windows environment.":
        "A Fröccsben {pct} % van beállítva, de a program Windows-környezetében nem lépett érvénybe.",
    "Tray icon window": "Tálcaikon-ablak",
    "GNOME has no tray, so Wine shows the program's tray icons in a small window of its own. Turn on if the program hides in the tray and you need the icon to get it back.":
        "A GNOME-ban nincs tálcaterület, ezért a Wine egy saját kis ablakban mutatja a program tálcaikonjait. Kapcsold be, ha a program a tálcára rejtőzik, és az ikonnal tudod csak visszahozni.",
    "Experiences of other users": "Mások tapasztalatai",
    "FPS limit": "FPS-korlát",
    "0 = no limit. Saves battery and keeps the laptop cooler.": "0 = nincs korlát. Kíméli az akkumulátort, és hűvösebben tartja a laptopot.",
    "Measuring…": "Mérés…",
    "Downloaded components": "Letöltött összetevők",
    "Update Fröccs from a file…": "Fröccs frissítése fájlból…",
    "Disk usage & clean-up": "Lemezhasználat és takarítás",
    "Choose a Fröccs release file": "Válassz Fröccs-kiadásfájlt",
    "Updating…": "Frissítés…",
    "Match my screen automatically": "Automatikus igazítás a kijelzőhöz",
    "Fonts": "Betűtípusok",
    "Extra fonts for this program, e.g. ISO or company fonts used in drawings. Close the program before changing them.":
        "További betűtípusok ehhez a programhoz, pl. rajzokon használt ISO- vagy céges betűtípusok. Módosításuk előtt zárd be a programot.",
    "Install fonts…": "Betűtípusok telepítése…",
    "Games": "Játékok",
    "Real fullscreen": "Valódi teljes képernyő",
    "Fullscreen games cover the top bar instead of ending up one bar shorter than the screen. Turn off if a program's window goes fullscreen when it shouldn't.":
        "A teljes képernyős játékok a felső sávot is eltakarják, és nem lesznek egy sávnyival kisebbek a képernyőnél. Kapcsold ki, ha egy program ablaka akkor is teljes képernyős lesz, amikor nem kellene.",
    "Use my screen's resolution": "A kijelzőm felbontásának használata",
    "Before each start, fixes a saved resolution or refresh rate that doesn't fit the screen (World of Warcraft, Unreal and Unity games). What you pick in the game is kept.":
        "Minden indítás előtt kijavítja a játék elmentett felbontását vagy frissítési gyakoriságát, ha nem illik a kijelzőhöz (World of Warcraft, Unreal és Unity játékok). Amit a játékban választasz, az megmarad.",
    "Run in Gamescope": "Futtatás Gamescope-ban",
    "Valve's game compositor (as on the Steam Deck): always true fullscreen, the game sees exactly one screen. Try it when a game's window, resolution or mouse misbehaves.":
        "A Valve játékokhoz készült kompozitora (mint a Steam Decken): mindig valódi teljes képernyő, a játék pontosan egy kijelzőt lát. Próbáld ki, ha egy játék ablaka, felbontása vagy egere rosszul viselkedik.",
    "From Steam": "A Steamből",
    "GameMode": "GameMode",
    "MangoHud overlay": "MangoHud-átfedés",
    "On Btrfs, copies share data, so the real total is often lower than the sum.":
        "Btrfs-en a másolatok közösen használják az adatokat, ezért a valós összeg gyakran kisebb az itt látható értékek összegénél.",
    "Temporary files": "Ideiglenes fájlok",
    "Shared": "Közös",
    "Ready-made Windows environments": "Előkészített Windows-környezetek",
    "Steam Runtime": "Steam Runtime",
    "only needed to rebuild the environments": "csak a környezetek újraépítéséhez kell",
    "Clean": "Takarítás",
    "Search": "Keresés",
    "Search your programs": "Keresés a programjaid között",
    "Update": "Frissítés",
    "Later": "Később",
    "Restart now": "Újraindítás most",
    "See how well {name} runs for others before installing.": "Nézd meg telepítés előtt, mennyire jól fut a(z) {name} másoknál.",
    "Not available: couldn't read the screen setup from your desktop.": "Nem elérhető: nem sikerült kiolvasni a kijelzőbeállítást az asztali környezetből.",
    "Switches the computer to full performance while the program runs.": "A program futása alatt teljes teljesítményre kapcsolja a gépet.",
    "Not installed: {cmd}": "Nincs telepítve: {cmd}",
    "Shows FPS, CPU and GPU load on top of the program.": "Megjeleníti az FPS-t, valamint a CPU- és GPU-terhelést a program felett.",
    "Delete automatic ones": "Automatikusak törlése",
    "rebuilt automatically when needed": "szükség esetén automatikusan újraépül",
    "delete unused ones under Proton versions": "a nem használtakat a Proton-verzióknál törölheted",
    "Fröccs {version} is ready to install (found in {folder})": "A Fröccs {version} telepíthető (itt található: {folder})",
    "That's not a Fröccs release file": "Ez nem Fröccs-kiadásfájl",
    "Updated": "Frissítve",
    "Choose fonts for {name}": "Betűtípusok kiválasztása: {name}",
    "Update failed": "A frissítés sikertelen",
    "Restart Fröccs to use the new version. Your programs were kept.": "Indítsd újra a Fröccsöt az új verzió használatához. A programjaid megmaradtak.",
    "At each start, use the scaling of the screen. Right now: {pct} %": "Minden indításkor a kijelző méretezését használja. Most: {pct} %",
    "auto": "auto",
    "Installed {n} font(s)": "{n} betűtípus telepítve",
    "Cleaned up": "Kitakarítva",
    "Printing": "Nyomtatás",
    "CUPS tools not found, so printing from programs won't work.": "A CUPS eszközei nem találhatók, így a programokból nem lehet nyomtatni.",
    "Game helpers": "Játéksegédek",
    "GameMode and MangoHud are installed": "A GameMode és a MangoHud telepítve van",
    "The print service (CUPS) isn't running.": "A nyomtatási szolgáltatás (CUPS) nem fut.",
    "No printers set up. A PDF printer lets programs “print” to PDF files.": "Nincs beállított nyomtató. Egy PDF-nyomtatóval a programok PDF-fájlba „nyomtathatnak”.",
    "Optional, for games: {list} not installed.": "Nem kötelező, játékokhoz: {list} nincs telepítve.",
    "Printers programs can use: {list}": "A programok által használható nyomtatók: {list}",
    "No PDF printer: add one to “print” drawings to PDF.": "Nincs PDF-nyomtató: adj hozzá egyet, hogy a rajzokat PDF-be „nyomtathasd”.",
    "Close the program first.": "Előbb zárd be a programot.",
    "Why: Fröccs builds two ready-made Windows environments once, one basic and one with .NET 4.8. Every program you add starts from an instant copy of one of them, so you don't wait about 15 minutes for .NET in the middle of an install. You can keep using your programs meanwhile.":
        "Miért: a Fröccs egyszer felépít két előkészített Windows-környezetet, egy alapot és egy .NET 4.8-asat. Minden új program ezek egyikének azonnali másolatából indul, így telepítés közben nem kell kb. 15 percet várnod a .NET-re. Közben nyugodtan használhatod a programjaidat.",
    "Preparing…": "Előkészítés…",
    "Preparing Windows environments": "Windows-környezetek előkészítése",
    "Preparing… {pct} %": "Előkészítés… {pct} %",
    "Preparing Windows environments ({pct} %)": "Windows-környezetek előkészítése ({pct} %)",
    "Now: {step}": "Most: {step}",
    "Starting…": "Indítás…",
    "Done": "Kész",
    "Windows environments are ready: new programs install faster now": "A Windows-környezetek elkészültek: az új programok mostantól gyorsabban települnek",
    "Background preparation stopped: {msg}": "A háttérben futó előkészítés leállt: {msg}",
    "Login link received, passing it to the program…": "Bejelentkezési hivatkozás érkezett, továbbítás a programnak…",
    "Language": "Nyelv",
    "Automatic (system language)": "Automatikus (rendszernyelv)",
    "Takes effect after restarting Fröccs.": "A Fröccs újraindítása után lép érvénybe.",
    # --- 0.7: keep on screen, install next to another program
    "Screen": "Kijelző",
    "With more than one screen: keep the windows on one of them. They open there, and windows dragged away are brought back.":
        "Több kijelző esetén: az ablakok az egyiken maradnak. Ott nyílnak meg, és ha elhúzod őket, visszakerülnek.",
    "Keep windows on": "Ablakok helye",
    "Any screen": "Bármelyik kijelző",
    "{name} (not connected now)": "{name} (most nincs csatlakoztatva)",
    "Not possible in native Wayland mode (Advanced → Wayland).": "Natív Wayland módban nem lehetséges (Speciális → Wayland).",
    "Couldn't read the screens from your desktop.": "Nem sikerült kiolvasni a kijelzőket az asztali környezetből.",
    "Only one screen is connected right now.": "Most csak egy kijelző van csatlakoztatva.",
    "left": "bal", "right": "jobb", "middle": "középső", "top": "felső", "bottom": "alsó",
    "main screen": "fő kijelző",
    "Install into": "Telepítés ide",
    "A new, separate environment": "Új, különálló környezet",
    "Next to {name}": "{name} mellé",
    "Shares the C: drive with {name}": "Közös C: meghajtó ezzel: {name}",
    "Both programs see each other's files, like on one Windows PC. Display scaling, Proton version and the other settings are {name}'s.":
        "A két program látja egymás fájljait, mint egy Windowsos gépen. A méretezés, a Proton-verzió és a többi beállítás a(z) {name} beállítása.",
    "This installer seems to need .NET Framework 4.8, which {name}'s environment doesn't have. It may not work.":
        "Úgy tűnik, ennek a telepítőnek .NET Framework 4.8 kell, ami a(z) {name} környezetében nincs meg. Lehet, hogy nem fog működni.",
    "{what} has its own recommended settings, which are only applied in a new environment.":
        "A(z) {what} saját ajánlott beállításai csak új környezetben kerülnek alkalmazásra.",
    "{name} was removed.": "A(z) {name} el lett távolítva.",
    "Close {name} first, then try again.": "Előbb zárd be: {name}, aztán próbáld újra.",
    "{name}'s Windows environment is missing.": "A(z) {name} Windows-környezete hiányzik.",
    "Creating a restore point of {name}": "Visszaállítási pont készítése: {name}",
    "Which new programs get an apps-menu entry?": "Mely új programok kapjanak menübejegyzést?",
    "They start inside {name}'s environment. You can also start them from {name}'s ⋮ menu in Fröccs.":
        "A(z) {name} környezetében indulnak. A Fröccsben a(z) {name} ⋮ menüjéből is elindíthatod őket.",
    "No new program was found. Use “Browse…” to pick it yourself, or just close this if you don't need a menu entry.":
        "Nem található új program. A „Tallózás…” gombbal kiválaszthatod magad, vagy zárd be, ha nem kell menübejegyzés.",
    "Installed next to {name}": "Telepítve a(z) {name} mellé",
    "Start {name}": "{name} indítása",
    "Install another program here…": "Másik program telepítése ide…",
    "Choose an installer to put next to {name}": "Válassz telepítőt a(z) {name} mellé",
}

LANGUAGES = {"hu": HU}


def _pick_language() -> str:
    try:
        lang = json.loads(SETTINGS_FILE.read_text()).get("language", "auto")
    except (OSError, ValueError):
        lang = "auto"
    if lang != "auto":
        return lang
    for var in ("LC_ALL", "LC_MESSAGES", "LANG", "LANGUAGE"):
        val = os.environ.get(var)
        if val:
            return val.split(":")[0][:2].lower()
    loc = locale.getlocale()[0] or ""
    return loc[:2].lower()


_TABLE = LANGUAGES.get(_pick_language(), {})

# gettext language codes for GTK/libadwaita's own texts (buttons, About...)
_TOOLKIT = {"en": "en_US:en", "hu": "hu_HU:hu"}
SYSTEM_LANGUAGE_VAR = "FROCCS_SYSTEM_LANGUAGE"


def apply_toolkit_language() -> None:
    """
    GTK and libadwaita translate their built-in texts (Cancel/Open buttons,
    the About window, search fields...) with gettext, which follows the
    LANGUAGE environment variable. When the user picked a language in
    Preferences, set it BEFORE GTK starts so those texts match. The system
    value is remembered so the Windows programs we launch keep their own
    language (see core.base_env).
    """
    try:
        choice = json.loads(SETTINGS_FILE.read_text()).get("language", "auto")
    except (OSError, ValueError):
        choice = "auto"
    if choice in _TOOLKIT and SYSTEM_LANGUAGE_VAR not in os.environ:
        os.environ[SYSTEM_LANGUAGE_VAR] = os.environ.get("LANGUAGE", "")
        os.environ["LANGUAGE"] = _TOOLKIT[choice]


def _(text: str) -> str:
    return _TABLE.get(text, text)


def add(language: str, table: dict) -> None:
    """Texts of an extension. Fröccs' own ones win."""
    if language == _pick_language():
        for k, v in table.items():
            _TABLE.setdefault(k, v)
