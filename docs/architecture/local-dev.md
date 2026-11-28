# Lokaler Odoo-18-Pilot

Task MCP-24. Der Pilot übernimmt das Compose-/Bootstrap-Prinzip der geprüften
IaC-Vorlage, ohne deren gesamtes neues Plattformmodell zu migrieren.
Nur synthetische Entwicklungsdaten verwenden. Keine Cloud-Provisionierung.

## Start und Stop

Python 3.12 oder neuer, Docker Desktop mit Compose sowie Zugriff auf das private
Modulrepository werden benötigt. Dieses auf `18.0` klonen und die benötigte SHA
aus `config/local-dev.lock.json` abrufen. Der Standardpfad ist
`.runtime/multiculturalpass-modules`; alternativ `--modules-dir` bei `init`.

```sh
python3 scripts/local_dev.py init --modules-dir /absolute/path/to/multiculturalpass-modules
python3 scripts/local_dev.py up
python3 scripts/local_dev.py verify
python3 scripts/local_dev.py status
python3 scripts/local_dev.py stop
```

Odoo: <http://127.0.0.1:18069/web/login>.
Mailpit: <http://127.0.0.1:18025>.
Login `admin`; das zufällig erzeugte Passwort liegt ausschließlich lokal in
`.runtime/local-dev/admin-password`. Keine Zugangsdaten in Tickets oder Git.

`up` installiert nur eine neue Datenbank. Danach werden weder Passwort noch
Firmenwerte, Sprachen oder Farben zurückgesetzt. `stop` erhält Datenbank und
Filestore. Es gibt bewusst keinen automatischen Löschbefehl. Ein erneutes `init`
mit verändertem Lock wird abgewiesen; ein anderer Modulstand benötigt einen
bewussten Update-/Migrationslauf mit Backup und funktionaler Prüfung.

Für einen geprüften neuen Addon-Commit derselben Versionslinie die SHA im Lock
ändern, im autorisierten Modulcheckout abrufen und ausdrücklich ausführen:

```sh
python3 scripts/local_dev.py upgrade --modules-dir /absolute/path/to/multiculturalpass-modules
```

Dieser schmale Updatepfad akzeptiert ausschließlich einen anderen Addon-Commit
bei gleichen Images, gleichem Repository und Odoo 18.0. Zusätzliche Addons
erfordern `--install-new-addons`; entfernte Addons werden immer abgewiesen. Er stoppt
die Anwendung, sichert Datenbank plus Filestore mit alter Compose-/Lockdefinition
unter `.runtime/local-dev/backups/`, führt natives `-u` (für neue Addons `-i`)
aus und prüft den Neustart. Explizite Volume-Namen bleiben dabei erhalten, auch
nach einem manuellen Restore.
Ein fehlgeschlagenes Update blockiert automatische Neustarts über eine lokale
Fehlermarkierung. Checkpoint und Fehler vor einem manuellen Eingriff prüfen;
es gibt keine automatische Rückmigration von Daten. Ein isolierter Restore und
Major-Migrationen sind separate Abnahmeschritte, hier nicht pauschal zugesichert.

## Isolation und reproduzierbare Quellen

- Offizielle Odoo-/PostgreSQL-Multiarch-Images und Proxy/Mailpit sind vollständig
  per Digest gepinnt. Die lokalen Imagepins ändern keine PRD-Defaults.
- Nur der Proxy und die Mailpit-Oberfläche publizieren Ports, beide auf Loopback.
  Odoo und PostgreSQL sind ausschließlich auf internen Compose-Netzen erreichbar.
  Odoo besitzt keinen direkten Internetzugang.
- Addons werden per `git archive` aus der vollständigen gepinnten Commit-SHA
  exportiert und read-only eingebunden. Keine Arbeitskopie, kein beweglicher HEAD
  und keine Git-Zugangsdaten im Container.
- PostgreSQL-Superuser und Odoo-Rolle haben getrennte Zufallspasswörter. Odoo
  hat weder Superuser-, Datenbankanlage- noch Rollenverwaltungsrechte.
- `.runtime/local-dev` hat Modus 0700. Explizite Bind-Dateien sind für den
  unprivilegierten Container lesbar; der übergeordnete Ordner schützt den Host.
- `AIX_DEPLOYMENT_ENV=dev` aktiviert den bestehenden nativen SMTP-Schutz.
  Versand ist auf `mailpit:1025` begrenzt. SMTP ist am Host nicht veröffentlicht.
- Dieser Loopback-Pilot nutzt HTTP mit ausschließlich synthetischen Konten.
  Produktive TLS-/Proxyregeln werden dadurch nicht verändert. Keine Netzwerk-
  oder Produktivfreigabe aus diesem Pilot ableiten.

## Umfang und Prüfung

Installiert werden die beiden Branding-Addons sowie die native Projektwebsite
mit ihren Community-Abhängigkeiten für CRM, Shop, eLearning und Survey.
Deutsch ist initial aktiv. Das Projektprofil setzt beim ersten Bootstrap die
bestätigte weiß-lila Gestaltung und das Herzlogo; keine realen Firmendaten.
Das einmalige, explizite Website-Profil setzt EUR, deutsche Navigation und native
Portalregistrierung. Wiederholungen erhalten spätere Betreiberentscheidungen.
Die Website ist unter `/start` erreichbar. Produkte, Lerninhalte und Prüfung
bleiben bis zur fachlichen Freigabe unveröffentlicht beziehungsweise inaktiv.
Zahlungsanbieter, fertige Kursmedien, Fachprozesse und passende OCA-Ergänzungen
folgen in eigenen Tasks.

`tests/test_local_dev.py` prüft Netz-/Porttrennung sowie die Erhaltung vorhandener
Zugangsdaten, das Abweisen stiller Lockwechsel und den Ausschluss von Imagewechseln
aus dem Addon-Updatepfad. `verify` prüft echte HTTP-
Antworten von Odoo und Mailpit; dies ersetzt keinen vollständigen Anwendungstest.
Ausgeführte Installations-, Mail-Sink- und Wiederanlaufprüfungen stehen im Jira-Task.

Nicht blockierende Hinweise des verwendeten Basisstands: fehlende optionale
Courier-PFB-Schrift und reStructuredText-Formatwarnungen bei der Verarbeitung von
Modulbeschreibungen. Diese verhindern Installation und Login nicht; Drucklayout
und Metadatenaufbereitung sind damit nicht abgenommen.
