# Deploying to Fly.io

The site runs as two processes from one image: `app` (the website) and `worker` (background jobs and the
daily paper crawl). Postgres is Fly's Managed Postgres, files go to a Tigris bucket. Videos are not
rendered on Fly: each reader's own Claude makes them (`VIDEO_BACKEND=skill`).

One-time setup, from the repository folder, with [flyctl](https://fly.io/docs/flyctl/install/) installed
and `fly auth login` done:

```sh
fly launch --no-deploy --copy-config --name weekly-research-discussion   # or another free name; update app in fly.toml
fly mpg create --name wrd-db --region sin                                # Managed Postgres
fly mpg attach wrd-db -a weekly-research-discussion                     # sets DATABASE_URL
fly storage create -a weekly-research-discussion -n wrd-files            # Tigris bucket: sets AWS_* and BUCKET_NAME
fly secrets set -a weekly-research-discussion \
  SECRET_KEY="$(python3 -c 'import secrets; print(secrets.token_urlsafe(50))')" \
  GEMINI_API_KEY=... \
  EMAIL_URL='smtp+tls://USER:PASSWORD@smtp.example.com:587' \
  DEFAULT_FROM_EMAIL='Weekly Research Discussion <noreply@your-domain>'
# optional: GOOGLE_CLIENT_ID / GOOGLE_CLIENT_SECRET, GITHUB_CLIENT_ID / GITHUB_CLIENT_SECRET, FIRECRAWL_API_KEY
fly deploy
```

OAuth callback URLs to register with Google and GitHub:

- `https://<app>.fly.dev/accounts/google/login/callback/`
- `https://<app>.fly.dev/accounts/github/login/callback/`

With a custom domain: `fly certs add your-domain`, then add it to `ALLOWED_HOSTS` and
`CSRF_TRUSTED_ORIGINS` in `fly.toml`.
