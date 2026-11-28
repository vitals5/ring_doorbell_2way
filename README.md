# Ring Doorbell Two-Way Audio (`ring_doorbell_2way`)

Custom-Integration für **Home Assistant Core 2026.11+**, die Live-Video und **natives bidirektionales Zwei-Wege-Audio (`Two-Way Audio`)** für Ring Doorbells (und optional kompatible Ring-Kameras) über Home Assistants eingebaute WebRTC-Kamera-Schnittstelle bereitstellt — **ohne eigene Lovelace-Karte** und **ohne erneuten Ring-Login / 2FA**.

---

## Funktionsweise & Architektur

* **Wiederverwendung der bestehenden Ring-Session:** Dockt direkt an `runtime_data` (`RingData`) der offiziellen Home Assistant `ring`-Integration an. Es werden keine separaten Zugangsdaten gespeichert.
* **Native HA 2026.11 Two-Way-Audio-Integration:** Jede erkannte Ring Doorbell erhält eine `CameraEntity` mit `CameraEntityFeature.STREAM` und `CameraEntityCapabilities(two_way_audio=True)`. Dadurch blendet der native Home-Assistant-Live-Player unter HTTPS den integrierten Mikrofon-Button ein.
* **Direktes WebRTC-Signaling & SDP-Normalisierung:** Verwaltet `RingWebRtcStream`-Sessions sauber pro `session_id`, beendet veraltete/hängende Streams vor dem Aufbau einer neuen Session, schützt vor dem `python-ring-doorbell`-Self-Await-Deadlock beim serverseitigen Schließen und normalisiert Multi-Section-SDP-Antworten (`m=audio` + `m=video`) strikt nach RFC 3264.
* **Konfliktfreie Snapshots:** Während ein Live-WebRTC-Stream aktiv ist, liefert `async_camera_image` das gecachte Standbild zurück, statt mit einer parallelen Ring-Sitzung zu kollidieren.

---

## Voraussetzungen

1. **Home Assistant Core 2026.11 oder neuer** (erforderlich für `CameraEntityCapabilities(two_way_audio=True)` und das Labs-Feature).
2. **Offizielle `ring`-Integration eingerichtet und aktiv** (*Einstellungen → Geräte & Dienste → Ring*).
3. **Home Assistant Labs „Two-way audio“ aktivieren:**
   * Navigiere zu **Einstellungen → System → Labs** und aktiviere **Two-way audio** (`camera.two_way_audio`).
4. **HTTPS im Browser / in der Companion App:**
   * Browser blockieren den Mikrofonzugriff (`navigator.mediaDevices.getUserMedia`) auf unverschlüsselten `http://`-Seiten (außer `localhost`). Rufe Home Assistant zwingend über **HTTPS** auf (z. B. Nabu Casa, Reverse Proxy mit gültigem TLS-Zertifikat).

---

## Installation

### Option 1: HACS (empfohlen)

1. Öffne **HACS → Integrationen → Menü (⋮) → Benutzerdefinierte Repositories**.
2. Füge die Repository-URL als Typ **Integration** hinzu.
3. Suche nach **Ring Doorbell Two-Way Audio**, installiere die Integration und starte Home Assistant neu.

### Option 2: Manuelle Installation

1. Kopiere das Verzeichnis `custom_components/ring_doorbell_2way` in das Verzeichnis `<config>/custom_components/ring_doorbell_2way` deiner Home-Assistant-Instanz.
2. Starte Home Assistant vollständig neu.

---

## Einrichtung & Konfiguration

1. Gehe zu **Einstellungen → Geräte & Dienste → Integration hinzufügen**.
2. Suche nach **Ring Doorbell Two-Way Audio** (`ring_doorbell_2way`).
3. Falls noch keine offizielle `ring`-Integration eingerichtet ist, bricht der Flow mit einem klaren Hinweis ab.
4. Bestätige das verknüpfte Ring-Konto. Optional kannst du **Auch Ring-Kameras einbinden** (`include_cameras`) aktivieren, um neben Doorbells auch Stick Up / Floodlight / Spotlight / Indoor Cams einzubinden.
5. Diese Option lässt sich jederzeit nachträglich unter **Konfigurieren** (Options Flow) ändern; die Integration lädt sich danach automatisch neu.

