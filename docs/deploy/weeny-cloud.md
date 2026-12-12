# Deploying uMap with Weeny Cloud

[Weeny Cloud](https://weeny.cloud/) provides servers for self-hosted applications.

### Install from Weeny Cloud

1. Open [Deploy uMap on Weeny Cloud](https://weeny.cloud/deploy/umap).
2. Sign in and select a server for the installation.
3. Open the private HTTPS URL when the installation finishes.

### What's included

The installer sets up uMap with:

- PostgreSQL (with PostGIS) for the database
- Nginx for static files
- A private HTTPS route protected by Weeny Cloud sign-in

### Configuration

To try the editor, create a map, add a layer, draw a marker, and save the draft. Keep the secret edit link shown after saving.

Map metadata is stored in PostgreSQL, and uploaded files are kept in `/data/umap/uploads` on the server. See the [Weeny Cloud uMap guide](https://weeny.cloud/recipes/umap) for the installation and data paths.
