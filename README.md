<p align="center"><img src="docs/bilder/honeycad_logo_breit.png" alt="HoneyCAD" width="460"></p>

<p align="center"><b>Einfaches 3D-CAD für den 3D-Druck – offline und kostenlos.</b><br>
Simple 3D CAD for 3D printing – offline and free.</p>

<p align="center"><a href="#deutsch">Deutsch</a> · <a href="#english">English</a></p>

![HoneyCAD: Editor im Design Honigglas](docs/bilder/editor.png)

## Deutsch

HoneyCAD ist ein 3D-Programm für Windows, mit dem du Teile für den 3D-Drucker baust: Formen auf die Arbeitsplatte ziehen,
Löcher setzen, gruppieren, exportieren. Es läuft komplett auf deinem Rechner, ohne Konto, und funktioniert auch ohne Internet.

**Auf Wunsch baut eine KI mit.** HoneyCAD hat eine eingebaute MCP-Schnittstelle, über die KI-Programme wie Claude oder Cursor direkt
in deinem offenen Projekt arbeiten können: Du beschreibst, was du brauchst, die KI setzt Formen ein, nutzt die Generatoren, misst
nach und sieht sich das Ergebnis selbst an. Du schaust dabei zu und machst jederzeit von Hand weiter. Ab Werk ist die Schnittstelle
aus, und HoneyCAD kann alles auch ohne KI. → [Mehr dazu](#mit-ki-bauen-mcp)

### Aus einem Bild wird ein 3D-Modell
Der **SVG-Generator** macht aus einem Bild mit wenigen Farben ein mehrfarbiges 3D-Modell: Bild öffnen, fertig ist der Vorschlag.
Er erkennt die Farben, zeichnet saubere Umrisse und baut für jede Farbe ein eigenes, benanntes Teil.

![Vom Bild über die Farbflächen zum 3D-Modell](docs/bilder/svg_schritte.png)

- Farben zusammenführen, umfärben oder weglassen, Hintergrund automatisch entfernen
- Größe, Dicke und Grundplatte einstellen, Aussparungen für Magnete setzen
- Toleranz zwischen den Teilen, um sie einzeln zu drucken und zusammenzustecken
- Ergebnis direkt ins Projekt übernehmen oder als SVG speichern

![Der SVG-Generator](docs/bilder/svg_generator.png)

**Jede Farbe ist ein eigenes Teil.** Du kannst alles zusammen mehrfarbig drucken oder die Farben einzeln drucken und zusammenstecken.
Mit einer Grundplatte unter dem Umriss bleiben auch lose Teile wie Augen und Mund an ihrem Platz, und die bunten Teile steckst du
einfach hinein:

<p align="center"><img src="docs/bilder/svg_stecken.webp" alt="Die bunten Teile der Biene werden nacheinander in den dunklen Umriss mit Grundplatte gesteckt" width="680"></p>

1. Im SVG-Generator **Toleranz zwischen den Teilen** und **Grundplatte hinzufügen** einschalten, die Platte in der Farbe des Umrisses.
2. **Ins Projekt übernehmen**, dann **Trennen**: Jede Farbe ist jetzt ein eigenes Objekt.
3. Grundplatte und Umriss zusammen markieren und **Gruppieren**. Beides ist jetzt ein einziges Teil.

Und so sieht sie gedruckt aus: Umriss und Grundplatte aus schwarzem PETG, die Flächen aus goldenem PLA, Rot und Weiß mit Acrylfarbe angemalt.
Danach wurden die Teile in den Umriss geklebt. Sie passen, weil die Toleranz schon im Modell steckt.

<p align="center"><img src="docs/bilder/biene_gedruckt.jpg" alt="Die gedruckte Biene, aus einzelnen Teilen zusammengesetzt" width="560"></p>

**Kein Mehrfarbdrucker? Kein Problem.** Drucke in Schwarz und Weiß und male den Rest an. Das geht auch mit einem einfachen Drucker
ohne automatischen Filamentwechsler (z. B. ohne AMS) und etwas Acrylfarbe:

1. Grundplatte und Toleranz zwischen den Teilen einschalten, dann das Modell ins Projekt übernehmen.
2. Die farbigen Flächen 1 mm höher machen als die Umrisse.
3. Unten alles schwarz drucken, nur den letzten Millimeter weiß – dafür reicht **ein einziger Filamentwechsel**.
4. Die weißen Flächen anmalen. Sie stehen hervor und haben ringsum eine Fuge, so lässt sich die Farbe sauber auftragen.

HoneyCAD schreibt dir dazu eine **Mal-Anleitung als PDF** mit der passenden Stiftnummer für jede Fläche, auf Wunsch auch eine kleine
Farbplatte zum Ausprobieren:

![Schwarz-weiß gedruckte Biene mit erhöhten Flächen, daneben die Mal-Anleitung](docs/bilder/svg_malen.png)

### Teile, die zusammenpassen: die Toleranz
Gedruckte Teile brauchen etwas Spiel, sonst klemmen sie. In HoneyCAD musst du dafür nichts umrechnen:

- **An jedem Objekt:** Wert in 0.01-mm-Schritten eintragen, dann mit **+** oder **−** größer oder kleiner machen. Das wirkt rundum
  auf jede Fläche, auch bei Text, Figuren und Gruppen. Einzelne Richtungen kannst du sperren, etwa damit die Höhe gleich bleibt, und
  **Zurücksetzen** nimmt alles wieder genau zurück.
- **Im SVG-Generator:** ein Haken genügt, und alle Teile bekommen ringsum dieselbe Fuge. Aussparungen für Magnete haben ihr eigenes Spiel.
- **Bei Schrauben:** HoneyCAD merkt sich den Wert, der zu deinem Drucker passt.

### Über 100 Generatoren: Maße eintragen statt zeichnen
Ein Generator baut dir ein fertiges Teil aus wenigen Zahlen. Regler ziehen oder Grundform wählen, und die Vorschau zeigt sofort
das Ergebnis. Du kannst die Werte später jederzeit wieder ändern.

<p align="center"><img src="docs/bilder/vase_generator.webp" alt="Vasen-Generator: Regler und Grundformen ändern die Vase in der Vorschau" width="760"></p>

![Generatoren: Planetengetriebe, Schraube, Feder, Scharnier, Vase, Haken, Rührbesen, Kettengeflecht und QR-Code](docs/bilder/generatoren.png)

| Gruppe | Was es gibt |
|---|---|
| **Schrauben** | Schrauben und Muttern mit Gewinde, Loch-Schrauben, Schraubdome |
| **Zahnräder** | Stirn- und Schrägzahnräder, Planetengetriebe, Schnecke mit Schneckenrad, Kegelräder, Schraubenräder, Zahnstange, Hirth-Verzahnung |
| **Zahnriemen** | Zahnriemen und passende Riemenscheiben |
| **Federn** | Druck-, Zug-, Kegel-, Schenkel-, Spiral-, Blatt-, Wellen-, Mäander- und Planarfedern |
| **Scharniere** | mit Kegeln oder Stift, Klavierband, Reibungs-, Aushebe-, Clip-, Rast-, 360°- und Filmscharnier |
| **Steckverbinder** | Rastbolzen, Rasthaken, Doppelclip, Steckschnalle für Gurtband, Tannenbaumclip und Spreizniet wie im Auto, Gehäusestecker, Druckknopf, Bajonettverschluss, Schwalbenschwanz, T-Profil und Puzzle-Verbinder; das Fenster zeigt, ob die Arme das Einrasten aushalten |
| **Vasen** | 12 Grundformen von der Amphore bis zur Schale |
| **Haken** | 14 Arten, zum Beispiel Wand-, Garderoben-, Magnet-, Lochwand- und Klemmhaken |
| **Rührwerkzeuge** | Rührbesen für die Bohrmaschine: Bügel oder volle Blätter, gerade oder verdreht, Bogen oder flacher Boden für kleine Becher, auf Wunsch geteilt mit Steckern und Ring |
| **Kettengeflecht** | 5 bewegliche Muster in einem Stück gedruckt: HoneyCAD-Gewebe, Dreieck-Gewebe, Bogenwaben, Drachenschuppen und Ringe |
| **Rohradapter** | verbindet Rohre und Schläuche mit verschiedenen Maßen: innen oder außen sitzend, Stelle der Verjüngung einstellbar, mit Anschlag und auf Wunsch gebogen |
| **Würfel** | normale Spielwürfel mit Augen oder Zahlen und Rollenspiel-Würfel von W4 bis W30, einzeln oder als Satz, druckbar ohne Stützen; auf Wunsch gezinkt für Zaubertricks |
| **Sonstiges** | QR-Codes, Ventilkappen, Text-Schilder, Blindenschrift (siehe unten) |

### Blindenschrift: Schilder zum Fühlen selbst drucken
Text eintippen, und HoneyCAD setzt ihn in **Blindenschrift (Braille)** um. Heraus kommt ein Schild mit runden, erhabenen Punkten
für deinen 3D-Drucker, zum Beispiel für Türen, Schalter, Dosen, Gewürze oder den Briefkasten.

<p align="center"><img src="docs/bilder/blindenschrift.webp" alt="Im Blindenschrift-Generator wird Text getippt, daneben entsteht das Schild mit den Punkten" width="800"></p>

- **Sieben Sprachen:** Deutsch, Englisch (UEB), Französisch, Spanisch, Italienisch, Niederländisch und Portugiesisch, jede mit ihren eigenen
  Regeln für Zahlen, Großbuchstaben, Akzente und Satzzeichen
- **Passende Maße:** Punktgröße und Abstände für Schilder oder wie auf Papier, dazu eigene Werte
- **Zweifarbig möglich:** helle Platte, dunkle Punkte
- Zeichen, die sich nicht umsetzen lassen, meldet HoneyCAD, statt sie still wegzulassen

**Gut zu wissen:** Der Generator schreibt jeden Buchstaben aus und nutzt keine Kurzschrift. Für Schilder in den USA (ADA) ist Kurzschrift
vorgeschrieben, dafür reicht er also nicht. Die Umsetzung haben wir mit den Regelwerken und Beispielen verglichen, aber noch hat sie niemand
geprüft, der Braille liest. Lass wichtige Schilder deshalb vorher prüfen.

**Du liest Braille oder arbeitest mit blinden Menschen?** Deine Erfahrung hilft uns sehr: Schreib uns in den
[Issues](https://github.com/HoneyCAD/HoneyCAD/issues), was gut ist, was fehlt und was falsch ist.

### Formen in Bewegung
<table>
<tr>
<td width="50%"><img src="docs/bilder/deformer.webp" alt="Eine Kugel wird durch eine dicke Wand geschoben und beult sie aus"></td>
<td width="50%"><img src="docs/bilder/roehre_biegen.webp" alt="Eine kurze grüne Röhre wird verlängert, gebogen, weiter verlängert und in die andere Richtung gebogen"></td>
</tr>
<tr>
<td valign="top"><b>Deformer</b><br>Schiebe ein Objekt in ein anderes, und es gibt nach. Hier drückt eine Kugel eine Beule in eine dicke Wand. Du siehst die Verformung schon beim Schieben.</td>
<td valign="top"><b>Biegemodus</b><br>Röhren, Zylinder und Quader am Pfeil länger ziehen, an einer beliebigen Stelle biegen, weiterziehen und in eine andere Richtung biegen.</td>
</tr>
<tr>
<td width="50%"><img src="docs/bilder/verdrehen.webp" alt="Ein Quader wird in sich verdreht"></td>
<td width="50%"><img src="docs/bilder/kanten_runden.webp" alt="Kanten eines Quaders werden nacheinander angeklickt und gerundet"></td>
</tr>
<tr>
<td valign="top"><b>Verdrehen</b><br>Dieselben Formen lassen sich auch in sich verdrehen, zum Beispiel für gedrehte Säulen und Griffe.</td>
<td valign="top"><b>Kanten runden</b><br>Kante anklicken, fertig. Zusammenhängende Kanten rundet HoneyCAD auf Wunsch in einem Zug mit.</td>
</tr>
</table>

### Duplikation: vervielfältigen und erweitern
Mit der Taste **O** erscheinen Pfeile, Ringe und ein Drehpunkt am gewählten Teil:
- **Pfeil ziehen:** Kopien in einer Reihe, sauber Kante an Kante. Aus der Reihe wird mit dem nächsten Pfeil ein ganzes Feld.
- **Ring ziehen:** Kopien im Kreis um den Drehpunkt. Liegt er an der Spitze eines Herzens, entsteht ein Kleeblatt.
- **Shift gedrückt halten:** Das Teil wird nicht kopiert, sondern in einem Stück erweitert. So wird aus einem kurzen Profil eine lange
  Schiene und aus einer schmalen Scheibe eine ganze Schale.

<p align="center"><img src="docs/bilder/duplikation.webp" alt="Ein Stern wird zur Reihe und zum Feld, ein Herz zum Kleeblatt; mit Shift wird ein kurzes Profil zur Schiene und eine schmale Scheibe zur Schale" width="800"></p>

Stückzahl, Lücke, Winkel und Länge kannst du danach noch als Zahl eintippen.

### Aushöhlen und Deckel drauf
Aus einem Körper wird mit wenigen Klicks eine Dose: Kanten runden, Wandstärke und offene Seite wählen, Deckel machen. Im Schnitt siehst
du vorher, wie alles ineinandergreift. Zum Drucken liegt der Deckel fertig gewendet neben der Dose.

<p align="center"><img src="docs/bilder/dose_deckel.webp" alt="Ein honiggelber Quader wird gerundet, ausgehöhlt und bekommt einen passenden Deckel" width="560"></p>

Es gibt acht Deckelarten: eingesteckt, übergestülpt, beidseitig, flach, aufgeschraubt, eingeschraubt, Bajonett und eingeschoben.

### Gussformen bauen
<table>
<tr>
<td width="50%"><img src="docs/bilder/gussform_positiv.webp" alt="Gussform für ein Herz: Vorschau, Schnitt und die zwei Hälften auf der Arbeitsplatte"></td>
<td width="50%"><img src="docs/bilder/gussform_negativ.webp" alt="Negative Gussform für einen Herz-Pokal: Vorschau, Schnitt und alle Teile auf der Arbeitsplatte"></td>
</tr>
<tr>
<td valign="top"><b>Positive Form</b><br>Zwei Hälften mit dem Abdruck deiner Figur und passenden Steckern. Du gießt direkt hinein.</td>
<td valign="top"><b>Negative Form</b><br>Für eine Silikonform: Die Figur steht auf ihrem Sockel in der Form, das Silikon (hier blau) füllt den Raum rundherum.</td>
</tr>
</table>

**Flache Gussform (Hochrelief):** Eine oder mehrere 3D-Figuren bekommen eine flache Rückseite und werden in eine offene Wanne gesteckt. Silikon
darüber gießen, abziehen, und du hast eine Form für Gips, Wachs oder Schokolade mit allen Feinheiten der Figur.

### Relief aus Bild
<p align="center"><img src="docs/bilder/relief_aus_bild.webp" alt="Aus dem Bild der Biene wird ein Relief: Vorlage, fertiger Guss, positive Gussform und Silikonform" width="640"></p>

Aus einem Foto oder PNG **(1)** wird ein Relief, bei dem die Figur räumlich heraussteht **(2)**. Du gießt es direkt in der gedruckten Form
**(3)** oder machst dir damit zuerst eine biegsame Form aus Silikon **(4)**. Eine KI schätzt die Tiefe auf deinem PC: Dein Bild wird
nirgends hochgeladen, und eine Grafikkarte brauchst du dafür nicht.

Vorschau und Schnitt zeigen die Form, bevor du sie baust. Danach liegen alle Teile druckfertig auf der Arbeitsplatte.

### Was HoneyCAD sonst noch kann
- **Formen und Löcher:** Quader, Zylinder, Kugel, Text und viele mehr verbinden, abziehen, ausrichten und spiegeln. Maße
  lassen sich direkt am Objekt anklicken und eintippen.
- **Werkzeuge:** Kanten fasen, Zerschneider mit Passstiften, Stempel und Lineal.
- **Import:** STL, OBJ, GLB (auf Wunsch mit Farben) und SVG. **Export:** STL, OBJ und 3MF – in Bambu Studio bleiben die Teile
  einer Gruppe einzeln wählbar, mehrfarbige Körper behalten ihre Farben. Mehrere Teile speichert HoneyCAD auf Wunsch jedes in eine eigene Datei.
- **Große Modelle:** Figuren mit Millionen Dreiecken lassen sich flüssig drehen, lochen und verformen. Eine Figur mit 2.5 Millionen
  Dreiecken braucht gut 1 GB Arbeitsspeicher. Dabei hilft „Biti-Bee“, unsere eigene kleine Rechensprache.

### Add-ons: von Anfang an dabei und leicht erweiterbar
Sieben eigene Add-ons sind schon eingeschaltet:

- **Lithophane:** Bilder, die erst im Gegenlicht erscheinen, in Weiß oder farbig: als Platte, Lampe, Mond oder Lichtkasten, mit Licht-Vorschau
- **Colorierer:** bemalt 3D-Modelle für den Mehrfarbdruck, mit Pinsel, Lasso und einem Füllwerkzeug, das Kanten erkennt
- **Objekt separieren:** zerlegt Figuren in Kopf, Arme, Beine und mehr. Die Naht läuft genau in der Falte, Zapfen und Loch kommen von selbst dazu
- **CYMK Mischer** (experimentell): mischt viele Farben aus nur vier oder fünf Filamenten
- **Wandlöcher:** Lochmuster durch die Wände, zum Beispiel Waben, Tropfen oder Voronoi
- **Aufnahme:** nimmt das HoneyCAD-Fenster als Video auf, auf Wunsch als Ausschnitt in 16:9, 9:16, 4:3 und weiteren Formaten, der mit der Maus mitfährt
- **Bilder importieren:** ein Bild als Vorlage zum Nachbauen

Mit **Lithophane** wird aus einem Foto ein leuchtendes Bild: Kachel wählen, Bild laden, fertig. Die Vorschau zeigt, wie es mit Licht etwa aussieht. Den Fuß, den Deckel mit Platz für die Lichtquelle und die Aussparung für das Kabel baut HoneyCAD gleich mit.

<p align="center"><img src="docs/bilder/lithophane.webp" alt="Vier Lithophane in der Licht-Vorschau: farbiges Bild, farbige Lampe, Mondlampe und Herz" width="800"></p>

So malst du im **Colorierer** eine Figur an: Farbe wählen und Flächen mit einem Klick füllen. Das Werkzeug „Höhe“ zieht einen Streifen mit einem Klick ganz um die Figur herum. Mit gedrückter rechter Maustaste drehst du sie und malst auf jeder Seite weiter, das Gesicht kommt mit dem Pinsel dazu.

<p align="center"><img src="docs/bilder/biene_malen.webp" alt="Die graue HoneyCAD-Biene wird im Colorierer angemalt: Streifen ringsum, dabei von allen Seiten gedreht" width="800"></p>

Mit **Objekt separieren** zerlegst du eine Figur in Teile, die sich einzeln drucken und wieder zusammenstecken lassen: Kopf oder Arm anklicken, „Trennen“, fertig. „Automatisch trennen“ nimmt alle sinnvollen Stellen auf einmal. Steht die Figur auf einem Sockel, bleiben die Beine daran und der Körper lässt sich abnehmen; so erreichen die Stützen auch den Bauch. Beim Ausrichten zeigen dünne Spitzen nach oben, damit sie beim Druck nicht abbrechen, und das Gesicht bleibt frei von Stützen. Ist es irgendwo zu eng für einen Verbinder, schlägt HoneyCAD eine passende Größe vor. Mit „Naht“ ziehst du die Trennlinie selbst, und der „Magische Pinsel“ löst kleine Details wie Augen, Embleme oder Schnallen heraus, damit du sie in einer anderen Farbe drucken kannst. Auch die Fenster einer Lampe gehen so heraus, und auf Wunsch wird die Figur innen hohl, damit ein Licht hineinpasst. „Teile ausrichten“ dreht danach alles für den Druck: Die Verbindungsstellen zeigen zur Platte, und ins Gesicht kommt nie eine Stütze.

<p align="center"><img src="docs/bilder/biene_trennen.webp" alt="Die HoneyCAD-Biene wird in Kopf, Körper, Arme und Flügel getrennt, für den Druck ausgerichtet und auf die Platte gelegt" width="800"></p>

**Eigene Add-ons** schreibst du in Python: ein Ordner mit zwei Dateien genügt. Sie lassen sich im Add-On Manager ohne Neustart ein- und
ausschalten und neu laden, und wenn eines einen Fehler hat, läuft HoneyCAD weiter. Add-ons, die nur die dokumentierte Schnittstelle
nutzen, dürfen unter einer beliebigen Lizenz stehen. Fremde Add-ons sind zuerst aus: Schalte nur ein, was du kennst.
→ [Anleitung](AddOn/00_TUT_GER.txt)

### Mit KI bauen (MCP)
Beschreibe, was du brauchst, und eine KI baut es direkt in HoneyCAD, zum Beispiel: „Bau mir einen Wandhaken mit zwei Schraublöchern.“
Danach arbeitest du wie gewohnt selbst weiter.

- **47 Werkzeuge** für die KI: Formen und Generatoren einfügen, verschieben, vervielfältigen, ausrichten, gruppieren, Kanten runden, aushöhlen,
  messen, die Ansicht ansehen, speichern und exportieren. Add-ons können eigene Werkzeuge ergänzen.
- **Schnell eingerichtet:** Knopf **MCP** oben rechts, dann den fertigen Befehl für dein Programm kopieren (Claude Code, Claude Desktop,
  Cursor, VS Code).
- **Sicher:** ab Werk aus, nur auf deinem Rechner erreichbar und mit Schlüssel geschützt, auf Wunsch nur zum Lesen. Die KI kommt nur an
  Dateien im Ordner `Modelle`. Was du ihr schreibst und was sie dabei aus HoneyCAD liest, geht an den Anbieter deines KI-Programms.

### Richte es dir ein, wie du magst
Drei Designs stehen zur Wahl: **Honigglas**, **Hell** und **Dunkel**. Du wechselst jederzeit mit einem Klick.

<p align="center"><img src="docs/bilder/designs.webp" alt="HoneyCAD wechselt durch die Designs Honigglas, Hell und Dunkel" width="800"></p>

<table>
<tr>
<td width="50%"><img src="docs/bilder/biene_tausch.webp" alt="Biene und Ansichtswürfel tauschen die Plätze und werden größer und kleiner"></td>
<td width="50%"><img src="docs/bilder/icon_groesse.webp" alt="Schieberegler ändert die Größe der Icons rechts in der Ansicht"></td>
</tr>
<tr>
<td valign="top"><b>Biene und Würfel tauschen</b><br>Die Biene darf nach oben und der Ansichtswürfel nach unten, oder umgekehrt. Beide lassen sich größer und kleiner stellen, und die Biene kannst du auch ganz ausschalten.</td>
<td valign="top"><b>Icon-Größe anpassen</b><br>Ein Schieberegler macht die Icons auf der 3D-Ansicht größer oder kleiner. Du siehst das Ergebnis sofort.</td>
</tr>
</table>

Das alles findest du im Menü **Optionen**. Dort stellst du auch die Größe von Menüs und Schrift ein (**UI-Größe**). Die Oberfläche gibt
es auf Deutsch und Englisch.

![HoneyCAD: Startmenü](docs/bilder/startmenue.png)

### Herunterladen und starten
1. Unter [Releases](https://github.com/HoneyCAD/HoneyCAD/releases) die Datei `HoneyCAD-…-win64.zip` herunterladen.
2. Entpacken, zum Beispiel nach `D:\HoneyCAD`. Eine Installation ist nicht nötig.
3. `HoneyCAD.exe` starten. Die EXE ist nicht signiert, deshalb kann Windows SmartScreen beim ersten Start warnen.
4. Neue Versionen holst du direkt im Programm: im Startmenü auf **Update …** klicken. Projekte, Einstellungen, eigene Profile und Add-ons
   bleiben erhalten. Beim Start sieht HoneyCAD bei GitHub nach, ob es eine neuere Version gibt, und die Biene sagt dir Bescheid. Dabei
   schickt HoneyCAD keine Angaben über dich oder deine Projekte mit; GitHub sieht nur die Anfrage und deine IP-Adresse, wie bei jedem Seitenaufruf.
   Geladen wird erst, wenn du es willst. Abschalten kannst du das auf der Karte der Biene und unter **Optionen**.
5. Fehlt einmal eine Programmdatei, findet und ersetzt sie der Knopf **Dateien prüfen** im selben Fenster. Startet HoneyCAD deswegen gar
   nicht mehr, bietet es die Reparatur von selbst an.

Was im ZIP steckt, siehst du oben in der Dateiliste: Es ist der fertige Programmordner. Auch **Code → Download ZIP** funktioniert.

### Systemanforderungen
- Windows 10 oder 11, 64 Bit (erprobt auf Windows 10)
- Grafik mit OpenGL 3.3, auch im Prozessor eingebaut; ohne sie zeichnet HoneyCAD langsamer
- 8 GB Arbeitsspeicher, empfohlen 16 GB; rund 600 MB Speicherplatz
- Bildschirm ab 1920 × 1080

### Mehr erfahren
- [Änderungen je Version](ChangeLog_DE.txt)
- [Eigene Add-ons schreiben](AddOn/00_TUT_GER.txt)

### Kontakt
Fragen, Fehler und Ideen: [Issues](https://github.com/HoneyCAD/HoneyCAD/issues) (kostenloses GitHub-Konto nötig)

### Lizenz
Copyright (C) 2026 Die HoneyCAD-Autoren (The HoneyCAD Authors).
HoneyCAD ist freie Software: du kannst es unter den Bedingungen der GNU General Public License, Version 3 oder (nach deiner Wahl)
jeder späteren Version, weitergeben und verändern – Text in [`LICENSE`](LICENSE). Dazu kommt eine Ausnahme für Add-ons ([`ADDON-EXCEPTION.md`](ADDON-EXCEPTION.md)):
Add-ons, die HoneyCAD nur über die dokumentierte Add-on-Schnittstelle nutzen, dürfen unter einer beliebigen Lizenz stehen.
Der Quelltext: Die Python-Dateien liegen lesbar im Programmordner (`_internal/hc` und `AddOn`), der Rust-Teil und die Skripte zum Bauen
liegen bei jeder Version unter [Releases](https://github.com/HoneyCAD/HoneyCAD/releases) als `HoneyCAD-…-quelltext.zip`.
HoneyCAD wird OHNE JEDE GEWÄHRLEISTUNG verbreitet. Mitgelieferte fremde Bibliotheken und Schriften stehen unter ihren eigenen
Lizenzen ([`THIRD_PARTY_LICENSES.md`](THIRD_PARTY_LICENSES.md)). HoneyCAD nutzt Open CASCADE Technology (OCCT).

### Vorbilder und Dank
HoneyCAD ist ein eigenständiges Projekt. Bei einigen Werkzeugen haben wir uns die Bedienung und Arbeitsweise anderer Programme
angesehen und mit eigenem Code umgesetzt; fremder Programmcode wurde nicht übernommen. Danke an die Entwicklerinnen und Entwickler von:
- **Tinkercad** (Autodesk): Arbeiten mit Grundkörpern und Löchern, Lineal, Ausrichten, Spiegeln, Drehringe, Rundung in Schritten.
- **layerling** ([github.com/henmedia/layerling](https://github.com/henmedia/layerling), AGPL-3.0): Ansichtswürfel, Andocken,
  Verlauf, Aushöhlen und Deckel (Deckelarten und gängige Gewindemaße nach diesem Vorbild), Text-Schild, Verjüngung und Gefälle,
  Oberflächen, Einstellungen von Scharnieren, QR-Code und Hirth-Verzahnung.
- **Blender** (Blender Foundation): topologische Kantenabrundung nach dem Prinzip des Bevel-Werkzeugs, Zerschneiden, Aufbau der
  Add-on-Verwaltung.
- **Moldboxer**: Aufbau der negativen Gussform (Mittelstück, Dichtleisten, Füllstück, großer Einguss, Fließkanäle) und die Idee der flachen Gussform.
- **HueForge**: Farbmischen über die Lichtdurchlässigkeit (TD) dünner Filamentschichten im Add-on CYMK Mischer.
- **keeeal**, Modell „NASA Fabric Hexagons“ (Lizenz [CC BY](https://creativecommons.org/licenses/by/4.0/)): Bügel und Pfosten im
  Muster „HoneyCAD-Gewebe“ sind danach gebaut. Geändert haben wir die Mitte (Stern statt Ring), die Rohrdicke und die Maße.

HoneyCAD ist mit keinem dieser Programme oder ihren Herstellern verbunden und wird von ihnen weder unterstützt noch geprüft.

### Marken
Genannte Produkt- und Firmennamen (z. B. Bambu Lab, Bambu Studio, Prusa, Creality, Elegoo, Anycubic, OrcaSlicer, Claude, Cursor,
Windows sowie die oben unter „Vorbilder und Dank“ genannten) sind Marken ihrer jeweiligen Inhaber. HoneyCAD nennt sie nur, um zu
beschreiben, womit es zusammenarbeitet (z. B. 3MF-Export für Bambu Studio, Druckerliste, Anbindung von KI-Programmen) oder wem es
Ideen verdankt. „QR Code“ ist eine eingetragene Marke von DENSO WAVE INCORPORATED.

### Hinweis zum Kettengeflecht
In den USA gibt es ein Patent auf bestimmte gedruckte Gewebe aus verketteten Gliedern (US 11,077,655 B2). Wer solche Gewebe dort
gewerblich herstellen oder verkaufen will, sollte das vorher selbst prüfen.

---

## English

HoneyCAD is a 3D program for Windows for building parts for your 3D printer: drag shapes onto the work plane, add holes, group,
export. It runs entirely on your computer, needs no account and also works offline.

**An AI can build along with you if you like.** HoneyCAD has a built-in MCP interface that lets AI programs such as Claude or Cursor
work directly in your open project: you describe what you need, and the AI adds shapes, uses the generators, takes measurements and
looks at the result itself. You watch it happen and can carry on by hand at any time. The interface is off by default, and HoneyCAD
does everything without AI too. → [Read more](#build-with-ai-mcp)

### Turn a picture into a 3D model
The **SVG Generator** turns a picture with a few colours into a multi-colour 3D model: open the picture and you get a first result.
It detects the colours, draws clean outlines and builds a separate, named part for each colour.

![From picture to colour areas to 3D model](docs/bilder/svg_schritte.png)

- merge, recolour or leave out colours, remove the background automatically
- set size, thickness and base plate, add recesses for magnets
- tolerance between the parts, so you can print them separately and fit them together
- add the result to your project or save it as an SVG

**Every colour is its own part.** Print everything together in several colours, or print the colours one by one and fit them together.
With a base plate under the outline, loose parts such as the eyes and mouth stay in place too, and you simply push the coloured parts
in:

<p align="center"><img src="docs/bilder/svg_stecken.webp" alt="The coloured parts of the bee are pushed one after another into the dark outline with its base plate" width="680"></p>

1. In the SVG Generator, turn on **Tolerance between the parts** and **Add base plate**, and give the plate the colour of the outline.
2. Click **Add to project**, then **Ungroup**: every colour is now its own object.
3. Select the base plate and the outline together and click **Group**. The two are now a single part.

And this is the printed bee: outline and base plate in black PETG, the areas in gold PLA, red and white painted with acrylic paint. The parts
were then glued into the outline. They fit because the tolerance is already part of the model.

<p align="center"><img src="docs/bilder/biene_gedruckt.jpg" alt="The printed bee, put together from separate parts" width="560"></p>

**No multi-colour printer? No problem.** Print in black and white and paint the rest. A simple printer without an automatic filament
changer (e.g. without an AMS) and some acrylic paint are enough:

1. Turn on the base plate and the tolerance between the parts, then add the model to your project.
2. Make the coloured areas 1 mm higher than the outlines.
3. Print everything black at the bottom and only the last millimetre white – **a single filament change** is enough.
4. Paint the white areas. They stand out and have a gap all around, so the paint is easy to apply cleanly.

HoneyCAD writes a **painting guide as a PDF** with the matching pen number for every area, and a small colour plate for test strokes if
you like:

![Bee printed in black and white with raised areas, next to the painting guide](docs/bilder/svg_malen.png)

### Parts that fit together: the tolerance
Printed parts need a little play, otherwise they jam. In HoneyCAD you don't have to calculate anything for that:

- **On every object:** enter a value in steps of 0.01 mm, then make the object larger or smaller with **+** or **−**. This works all
  around on every face, including text, figures and groups. You can block single directions, for example to keep the height, and
  **Reset** takes everything back exactly.
- **In the SVG Generator:** tick one box and all parts get the same gap all around. Recesses for magnets have their own play.
- **For screws:** HoneyCAD remembers the value that suits your printer.

### More than 100 generators: enter dimensions instead of drawing
A generator builds a finished part from a few numbers. Drag a slider or pick a basic shape and the preview shows the result at
once. You can change the values again at any time.

<p align="center"><img src="docs/bilder/vase_generator.webp" alt="Vase generator: sliders and basic shapes change the vase in the preview" width="760"></p>

![Generators: planetary gear, screw, spring, hinge, vase, hook, mixing whisk, chain mail and QR code](docs/bilder/generatoren.png)

| Group | What you get |
|---|---|
| **Screws** | threaded screws and nuts, hole screws, screw bosses |
| **Gears** | spur and helical gears, planetary gears, worm and worm wheel, bevel gears, crossed helical gears, rack, Hirth coupling |
| **Timing belts** | belts and matching pulleys |
| **Springs** | compression, extension, conical, torsion, spiral, leaf, wave, serpentine and planar springs |
| **Hinges** | with cones or pin, piano hinge, friction, lift-off, clip, detent, 360° and living hinges |
| **Connectors** | snap pin, snap hook, double clip, side-release buckle for straps, fir tree clip and push rivet as used in cars, connector housing, snap button, bayonet lock, dovetail, T-profile and puzzle connector; the window shows whether the arms survive snapping in |
| **Vases** | 12 basic shapes from amphora to bowl |
| **Hooks** | 14 kinds, for example wall, coat, magnet, pegboard and clamp hooks |
| **Mixing tools** | mixing whisk for your drill: loops or solid paddles, straight or twisted, curved bottom or flat for small cups, optionally split with pins and a ring |
| **Chain mail** | 5 flexible patterns printed in one piece: HoneyCAD fabric, triangle fabric, arched honeycomb, dragon scales and rings |
| **Pipe adapter** | connects pipes and hoses of different sizes: fits over or inside, movable taper, with a stop and an optional bend |
| **Dice** | ordinary dice with pips or numbers and role-playing dice from D4 to D30, single or as a set, printable without supports; loaded for magic tricks if you like |
| **More** | QR codes, valve caps, text signs, Braille (see below) |

### Braille: print signs you can feel
Type a text and HoneyCAD turns it into **Braille**. You get a sign with round, raised dots for your 3D printer, for example for doors,
switches, boxes, spices or the letterbox.

<p align="center"><img src="docs/bilder/blindenschrift.webp" alt="Text is typed into the Braille generator and the sign with its dots appears next to it" width="800"></p>

- **Seven languages:** German, English (UEB), French, Spanish, Italian, Dutch and Portuguese, each with its own rules for numbers, capitals,
  accents and punctuation
- **Suitable sizes:** dot size and spacing for signs or as on paper, or your own values
- **Two colours if you like:** a light plate with dark dots
- HoneyCAD tells you about characters it cannot convert instead of silently leaving them out

**Good to know:** the generator spells out every letter and does not use contractions. Signs in the USA (ADA) require contracted Braille, so it
is not enough for those. We compared the output with the official rules and examples, but nobody who reads Braille has checked it yet. Please
have important signs checked first.

**Do you read Braille or work with blind people?** Your experience would help us a lot: open an
[issue](https://github.com/HoneyCAD/HoneyCAD/issues) and tell us what works, what is missing and what is wrong.

### Shapes in motion
<table>
<tr>
<td width="50%"><img src="docs/bilder/deformer.webp" alt="A sphere is pushed through a thick wall and makes it bulge"></td>
<td width="50%"><img src="docs/bilder/roehre_biegen.webp" alt="A short green tube is made longer, bent, made longer again and bent the other way"></td>
</tr>
<tr>
<td valign="top"><b>Deformer</b><br>Push one object into another and it gives way. Here a sphere presses a bulge into a thick wall. You see the change while you push.</td>
<td valign="top"><b>Bend mode</b><br>Pull tubes, cylinders and boxes longer by the arrow, bend them anywhere, keep pulling and bend them in another direction.</td>
</tr>
<tr>
<td width="50%"><img src="docs/bilder/verdrehen.webp" alt="A box is twisted"></td>
<td width="50%"><img src="docs/bilder/kanten_runden.webp" alt="The edges of a box are clicked and rounded one after the other"></td>
</tr>
<tr>
<td valign="top"><b>Twist</b><br>The same shapes can also be twisted, for example for spiral columns and handles.</td>
<td valign="top"><b>Round edges</b><br>Click an edge and it is done. If you like, HoneyCAD rounds connected edges in one go.</td>
</tr>
</table>

### Duplication: repeat and extend
Press **O** and arrows, rings and a pivot point appear on the selected part:
- **Pull an arrow:** copies in a row, neatly edge to edge. The next arrow turns the row into a whole field.
- **Pull a ring:** copies in a circle around the pivot point. Place it at the tip of a heart and you get a four-leaf clover.
- **Hold Shift:** the part is not copied but extended in one piece. A short profile becomes a long rail, and a thin slice becomes a
  complete bowl.

<p align="center"><img src="docs/bilder/duplikation.webp" alt="A star becomes a row and then a field, a heart becomes a clover; with Shift a short profile becomes a rail and a thin slice becomes a bowl" width="800"></p>

You can still type in the number of pieces, gap, angle and length afterwards.

### Hollow it out and add a lid
A few clicks turn a body into a box: round the edges, choose the wall thickness and the open side, make a lid. The cut view shows you in
advance how everything fits together. For printing, the lid lies next to the box, already turned over.

<p align="center"><img src="docs/bilder/dose_deckel.webp" alt="A honey-yellow box is rounded, hollowed out and gets a matching lid" width="560"></p>

There are eight kinds of lids: plug-in, slip-over, both, flat, screw-on, screw-in, bayonet and sliding.

### Build casting moulds
<table>
<tr>
<td width="50%"><img src="docs/bilder/gussform_positiv.webp" alt="Casting mould for a heart: preview, cut view and the two halves on the work plane"></td>
<td width="50%"><img src="docs/bilder/gussform_negativ.webp" alt="Negative mould for a heart trophy: preview, cut view and all parts on the work plane"></td>
</tr>
<tr>
<td valign="top"><b>Positive mould</b><br>Two halves with the imprint of your figure and matching pins. You pour straight into it.</td>
<td valign="top"><b>Negative mould</b><br>For a silicone mould: the figure stands on its base inside, and the silicone (blue here) fills the space around it.</td>
</tr>
</table>

**Flat mould (high relief):** one or more 3D figures get a flat back and are plugged into an open tray. Pour silicone over them, peel it off, and
you have a mould for plaster, wax or chocolate with all the details of the figure.

### Relief from image
<p align="center"><img src="docs/bilder/relief_aus_bild.webp" alt="The picture of the bee becomes a relief: original, finished cast, positive mould and silicone mould" width="640"></p>

A photo or PNG **(1)** becomes a relief in which the figure stands out in 3D **(2)**. You cast it straight in the printed mould **(3)**, or use
it to make a flexible silicone mould first **(4)**. An AI estimates the depth on your PC: your image is not uploaded anywhere, and you do not
need a graphics card for it.

The preview and the cut view show the mould before you build it. Afterwards all parts lie on the work plane, ready to print.

### What else HoneyCAD can do
- **Shapes and holes:** combine, subtract, align and mirror boxes, cylinders, spheres, text and many more. Click a dimension on
  the object to type a new value.
- **Tools:** chamfer edges, a cutter with alignment pins, stamps and a ruler.
- **Import:** STL, OBJ, GLB (with colours if you like) and SVG. **Export:** STL, OBJ and 3MF – in Bambu Studio the parts of a
  group stay individually selectable, and multi-coloured bodies keep their colours. Several parts can each be saved to a file of their own.
- **Large models:** figures with millions of triangles can be rotated, drilled and deformed smoothly. A figure with 2.5 million triangles
  needs little more than 1 GB of memory. “Biti-Bee”, our own small computing language, helps with that.

### Add-ons: included from the start and easy to extend
Seven add-ons of our own are already switched on:

- **Lithophanes:** pictures that only appear with light behind them, in white or in colour: as a plate, lamp, moon or light box, with a light preview
- **Colorierer:** paints 3D models for multi-colour printing, with a brush, a lasso and a fill tool that detects edges
- **Split object:** takes figures apart into head, arms, legs and more. The seam runs exactly in the fold, peg and hole are added automatically
- **CYMK Mixer** (experimental): mixes many colours from only four or five filaments
- **Wall holes:** hole patterns through the walls, for example honeycomb, teardrops or Voronoi
- **Recording:** records the HoneyCAD window as a video, if you like as a section in 16:9, 9:16, 4:3 and other formats that moves with the mouse
- **Import pictures:** a picture as a reference for modelling

**Lithophanes** turns a photo into a glowing picture: choose a tile, load a picture, done. The preview shows roughly how it will look with light. HoneyCAD also builds the base, the lid with room for the light source and the opening for the cable.

<p align="center"><img src="docs/bilder/lithophane.webp" alt="Four lithophanes in the light preview: colour picture, colour lamp, moon lamp and heart" width="800"></p>

This is how you paint a figure in the **Colorierer**: choose a colour and fill areas with one click. The “Height” tool puts a stripe all the way around the figure with one click. Hold the right mouse button to turn the figure and keep painting on every side, then add the face with the brush.

<p align="center"><img src="docs/bilder/biene_malen.webp" alt="The grey HoneyCAD bee is painted in the Colorierer: stripes all the way around, turned to every side" width="800"></p>

**Split object** takes a figure apart into pieces that you print one by one and plug back together: click the head or an arm, press “Split”, done. “Split automatically” takes all sensible places at once. If the figure stands on a base, the legs stay on it and the body comes off, so supports can reach the belly too. If there is not enough room for a connector somewhere, HoneyCAD suggests a suitable size. With “Seam” you draw the parting line yourself, and the “Magic brush” takes out small details such as eyes, emblems or buckles, so you can print them in another colour. It also takes out the windows of a lantern, and on request the figure becomes hollow inside so that a light fits in. “Orient parts” then turns everything for printing: the joints face the plate, and no support ever touches the face.

<p align="center"><img src="docs/bilder/biene_trennen.webp" alt="The HoneyCAD bee is split into head, body, arms and wings, oriented for printing and placed on the plate" width="800"></p>

**Write your own add-ons** in Python: one folder with two files is enough. You can switch them on and off and reload them in the Add-On
Manager without a restart, and if one has an error, HoneyCAD keeps running. Add-ons that use only the documented interface may have any
license. Add-ons from others start switched off: only turn on what you know. → [Guide](AddOn/00_TUT_ENG.txt)

### Build with AI (MCP)
Describe what you need and an AI builds it right in HoneyCAD, for example: “Build me a wall hook with two screw holes.” Then carry on
yourself as usual.

- **47 tools** for the AI: add shapes and generators, move, repeat, align, group, round edges, hollow out, measure, look at the view, save and
  export. Add-ons can bring their own tools.
- **Quick to set up:** press the **MCP** button at the top right, then copy the ready-made command for your program (Claude Code, Claude
  Desktop, Cursor, VS Code).
- **Safe:** off by default, reachable only from your computer and protected by a key, read-only if you like. The AI can only reach files
  in the `Modelle` folder. What you write to it and what it reads from HoneyCAD goes to the provider of your AI program.

### Set it up the way you like
There are three designs to choose from: **honey glass**, **light** and **dark**. Switch at any time with one click.

<p align="center"><img src="docs/bilder/designs.webp" alt="HoneyCAD switches through the designs honey glass, light and dark" width="800"></p>

<table>
<tr>
<td width="50%"><img src="docs/bilder/biene_tausch.webp" alt="The bee and the view cube swap places and grow and shrink"></td>
<td width="50%"><img src="docs/bilder/icon_groesse.webp" alt="A slider changes the size of the icons on the right of the view"></td>
</tr>
<tr>
<td valign="top"><b>Swap the bee and the cube</b><br>The bee can move to the top and the view cube to the bottom, or the other way round. Both can be made larger or smaller, and you can switch the bee off completely.</td>
<td valign="top"><b>Adjust the icon size</b><br>A slider makes the icons on the 3D view larger or smaller. You see the result at once.</td>
</tr>
</table>

You will find all of this in the **Options** menu. That is also where you set the size of menus and text (**UI size**). The user interface
comes in English and German.

### Download and start
1. Go to [Releases](https://github.com/HoneyCAD/HoneyCAD/releases) and download `HoneyCAD-…-win64.zip`.
2. Unpack it, for example to `D:\HoneyCAD`. No installation needed.
3. Start `HoneyCAD.exe`. The EXE is not signed, so Windows SmartScreen may show a warning the first time.
4. Get new versions inside the program: click **Update …** in the start menu. Projects, settings, your own profiles and add-ons are
   kept. At startup HoneyCAD checks GitHub for a newer version, and the bee lets you know. HoneyCAD sends nothing about you or your
   projects; GitHub only sees the request and your IP address, as with any page you open. Nothing is downloaded until you say so. You can turn the
   check off on the bee's card and under **Options**.
5. If a program file ever goes missing, **Check files** in the same window finds and replaces it. If HoneyCAD no longer starts because of
   that, it offers the repair by itself.

The file list at the top shows what is in the ZIP: it is the finished program folder. **Code → Download ZIP** works too.

HoneyCAD starts in German; choose English in the start menu under “Sprache” (language).

### System requirements
Windows 10 or 11, 64-bit (tested on Windows 10) · graphics with OpenGL 3.3, integrated is fine · 8 GB of memory, 16 GB
recommended · about 600 MB of disk space · screen of 1920 × 1080 or larger

### More
[Changes per version](ChangeLog_EN.txt) · [Write your own add-ons](AddOn/00_TUT_ENG.txt)

### Contact
Questions, bugs and ideas: [Issues](https://github.com/HoneyCAD/HoneyCAD/issues) (free GitHub account required)

### License
Copyright (C) 2026 The HoneyCAD Authors. HoneyCAD is free software under the GNU General Public License, version 3 or (at your
option) any later version, see [`LICENSE`](LICENSE). An exception ([`ADDON-EXCEPTION.md`](ADDON-EXCEPTION.md)) allows add-ons that
use only the documented add-on interface to have any license. Source code: the Python files are readable in the program folder
(`_internal/hc` and `AddOn`), the Rust part and the build scripts come with every version under
[Releases](https://github.com/HoneyCAD/HoneyCAD/releases) as `HoneyCAD-…-quelltext.zip`. HoneyCAD comes WITHOUT ANY WARRANTY. Bundled third-party libraries
and fonts keep their own licenses ([`THIRD_PARTY_LICENSES.md`](THIRD_PARTY_LICENSES.md)). HoneyCAD uses Open CASCADE Technology (OCCT).

### Credits and trademarks
HoneyCAD is an independent project. For some tools we looked at how other programs work and wrote our own code; no program code was
copied. Thanks to the developers of **Tinkercad** (Autodesk), **[layerling](https://github.com/henmedia/layerling)**, **Blender**
(Blender Foundation), **Moldboxer** and **HueForge**; the German section lists what each of them inspired. The hoops and posts of the
“HoneyCAD fabric” pattern are based on the model “NASA Fabric Hexagons” by **keeeal**
([CC BY](https://creativecommons.org/licenses/by/4.0/)); we changed the centre (a star instead of a ring), the tube thickness and the
dimensions. HoneyCAD is not affiliated with, supported or reviewed by any of them. Product and company names are trademarks of their
respective owners.
“QR Code” is a registered trademark of DENSO WAVE INCORPORATED.

### Note on chain mail
There is a US patent on certain printed fabrics made of interlinked elements (US 11,077,655 B2). Anyone who wants to make or sell such
fabrics commercially in the USA should check this first.
