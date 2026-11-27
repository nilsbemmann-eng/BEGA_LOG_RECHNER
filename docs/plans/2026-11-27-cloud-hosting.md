# Plan: Alle Projekte aus der Cloud erreichbar machen

> Stand 2026-11-27. Ziel: Jede Anwendung läuft dauerhaft online und ist per
> HTTPS-URL im Browser erreichbar, mit Login, Datenbank und Backups.

## Bestandsaufnahme

| Repo | Stack | Heute | Was zum Hosting fehlt |
|---|---|---|---|
| `BEGA_LOG_RECHNER` | FastAPI + Postgres + Next.js, `docker-compose.yml` vorhanden | lokal per Compose | Prod-Compose, Secrets, Domain/HTTPS, CORS, Backups, Admin anlegen |
| `studio-planer` | Hono (Node 22) + SQLite (`data/planer.db`) + React/Vite | lokal per `start.bat`, bindet nur `127.0.0.1:4310` | Dockerfile, Host/Port per ENV, **Login fehlt komplett**, Dateiscan liest lokale Ordner |
| `cutprep` | Vite-PWA, rein clientseitig | **schon online** über GitHub Pages | nichts, höchstens eigene Domain |
| `Frachtpreisrechner-BEGA-Logistik-` | leer | – | nichts; Vorschlag: archivieren (Vorgänger von `BEGA_LOG_RECHNER`) |
| `SecondBrain` (privat) | **nicht gesichtet** | ? | Zugriff wurde in dieser Session abgelehnt, deshalb noch zu prüfen |
| `trader` (privat) | **nicht gesichtet** | ? | Zugriff wurde in dieser Session abgelehnt, deshalb noch zu prüfen |

## Zielarchitektur (Empfehlung)

