# FreshTrack cloud deployment (Docker Compose + Caddy)

This is a deployment guide for a Linux VM with a public IPv4 address. It is not an automatic cloud account deployment.

## Requirements

- A Linux VM (Ubuntu 22.04/24.04 or equivalent) with Docker Engine and the Docker Compose plugin.
- A domain or subdomain whose DNS `A` record points to the VM's public IPv4 address.
- Inbound TCP ports `80` and `443` allowed by the cloud firewall/security group.
- A real SMTP account if notification emails should reach users.

## 1. Copy the project to the VM

Copy the repository to the VM (for example with Git or `scp`) and open the project root, the directory containing `docker-compose.cloud.yml`.

## 2. Configure secrets and domain

```bash
cp .env.cloud.example .env.cloud
```

Edit `.env.cloud` and replace all placeholders. Generate separate strong values for the PostgreSQL password, Django secret key and ML service token; do not reuse your development `.env` values. For example:

```bash
openssl rand -hex 32
python3 -c "import secrets; print(secrets.token_urlsafe(64))"
```

Set `DOMAIN` to the exact DNS name pointing to this VM. Set the SMTP host, port, username, password and sender address to values from your mail provider. Restrict read permissions on `.env.cloud`:

```bash
chmod 600 .env.cloud
```

Do not commit `.env.cloud` to source control.

## 3. Start the production stack

```bash
docker compose -f docker-compose.cloud.yml --env-file .env.cloud config
docker compose -f docker-compose.cloud.yml --env-file .env.cloud up --build -d
```

Caddy obtains and renews HTTPS certificates automatically after DNS resolves to the VM and ports 80/443 are reachable. The PostgreSQL database and ML artifacts use named Docker volumes. The Django service applies migrations and collects static files before starting Gunicorn.

## 4. Create the first administrator

```bash
docker compose -f docker-compose.cloud.yml --env-file .env.cloud exec web python manage.py createsuperuser
```

Then open `https://YOUR_DOMAIN/admin/` or the project's Admin console.

## 5. Verify services

```bash
docker compose -f docker-compose.cloud.yml --env-file .env.cloud ps
docker compose -f docker-compose.cloud.yml --env-file .env.cloud logs --tail=150 web
docker compose -f docker-compose.cloud.yml --env-file .env.cloud logs --tail=150 ml-api
```

The web liveness endpoint is `/healthz/`; the FastAPI service is internal to the Compose network and is not published directly to the internet.

## Operations and security

- Back up the PostgreSQL volume before upgrades and before destructive admin actions.
- Keep Docker, the VM OS, Python dependencies and Caddy updated.
- Use a secret manager or protected environment file; never store credentials in Git.
- Configure SPF/DKIM/DMARC and validate SMTP deliverability before relying on email confirmations.
- Add monitoring, database restore drills, rate limiting and a security review before production use with real personal or operational data.
- The impact factors are assumptions and must be locally validated before external sustainability claims.
- The React dashboards currently load React 18 from unpkg; allow that CDN or replace the CDN runtime with locally managed static assets as part of a hardened deployment.

To stop the production stack without deleting data:

```bash
docker compose -f docker-compose.cloud.yml --env-file .env.cloud down
```

Do not add `-v` unless intentionally deleting persistent database and model volumes.