---

## Diagnose & Troubleshooting

### Debug-Logging aktivieren

Füge in deiner `configuration.yaml` folgenden Abschnitt hinzu und starte Home Assistant neu (oder rufe `logger.set_level` über die Entwicklerwerkzeuge auf):

```yaml
logger:
  default: info
  logs:
    custom_components.ring_doorbell_2way: debug
    ring_doorbell.webrtcstream: debug
```

### SDP-Aushandlung & `a=sendrecv` im Log prüfen

Beim Öffnen eines Live-Streams mit aktiviertem Mikrofon protokolliert `custom_components.ring_doorbell_2way` sowohl die kompakte Media-Zusammenfassung als auch die vollständigen SDP-Payloads:

1. **Browser-Offer prüfen:** Suche nach:
   * `WebRTC offer received for ...: audio(mid=0, dir=sendrecv, codecs=opus/48000/2,...); video(...)`
   * Achte darauf, dass im `m=audio`-Abschnitt **`dir=sendrecv`** (`a=sendrecv`) steht und ein Ring-kompatibler Audio-Codec (**`opus`**, **`PCMU`** oder **`PCMA`**) angeboten wird. Steht dort `dir=recvonly`, hat der Browser keinen aktiven Mikrofon-Uplink mitgeschickt (z. B. Mikrofon noch nicht aktiviert oder fehlende Berechtigung).
2. **Ring-Answer prüfen:** Suche nach:
   * `Raw Ring SDP answer for ...: ...`
   * Prüfe im `Full raw answer SDP`, welche Richtung (`a=sendrecv`, `a=sendonly`, `a=recvonly`) und welchen Codec Ring für `m=audio` zurückliefert.
   * Wenn Ring auf ein `a=sendrecv`-Audio-Offer nur `a=sendonly` oder `a=inactive` antwortet, protokolliert die Integration eine eindeutige Warnung (`SDP negotiation (...): Ring answered m=audio ... with direction=... instead of sendrecv`), inklusive der angebotenen und akzeptierten Codecs — ohne das Answer-SDP künstlich zu verfälschen.
   * Korrigiert das Log `SDP normalization (...): m=video (...): rewrote a=sendrecv -> a=sendonly for recvonly offer`, greift der integrierte RFC-3264-Workaround für den Multi-Section-Bug in `python-ring-doorbell`.

### Häufige Probleme

* **Kein Mikrofon-Button im Home-Assistant-Player sichtbar:**
  * Prüfe, ob Home Assistant über **HTTPS** geöffnet ist.
  * Prüfe unter **Einstellungen → System → Labs**, ob **Two-way audio** aktiviert ist.
  * Stelle sicher, dass du die Kamera-Entität von `ring_doorbell_2way` (Suffix *Zwei-Wege-Audio* / *Two-Way Audio*) und nicht die ältere `last_recording`-Entität öffnest.
* **Video startet nicht oder friert nach vorherigem Stream ein:**
  * Ring-Doorbells erlauben nur eine begrenzte Anzahl gleichzeitiger Live-Sessions. Die Integration schließt vorhandene Sessions desselben Geräts vor dem Start einer neuen automatisch. Prüfe im Debug-Log auf `Ring closed WebRTC session` oder Timeouts (`ring_timeout`).
* **Authentifizierungsfehler (`authentication_failed`):**
  * Die Integration stößt automatisch den Reauth-Flow deiner offiziellen `ring`-Integration an. Melde dich dort neu an; danach stehen auch alle `ring_doorbell_2way`-Kameras wieder bereit.
