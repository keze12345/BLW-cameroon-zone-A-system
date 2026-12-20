# BLW-cameroon-zone-A-system

## Deploy to Render

This repository includes a Render Blueprint (`render.yaml`) for a production
deployment with PostgreSQL, HTTPS, static-file handling, and persistent storage
for member photos and finance receipts.
Uploaded files are served only to authorized staff in the relevant church;
finance receipts require finance-team or pastor access.

1. In Render, choose **New → Blueprint** and connect this repository.
2. Review the paid web-service, PostgreSQL, and persistent-disk plans before
   creating the resources.
3. After the first deploy, open the web service's Shell and run
   `python manage.py createsuperuser` to create the first administrator.
4. Sign in, create separate accounts for staff, and avoid using a shared
   administrator account for daily work.

The app uses Render's generated `DJANGO_SECRET_KEY` and service hostname
automatically. If you add a custom domain, set `DJANGO_ALLOWED_HOSTS` to its
hostname and `DJANGO_CSRF_ORIGINS` to its HTTPS origin in the Render service
environment. `SITE_URL` can also be set to the custom HTTPS URL so generated QR
codes use it.
