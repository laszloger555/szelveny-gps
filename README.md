# Szelvényezés (Szelvény GPS) – GERYSoft Geo Mind Android app

A telefon GPS-éből megmutatja, melyik nyomvonal (tengely) melyik szelvényében vagy,
és hány méterre a tengelytől (J = jobbra +, B = balra −, a szelvényezés irányába nézve).
A tengelyek egy Civil 3D LandXML exportból jönnek (EOV, HD72). A beépített adat az `M100 FELOSZTAS.xml`,
de az appban a Menü → „XML betöltése…” gombbal bármelyik másikat betöltheted.

## APK készítése (egyszer kell beállítani, utána automatikus)

1. Regisztrálj / lépj be a github.com-on.
2. **New repository** → név: `szelveny-gps` → *Public* (így a telefonról bejelentkezés nélkül letölthető az APK;
   ha *Private*, a letöltéshez be kell lépni) → **Create repository**.
3. A repository oldalán: **uploading an existing file** → húzd be a kicsomagolt mappa **teljes tartalmát** → **Commit changes**.
4. Ellenőrizd, hogy feltöltődött-e a `.github/workflows/build.yml` fájl (rejtett mappa, a böngésző néha kihagyja).
   Ha nincs ott: **Add file → Create new file**, a fájlnév legyen `.github/workflows/build.yml`,
   a tartalma pedig a `ci/build.yml.masolat` fájl szövege → **Commit changes**.
5. Fent az **Actions** fül → az „APK fordítás” futás kb. 5–8 perc. Zöld pipa = kész.
6. A repository főoldalán jobb oldalt **Releases → „Szelvényezés – legfrissebb”** → `szelveny-gps.apk`.
   Ezt a linket nyisd meg a telefonon, töltsd le, és telepítsd
   (első alkalommal engedélyezni kell az „ismeretlen forrásból” telepítést a böngészőnek).

Minden további módosítás (pl. új `www/index.html`) feltöltése után magától új APK készül, és a telepítés
felülírja a régit (a betöltött XML megmarad).

## 3D modellek (IFC)
A `www/models/` mappában vannak az IFC-ből átalakított, tömörített modellek (`.szm`):
M100 pálya (Civil 3D, rétegenként, NIF tételkódokkal), B1, B2, B4, B5 híd és B3 műtárgy (Revit).
Az eredeti kb. 660 MB IFC-ből 11 MB lett. A pályamodell geometriája változatlan, a hidaké 2 cm-es rácsra van egyszerűsítve.
A modellek EOV-ban és Balti magasságban vannak, így pontosan illeszkednek a szelvényezéshez.

- **3D gomb**: 3D nézet. A tű a GPS-pozíciód a modell felületén. A kártyán az „Alattad” sor mutatja, melyik elem van alattad,
  és mekkora ott a tervezett szint.
- Kezelés: egy ujjal forgatás, két ujjal nagyítás, mozgatás és döntés. Egy koppintás egy elemre megnyitja az adatlapot
  (tételkód, mennyiség, réteg, szelvény), dupla koppintás ráközelít.
- **Rétegek**: modellek és rétegek ki- és bekapcsolása. Ami ki van kapcsolva, azt a telefonnak nem kell kirajzolnia.
- A térképen szaggatott vonal jelzi a modellek körvonalát. Koppintásra megnyílik a modell 3D-ben.

### Új vagy frissített IFC
```
python3 tools/convert.py UJ.ifc www/models/UJ.szm --cell 0.02 --name "B6 híd"
```
(Python 3 + numpy kell hozzá. A `--cell 0.001` azt jelenti, hogy nincs egyszerűsítés, ez a pályamodellekhez való.)
A parancs a `www/models/index.json` fájlt is frissíti. Egy `.szm` fájlt az appban is meg lehet nyitni: Rétegek → „Modell betöltése (.szm)…”.

## Tudnivalók
- GPS: a telefon saját vevője, tipikusan 3–5 m pontosság. EOV átszámítás: HD72 7 paraméteres, kb. 1 m.
- Az adatok, a 3D modellek és maga a program net nélkül is működnek, csak a térkép háttérképeihez és a forgalmi adatokhoz kell net.
- A 3D nézethez WebGL2 kell. Ezt 2018 utáni Android-telefonok szinte mind tudják.
- A képernyő ébren marad, amíg az app előtérben van.
- Teszt mód: GPS helyett a térképre koppintva adhatsz meg pozíciót.
- Az aláíró kulcs (`ci/debug.keystore`) csak saját/csapaton belüli telepítésre való, Play Áruházba nem.

## Forgalom a közelben (10 / 20 / 30 km)
Az alsó **Forgalom** gombbal a pozíciód (vagy Teszt módban a kijelölt pont) körüli járművek jelennek meg élőben,
szaggatott körrel jelölt 10 / 20 / 30 km-es sugárban. Koppints egy járműre a részletekért
(távolság, sebesség, irány, repülőnél magasság), vagy az alsó számlálóra a távolság szerinti listáért.

| Típus | Forrás | Kulcs |
|---|---|---|
| Repülő | ADS-B: adsb.lol → airplanes.live → OpenSky | nem kell |
| Vonat, Volán busz | MÁV-csoport EMMA élő járműpozíciók | nem kell |
| Budapesti busz, troli, villamos, metró, HÉV, hajó | BKK FUTÁR | ingyenes, opendata.bkk.hu |
| Hajó (Duna, Balaton) | AIS – aisstream.io | ingyenes, aisstream.io |

A kulcsokat a Menü → „Forgalom a közelben” részben lehet megadni; ott látszik az egyes források állapota is.
A lekérések az app natív HTTP-jén mennek (`CapacitorHttp`), így a böngészős CORS-korlát nem akadályozza őket.
