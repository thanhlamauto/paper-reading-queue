#!/usr/bin/env bash
# Put Paper Reading Queue online on a Google Cloud VM. Run it in Google Cloud Shell
# (https://shell.cloud.google.com) from the root of this repository:
#
#   bash deploy/gcp/deploy.sh
#
# It creates an e2-medium VM (2 vCPU, 4 GB) in Singapore, installs Docker, starts the website,
# worker, database and HTTPS, and prints the address. Your Gemini key is typed in once, is
# sent only to the VM, and is never written into the repository.
set -euo pipefail

PROJECT="${PROJECT:-$(gcloud config get-value project 2>/dev/null)}"
ZONE="${ZONE:-asia-southeast1-b}"
NAME="${NAME:-paper-queue}"
MACHINE="${MACHINE:-e2-medium}"

if [ -z "$PROJECT" ]; then
  echo "No Google Cloud project selected. Run: gcloud config set project YOUR_PROJECT_ID" >&2
  exit 1
fi
echo "Project: $PROJECT   Zone: $ZONE   VM: $NAME ($MACHINE)"

gcloud services enable compute.googleapis.com --project "$PROJECT"

if ! gcloud compute instances describe "$NAME" --zone "$ZONE" --project "$PROJECT" >/dev/null 2>&1; then
  gcloud compute instances create "$NAME" --project "$PROJECT" --zone "$ZONE" \
    --machine-type "$MACHINE" --boot-disk-size 30GB \
    --image-family debian-12 --image-project debian-cloud --tags paper-queue-web
fi
gcloud compute firewall-rules describe paper-queue-web --project "$PROJECT" >/dev/null 2>&1 || \
  gcloud compute firewall-rules create paper-queue-web --project "$PROJECT" \
    --allow tcp:80,tcp:443 --target-tags paper-queue-web

IP=$(gcloud compute instances describe "$NAME" --zone "$ZONE" --project "$PROJECT" \
  --format='get(networkInterfaces[0].accessConfigs[0].natIP)')
DOMAIN="${IP//./-}.sslip.io"

ENV_FILE=$(mktemp)
chmod 600 "$ENV_FILE"
trap 'rm -f "$ENV_FILE"' EXIT
read -r -s -p "Paste your Gemini API key (input hidden): " GEMINI_KEY; echo
cat > "$ENV_FILE" <<ENV
SECRET_KEY=$(openssl rand -hex 32)
DEBUG=false
ALLOWED_HOSTS=$DOMAIN
CSRF_TRUSTED_ORIGINS=https://$DOMAIN
SITE_ADDRESS=$DOMAIN
LLM_BACKEND=gemini
GEMINI_API_KEY=$GEMINI_KEY
VOICE_BACKEND=kokoro
FEED_BACKEND=seed
ENV
unset GEMINI_KEY

echo "Copying the app to the VM…"
tar czf /tmp/paper-queue.tgz --exclude .git --exclude .venv --exclude media --exclude '.env' .
gcloud compute scp /tmp/paper-queue.tgz "$ENV_FILE" "$NAME:~/" --zone "$ZONE" --project "$PROJECT"
rm -f /tmp/paper-queue.tgz
ENV_NAME=$(basename "$ENV_FILE")

echo "Installing Docker and starting the app (the first build takes about 10 minutes)…"
gcloud compute ssh "$NAME" --zone "$ZONE" --project "$PROJECT" --command "
  set -e
  command -v docker >/dev/null || curl -fsSL https://get.docker.com | sudo sh
  mkdir -p ~/app && tar xzf ~/paper-queue.tgz -C ~/app && rm ~/paper-queue.tgz
  mv ~/$ENV_NAME ~/app/.env && chmod 600 ~/app/.env
  cd ~/app
  sudo docker compose --profile https up -d --build
  sudo docker compose exec -T web python manage.py seed_demo
"

echo
echo "Done. Your site: https://$DOMAIN"
echo "Make an admin login with:"
echo "  gcloud compute ssh $NAME --zone $ZONE --command 'cd ~/app && sudo docker compose exec web python manage.py createsuperuser'"
