# Database backups

Two copies, so one mistake or one outage never costs the lab its history.

## 1. Fly Managed Postgres (automatic)

The cluster is on the Developer plan. Fly takes a full backup every day and keeps it for ten days.
That plan has no point-in-time restore; the Starter plan and above do (`--pitr-time`).

Restore into a **new** cluster, never over the live one:

```sh
fly mpg list                                   # the cluster id
fly mpg backups list <CLUSTER_ID>              # pick a backup id
fly mpg restore <CLUSTER_ID> --backup-id <ID> --name wrd-restore
fly mpg attach <NEW_CLUSTER_ID> -a weekly-research-discussion   # sets DATABASE_URL, restarts the app
```

Check the site, then delete the old cluster only once the new one is right.

## 2. Weekly JSON copy in the files bucket (ours)

`ops/backup.py` runs every Sunday 19:00 UTC (02:00 Monday in Vietnam) in the worker. It writes every table
as gzipped JSON to `backups/db-YYYYMMDD-HHMMSS.json.gz` in the private Tigris bucket and keeps the newest
8 (`BACKUP_KEEP`). It covers what Fly's copy does not: a deleted cluster, a mistake noticed after ten
days, or a move to another host. The site never serves the `backups/` folder.

Run one now:

```sh
fly ssh console -a weekly-research-discussion -C "python manage.py backup_db"
```

Restore into an empty database of the same code version:

```sh
# download the file from the bucket (Tigris console or `aws s3 cp` with the bucket keys), then
python manage.py migrate
gunzip -c db-20261213-190000.json.gz > backup.json
python manage.py loaddata backup.json
```

Uploaded files (PDFs, videos, figures) live in the bucket itself, which Tigris stores redundantly.

## Check it works

Once a month: list `backups/` in the bucket and confirm a file from the last week is there, then load the
newest one into a laptop database (`DATABASE_URL=sqlite:///restore-test.sqlite3`) and open the site.
