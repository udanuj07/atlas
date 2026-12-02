# Deploying Atlas to AWS (Free Tier)

Architecture: **one EC2 instance** (t2.micro or t3.micro) runs `docker compose` with three containers:
nginx + built React app (port 80) → Flask/gunicorn → PostgreSQL (with a persistent Docker volume).

This is the cheapest path that is still a real deployment. For a more "production" story, see
*Upgrades* at the bottom (RDS, HTTPS).

## 1. Push the code to GitHub
```bash
cd atlas
git init && git add . && git commit -m "Atlas v1"
git branch -M main
git remote add origin https://github.com/<you>/atlas.git
git push -u origin main
```

## 2. Launch the EC2 instance (AWS Console)
1. EC2 → **Launch instance** → name `atlas`.
2. AMI: **Amazon Linux 2023**. Type: **t2.micro / t3.micro** (free-tier eligible).
3. Key pair: create one and download the `.pem`.
4. Security group inbound rules:
   - SSH (22) from **My IP** only
   - HTTP (80) from Anywhere
   - (Add HTTPS 443 if you do the HTTPS upgrade)
5. Storage: 20 GB gp3 is fine. Launch.

## 3. Install and start
```bash
ssh -i atlas.pem ec2-user@<EC2_PUBLIC_IP>
export REPO_URL=https://github.com/<you>/atlas.git
curl -O https://raw.githubusercontent.com/<you>/atlas/main/deploy/ec2-setup.sh
bash ec2-setup.sh
```
The script installs Docker, adds swap (1 GB RAM is tight for the image build), generates
secrets in `.env`, and runs `docker compose up -d --build`.

Open `http://<EC2_PUBLIC_IP>/` - that's your live URL.

## 4. Enable live AI (optional)
```bash
cd ~/atlas && nano .env        # set ANTHROPIC_API_KEY=...
sudo docker compose up -d      # restart picks up the change
```
Without a key the app still works using the offline planner (the UI labels which one answered).

## 4b. Password-reset email and HTTPS settings (optional)
- Without `SMTP_HOST` in `.env`, reset links are printed in the backend log: `sudo docker compose logs backend | grep "reset link"`.
  For real email, set `SMTP_HOST/PORT/USER/PASSWORD/MAIL_FROM` (Amazon SES SMTP or any provider) and `APP_URL=http://<your-ip-or-domain>`.
- After enabling HTTPS, set `COOKIE_SECURE=true` and `APP_URL=https://yourdomain`.

## 5. Updating
```bash
cd ~/atlas && git pull && sudo docker compose up -d --build
```

## Live updates behind nginx
Already configured: `frontend/nginx.conf` has a dedicated `location` for `/api/projects/<id>/stream` with buffering off and a 1 h read timeout.
If you put another proxy or load balancer in front (ALB, CloudFront), disable response buffering for that path and raise its idle timeout above 15 s
(the server sends a keepalive every 15 s).

## Verify
```bash
curl http://<EC2_PUBLIC_IP>/api/health      # {"database":"up","status":"ok"}
sudo docker compose logs -f backend
```

## Upgrades (talk-track for interviews)
- **HTTPS**: point a domain at an Elastic IP, open port 443, then run `DOMAIN=yourdomain docker compose -f docker-compose.yml -f deploy/docker-compose.https.yml up -d --build` (Caddy fetches certificates automatically). Set `CORS_ORIGINS=https://yourdomain`.
- **RDS**: create a db.t3.micro PostgreSQL instance (free tier), remove the `db` service, set `DATABASE_URL` to the RDS endpoint, allow port 5432 from the EC2 security group only.
- **Migrations**: Flask-Migrate is wired up (`flask db init/migrate/upgrade`); the app currently uses `create_all()` for first boot.
- **CI/CD**: `ci.yml` runs tests and the frontend build on every push; `deploy.yml` is a one-click SSH deploy (add `EC2_HOST` and `EC2_SSH_KEY` secrets).

## Cost / safety notes
- Free Tier covers 750 h/month of t2/t3.micro for the first 12 months of an account. Set a **billing alarm** (Billing → Budgets) before you start.
- **Stop or terminate** the instance when you no longer need the demo.
- Never commit `.env`; keep SSH locked to your IP.
