# HoneyCAD Add-on Exception

**Additional permission under GNU GPL version 3 section 7**

Copyright (C) 2026 The HoneyCAD Authors

HoneyCAD is free software: you can redistribute it and/or modify it under the terms of the GNU General Public
License as published by the Free Software Foundation, either version 3 of the License, or (at your option) any
later version. HoneyCAD is distributed in the hope that it will be useful, but WITHOUT ANY WARRANTY; without even
the implied warranty of MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE. See the GNU General Public License
(file `LICENSE`) for more details.

Linking or combining HoneyCAD with other modules, statically or dynamically, makes a combined work based on
HoneyCAD. Thus, the terms and conditions of the GNU General Public License cover the whole combination.

As an additional permission under section 7 of the GNU General Public License, version 3, the copyright holders
of HoneyCAD give you permission to combine HoneyCAD with independent add-ons, and to convey the resulting
combination, regardless of the license terms of these independent add-ons, provided that

1. each such add-on is an independent module that communicates with HoneyCAD solely through the HoneyCAD Add-on
   Interface defined below, and
2. you comply with the terms of the GNU General Public License for HoneyCAD itself (including providing the
   Corresponding Source of HoneyCAD and of any changes you made to it).

The **HoneyCAD Add-on Interface** consists of

- a) the `api` object that HoneyCAD passes to the `register()` function of an add-on, used through the functions
  and attributes listed in section 6 ("What the api object can do") of the add-on guide `AddOn/00_TUT_ENG.txt`
  (German: `AddOn/00_TUT_GER.txt`), and
- b) the class `hc.scene.Obj`, used only as described in that section, to create new objects that are handed to
  `api.add_object()`.

Using any other part of HoneyCAD – for example through `api.app` or by importing other HoneyCAD modules – is not
covered by this permission.

An independent add-on is an add-on that is not derived from or based on HoneyCAD; in particular, it does not
contain code copied from HoneyCAD. The add-ons distributed together with HoneyCAD (folder `AddOn`) are part of
HoneyCAD and are licensed like HoneyCAD itself.

If you modify HoneyCAD, you may extend this exception to your version, but you are not obligated to do so. If you
do not wish to do so, delete this exception statement from your version. If you modify the HoneyCAD Add-on
Interface, this exception does not apply to your modified version of HoneyCAD, and you must remove this exception
when you distribute your modified version.

This exception is an additional permission under section 7 of the GNU General Public License, version 3
("GPLv3"). It applies only to the parts of HoneyCAD whose copyright is held by The HoneyCAD Authors; third-party
components distributed with HoneyCAD keep their own licenses (see `THIRD_PARTY_LICENSES.md`).

---

## Deutsche Übersetzung (nur zur Information – verbindlich ist der englische Text oben)

**Ausnahme für Add-ons – zusätzliche Erlaubnis nach Abschnitt 7 der GNU GPL Version 3**

HoneyCAD ist freie Software: Du kannst es unter den Bedingungen der GNU General Public License, wie von der Free
Software Foundation veröffentlicht, weitergeben und/oder verändern – entweder gemäß Version 3 der Lizenz oder
(nach deiner Wahl) jeder späteren Version. HoneyCAD wird in der Hoffnung verbreitet, dass es nützlich ist, aber
OHNE JEDE GEWÄHRLEISTUNG – sogar ohne die implizite Gewährleistung der MARKTREIFE oder der EIGNUNG FÜR EINEN
BESTIMMTEN ZWECK. Einzelheiten stehen in der GNU General Public License (Datei `LICENSE`).

Wer HoneyCAD mit anderen Modulen statisch oder dynamisch verbindet, erstellt ein auf HoneyCAD beruhendes
Gesamtwerk; für das ganze Gesamtwerk gelten deshalb die Bedingungen der GNU General Public License.

Als zusätzliche Erlaubnis nach Abschnitt 7 der GNU General Public License, Version 3, erlauben die Rechteinhaber
von HoneyCAD, HoneyCAD mit unabhängigen Add-ons zu verbinden und das Ergebnis weiterzugeben – gleich, unter welcher
Lizenz diese unabhängigen Add-ons stehen –, sofern

1. jedes solche Add-on ein unabhängiges Modul ist, das mit HoneyCAD ausschließlich über die unten beschriebene
   Add-on-Schnittstelle von HoneyCAD zusammenarbeitet, und
2. du für HoneyCAD selbst die Bedingungen der GNU General Public License einhältst (einschließlich des
   vollständigen Quelltexts von HoneyCAD und deiner Änderungen daran).

Die **Add-on-Schnittstelle von HoneyCAD** besteht aus

- a) dem Objekt `api`, das HoneyCAD der Funktion `register()` eines Add-ons übergibt, genutzt über die Funktionen
  und Eigenschaften aus Abschnitt 6 („Was das api-Objekt kann“) der Anleitung `AddOn/00_TUT_GER.txt`
  (englisch: `AddOn/00_TUT_ENG.txt`), und
- b) der Klasse `hc.scene.Obj`, nur so genutzt, wie dort beschrieben, um neue Objekte zu bauen, die an
  `api.add_object()` gehen.

Andere Teile von HoneyCAD zu nutzen – etwa über `api.app` oder indem man andere Module von HoneyCAD importiert –
fällt nicht unter diese Erlaubnis.

Ein unabhängiges Add-on ist eines, das nicht von HoneyCAD abgeleitet ist oder darauf beruht; insbesondere enthält
es keinen aus HoneyCAD kopierten Code. Die mit HoneyCAD mitgelieferten Add-ons (Ordner `AddOn`) gehören zu
HoneyCAD und stehen unter derselben Lizenz wie HoneyCAD.

Wer HoneyCAD verändert, darf diese Ausnahme auf seine Fassung ausdehnen, muss es aber nicht. Wer das nicht möchte,
entfernt diese Ausnahme aus seiner Fassung. Wer die Add-on-Schnittstelle von HoneyCAD verändert, für dessen
veränderte Fassung gilt diese Ausnahme nicht, und er muss sie entfernen, wenn er seine veränderte Fassung weitergibt.

Diese Ausnahme ist eine zusätzliche Erlaubnis nach Abschnitt 7 der GNU General Public License, Version 3. Sie
gilt nur für die Teile von HoneyCAD, deren Rechte bei den HoneyCAD-Autoren liegen; fremde Bestandteile, die mit
HoneyCAD verbreitet werden, behalten ihre eigenen Lizenzen (siehe `THIRD_PARTY_LICENSES.md`).
