# Gezielter Vorlagenabgleich für Odoo 18

Verglichen am 28.11.2026:

- Kundenbasis: `7bd6546f497bdbc0986edf577f340befec224853`.
- `odoo-platform-iac-template`: `a7c5c99c210a8ea731c7f2483f918c92b61c7f42`.
- Modulvorlage: `a11cf65c29558de1e57340bf3747ef1f18032847`.

Der Dateivergleich ohne Git-, Runtime- und generierte Verzeichnisse ergibt
146 neue, 67 geänderte und 33 entfallene Dateien. README zählt dabei als geändert.
Die neuere Vorlage hat eine deutlich erweiterte Plattform-CLI, zusätzliche
Provider, Registry-/Imageabläufe, lokale Entwicklung und STG-Abnahmehilfen.
Eine vollständige Übernahme wäre eine Plattformmigration und kein kleiner Sync.

## Entscheidung

Die bestehende Hetzner-/Cloudflare-/HCP-Struktur bleibt erhalten. Es werden nur
die für das Kundenprojekt nötigen, separat geprüften Mechanismen übernommen:

1. Die unprivilegierte Odoo-UID/GID aus dem gepinnten Image ermitteln. Ein fester
   Benutzer `101:101` ist nicht für jedes offizielle Image richtig. Verzeichnisse,
   Konfiguration, ACL und Compose verwenden dieselbe ermittelte Identität.
2. `AIX_DEPLOYMENT_ENV` explizit an Odoo übergeben. Das Branding-Addon verwendet
   diese Variable zur Mailisolation; der PRD-Betrieb darf nicht implizit als DEV
   behandelt werden.
3. DEV/STG erhalten einen gepinnten Mailpit-Sink in einem internen Netz. SMTP
   wird nicht am Host veröffentlicht; die Oberfläche bindet nur an Loopback.
   PRD erhält keinen DEV-Sink und benötigt einen explizit konfigurierten Versand.

Die vorhandenen Release-/Backup-Gates werden dadurch nicht ersetzt. Keine
zusätzlichen Cloudprovider, Loadbalancer oder HA-Komponenten werden übernommen.
Die neue Vorlage bleibt eine Quelle für gezielte weitere Übernahmen.

## Anschließende Arbeit

Ein lokaler Pilot benötigt keinen Cloud-State und wird isoliert von produktiven
Secrets gestartet. Die Addon-Lieferung muss die vollständige SHA aus dem privaten
Modulrepo prüfen und DB-/Filestore-Upgrades kontrolliert ausführen. Die neuere
Vorlage besitzt dafür Mechanismen, ist aber intern noch auf `develop` verdrahtet;
ein Kopieren ohne Anpassung wäre mit den geforderten Versionslinien unvereinbar.

Das ursprüngliche IaC-Repo enthält Beispiel-Domains und noch keine verifizierte
Kundenkonfiguration. Betreiberwerte werden nicht geraten. Hier wurden keine
Cloudressourcen provisioniert oder produktiven Daten migriert.

## Prüfung der gezielten Übernahme

86 lokale Tests bestanden (84 vorhandene sowie zwei Prüfungen für die tatsächlich
gerenderte Mail-/Stage-Isolation). Ansible-Rendering, Bash-Syntax, Docker-Compose-
Schema einschließlich Observability-Varianten, YAML-Lint und Ansible-Lint mit
Profil production bestanden. Für das Offline-Rendering wird eine synthetische
UID/GID 1000:1001 gesetzt; im Deployment wird die Identität aus dem Image ermittelt.
Kein VM-Deployment, SMTP-Echtversand oder echter Cloud-Restore ausgeführt.

Der bisherige Odoo-Digest ist ein einzelnes OCI-Manifest; der neuere Vorlagen-
Digest `0bd79cf07f59105c5697667c2241b86447e99c6adb036200df0e4e295785bdf3`
ist ein am 28.11.2026 geprüftes offizielles OCI-Indexmanifest mit amd64 und arm64.
Die Umstellung des tatsächlich verwendeten Runtime-Digests wird separat am
lokalen Pilot geprüft; diese Änderung ersetzt nicht stillschweigend das bisherige
Deployment-Image.

Die erste vollständige Linux-CI fand fehlende plattformspezifische `h1`-Hashes
in den vorhandenen Provider-Lockdateien. `terraform providers lock` hat für die
unveränderten Versionen Linux amd64 und macOS arm64 anhand signierter
Herstellerpakete ergänzt. Alle bisherigen Hashes und Versionspins bleiben
erhalten; die Prüfsummenprüfung bleibt aktiv. Die drei Umgebungen verwenden
identische Providerconstraints und erhalten dieselbe ergänzte Lockdatei.