Ein kleiner VPS in Deutschland (z. B. Hetzner CX22, 2 vCPU / 4 GB, ca. 5 €/Monat, DSGVO-freundlich),
darauf Docker Compose und **Caddy** als Reverse-Proxy mit automatischem HTTPS (Let's Encrypt).
Jede App bekommt eine Subdomain:

```text
            Internet (443)
                 │
              Caddy  ── automatische Zertifikate
     ┌───────────┼──────────────┐
fracht.<domain>  planer.<domain>   (weitere Apps)
     │              │
 frontend:3000   studio-planer:4310
     │ /api         │ SQLite-Volume
 backend:8000
     │
 postgres (nur intern, kein offener Port)
```

`cutprep` bleibt auf GitHub Pages. Optional bekommt es per CNAME eine eigene Subdomain.

Gründe: ein Server für alle Apps, niedrige Kosten, Compose-Dateien gibt es teils schon,
und ein Plattformwechsel (Render/Fly/Railway) bleibt später möglich, weil alles in Containern läuft.

**Alternative für rein interne Tools:** Tailscale statt öffentlicher Subdomain.
Dann ist die App nur auf euren eigenen Geräten erreichbar, und eine eigene Login-Logik ist dafür nicht nötig.
Für `studio-planer` ist das der schnellste sichere Weg (siehe Entscheidung E3).

## Offene Entscheidungen (vor Phase 1 klären)

- **E1 Domain:** Welche Domain bzw. Subdomains? Bei einem Registrar oder DNS bei Hetzner/Cloudflare.
- **E2 Hoster:** Ist ein VPS bei Hetzner okay, oder lieber ein PaaS ohne Serverpflege (Render/Railway, ca. 20–40 €/Monat für alles)?
- **E3 studio-planer-Zugang:** Öffentlich mit Login (Caddy `basic_auth`, ein Benutzer) oder nur über Tailscale?
- **E4 studio-planer-Dateiscan:** „Projektordner/Dateien diese Woche“ liest lokale Windows-Pfade. Auf einem Server gibt es die nicht.
  Optionen: Funktion in der Cloud ausblenden, Ordner per Sync (z. B. Nextcloud/OneDrive-Mount) bereitstellen oder Planer weiter lokal betreiben.
- **E5 SecondBrain/trader:** Zugriff auf beide Repos freigeben, damit sie in den Plan aufgenommen werden können.
  Bei `trader` vorher klären, ob Broker-API-Keys oder Echtgeld im Spiel sind. Dann gehört es auf keinen öffentlich erreichbaren Server ohne zusätzliche Absicherung.

---

## Phase 0 – Vorbereitung (einmalig, ca. 1 h)

### Task 0.1: Server anlegen
1. Hetzner Cloud: Projekt anlegen, Server mit Ubuntu 24.04, Standort Falkenstein/Nürnberg, eigenen SSH-Key hinterlegen.
2. Firewall: nur 22 (SSH), 80 und 443 eingehend erlauben.
3. Einloggen und Grundsetup:
   ```bash
   adduser deploy && usermod -aG sudo deploy
   apt update && apt -y upgrade && apt -y install unattended-upgrades fail2ban
   curl -fsSL https://get.docker.com | sh && usermod -aG docker deploy
   ```
4. In `/etc/ssh/sshd_config` `PasswordAuthentication no` und `PermitRootLogin no` setzen, danach `systemctl restart ssh`.

**Fertig, wenn:** `ssh deploy@<ip> docker run --rm hello-world` funktioniert.

### Task 0.2: DNS
A-Records `fracht.<domain>` und `planer.<domain>` auf die Server-IP setzen.
**Fertig, wenn:** `dig +short fracht.<domain>` die IP liefert.

### Task 0.3: Infra-Repo anlegen
Ein neues privates Repo `infra` mit dem gemeinsamen Proxy:

```text
infra/
  caddy/Caddyfile
  caddy/docker-compose.yml
  README.md        # wie man deployt, wo Backups liegen
```

`caddy/docker-compose.yml`:
```yaml
services:
  caddy:
    image: caddy:2
    restart: unless-stopped
    ports: ["80:80", "443:443"]
    volumes:
      - ./Caddyfile:/etc/caddy/Caddyfile:ro
      - caddy-data:/data
      - caddy-config:/config
    networks: [web]
networks:
  web:
    name: web
volumes:
  caddy-data:
  caddy-config:
```

`caddy/Caddyfile`:
```caddyfile
fracht.<domain> {
    reverse_proxy bega-frontend:3000
}

planer.<domain> {
    basic_auth {
        nils <bcrypt-hash aus: docker run --rm caddy:2 caddy hash-password>
    }
    reverse_proxy studio-planer:4310
}
```

**Fertig, wenn:** `docker compose up -d` im Ordner `caddy/` läuft. Die Subdomains liefern bis Phase 1/2 einen 502, das ist erwartet.

---

## Phase 1 – BEGA Frachtpreisrechner (`BEGA_LOG_RECHNER`)

### Task 1.1: Produktions-Compose `docker-compose.prod.yml`
Neue Datei neben der bestehenden Dev-Compose. Unterschiede: keine offenen Ports für DB und Backend,
`restart: unless-stopped`, Anbindung an das externe Netzwerk `web`, Passwörter aus `.env`.

```yaml
services:
  db:
    image: postgres:16-alpine
    restart: unless-stopped
    environment:
      POSTGRES_USER: bega
      POSTGRES_PASSWORD: ${POSTGRES_PASSWORD:?}
      POSTGRES_DB: bega_frachtpreis
    volumes: [postgres-data:/var/lib/postgresql/data]
    healthcheck:
      test: ["CMD-SHELL", "pg_isready -U bega -d bega_frachtpreis"]
      interval: 5s
      retries: 10

  backend:
    build: ./backend
    restart: unless-stopped
    env_file: ./backend/.env.prod
    environment:
      DATABASE_URL: postgresql+psycopg2://bega:${POSTGRES_PASSWORD}@db:5432/bega_frachtpreis
    command: sh -c "alembic upgrade head && uvicorn app.main:app --host 0.0.0.0 --port 8000 --proxy-headers"
    depends_on: { db: { condition: service_healthy } }
    volumes: [backend-storage:/app/local_storage]

  frontend:
    container_name: bega-frontend
    build:
      context: ./frontend
      args:
        NEXT_PUBLIC_API_BASE_URL: https://fracht.<domain>
        BACKEND_INTERNAL_URL: http://backend:8000
    restart: unless-stopped
    depends_on: [backend]
    networks: [default, web]

networks:
  web: { external: true }
volumes:
  postgres-data:
  backend-storage:
```

Der Browser spricht nur mit dem Frontend. `/api/*` wird über den bestehenden Rewrite in
`frontend/next.config.js` serverseitig an das Backend weitergereicht, das Backend braucht deshalb keine öffentliche Route.

### Task 1.2: Prod-Secrets `backend/.env.prod` (nur auf dem Server, nie committen)
Vorlage ist `backend/.env.example`. Diese Werte zwingend neu setzen:

| Variable | Wert |
|---|---|
| `ENVIRONMENT` | `production` |
| `JWT_SECRET_KEY` | `python -c "import secrets;print(secrets.token_urlsafe(48))"` |
| `CREDENTIAL_ENCRYPTION_KEY` | `python -c "from cryptography.fernet import Fernet;print(Fernet.generate_key().decode())"` |
| `CORS_ALLOWED_ORIGINS` | `https://fracht.<domain>` |
| `NOMINATIM_USER_AGENT` | echte Kontaktadresse (Pflicht laut Nominatim-Nutzungsrichtlinie) |
| `MAILBOX_*`, `ANTHROPIC_API_KEY` | echte Zugangsdaten, falls IMAP-Abruf oder Vision-OCR genutzt wird |

Zusätzlich in `.env` neben der Compose-Datei: `POSTGRES_PASSWORD=<zufällig>`.
`.env.prod` in `.gitignore` aufnehmen.

### Task 1.3: Start-Check gegen Default-Secrets
In `backend/app/config.py` (oder beim App-Start in `app/main.py`) abbrechen, wenn
`environment == "production"` ist und `jwt_secret_key == "CHANGE_ME_IN_ENV"` oder `credential_encryption_key` fehlt.
Test dafür in `backend/tests/` ergänzen. **Fertig, wenn:** `pytest` grün ist.

### Task 1.4: Deploy und ersten Admin anlegen
```bash
git clone <repo> /srv/bega && cd /srv/bega
docker compose -f docker-compose.prod.yml up -d --build
docker compose -f docker-compose.prod.yml exec backend python scripts/create_admin.py
```
**Fertig, wenn:** `https://fracht.<domain>` die Login-Seite mit gültigem Zertifikat zeigt, der Admin-Login klappt und eine Testprüfung durchläuft.

### Task 1.5: Backups
Nächtlicher Cronjob auf dem Server:
```bash
docker compose -f /srv/bega/docker-compose.prod.yml exec -T db pg_dump -U bega bega_frachtpreis | gzip > /srv/backups/bega-$(date +%F).sql.gz
```
Dazu das Volume `backend-storage` (Dokumente) per `restic` in eine Hetzner Storage Box sichern, Aufbewahrung 30 Tage.
**Fertig, wenn:** eine Wiederherstellung auf einer leeren Test-DB einmal geklappt hat.

---

## Phase 2 – Studio-Planer (`studio-planer`)

### Task 2.1: Host, Port und Datenpfad per ENV
- `server/index.ts:16`: `const PORT = Number(process.env.PORT ?? 4310)`
- `server/index.ts:191`: `hostname: process.env.HOST ?? '127.0.0.1'` (lokal bleibt alles wie bisher)
- `server/db.ts:6`: `const dir = process.env.DATA_DIR ?? join(import.meta.dirname, '..', 'data')`
- Den Browser-Start (`--open`, `exec`) nur ausführen, wenn das Flag gesetzt ist. Das ist heute schon so, prüfen.

**Fertig, wenn:** `start.bat` lokal unverändert funktioniert.

### Task 2.2: Dockerfile
```dockerfile
FROM node:22-alpine
WORKDIR /app
COPY package*.json ./
RUN npm ci
COPY . .
RUN npm run build
ENV HOST=0.0.0.0 PORT=4310 DATA_DIR=/data NODE_ENV=production
VOLUME /data
EXPOSE 4310
CMD ["npx", "tsx", "server/index.ts"]
```
Dazu `docker-compose.prod.yml` mit `container_name: studio-planer`, dem Volume `planer-data:/data` und dem Netzwerk `web` (extern).
Hinweis: `node:sqlite` braucht Node 22.5 oder neuer, das ist im Image gegeben.

### Task 2.3: Zugang absichern (je nach Entscheidung E3)
- **Variante A (Standard):** `basic_auth` im Caddyfile (siehe Task 0.3). Damit ist ohne Codeänderung alles hinter einem Login.
- **Variante B:** kein öffentlicher DNS-Eintrag, stattdessen Tailscale auf dem Server und App nur über die Tailnet-IP erreichbar.

### Task 2.4: Dateiscan (je nach Entscheidung E4)
Wenn `DATA_DIR` gesetzt ist und der Projektpfad nicht existiert, liefert `/api/files` eine leere Liste mit Hinweis statt eines Fehlers.
In den Einstellungen bekommt das Pfad-Feld den Hinweis „Auf dem Server nicht verfügbar“.

### Task 2.5: Daten umziehen
Die lokale `data/planer.db` per `scp` in das Volume kopieren (`docker cp planer.db studio-planer:/data/`), danach den Container neu starten.
Backup wie in Task 1.5, über `sqlite3 /data/planer.db ".backup ..."`.

**Fertig, wenn:** `https://planer.<domain>` nach dem Login das Dashboard mit den echten Daten zeigt und der Outlook-ICS-Import läuft.

---

## Phase 3 – Rest

- **cutprep:** nichts zu tun, die App ist live. Optional: CNAME `cutprep.<domain>` und `public/CNAME` einrichten.
- **Frachtpreisrechner-BEGA-Logistik-:** leeres Repo auf GitHub archivieren.
- **SecondBrain / trader:** nach Freigabe (E5) sichten und nach demselben Muster einordnen: statisch auf Pages, als Container hinter Caddy oder nur über Tailscale.

## Phase 4 – Automatisches Deployment (optional, nach dem ersten erfolgreichen Deploy)

GitHub-Actions-Workflow je Repo, ausgelöst bei Push auf `main`: Tests ausführen, dann per SSH auf den Server
`git pull && docker compose -f docker-compose.prod.yml up -d --build`.
Die nötigen Secrets (`DEPLOY_HOST` und `DEPLOY_SSH_KEY` mit einem eigenen, nur dafür angelegten Key) liegen in den GitHub-Repo-Secrets.
Uptime-Monitoring über einen kostenlosen Check (z. B. UptimeRobot) auf beide Subdomains.

## Reihenfolge und Aufwand (Schätzung)

| Phase | Aufwand |
|---|---|
| 0 Server, DNS, Caddy | 1–2 h |
| 1 BEGA | 3–4 h inkl. Backup-Test |
| 2 Studio-Planer | 2–3 h |
| 3 Rest | abhängig von SecondBrain/trader |
| 4 CI-Deploy | 1–2 h je Repo |
