# Immich SMB experiment for Homedroid

This branch integrates a restricted static-image prototype based on Immich v3.2.4 (db355f79d910bbfc6378117ed10868493c97b922). The Immich patch and helper code in this directory are provided under AGPL-3.0. The workflow checks out that exact upstream source, applies the patch, and builds the ARM64 image from the pinned upstream image.

The Immich module must be updated after installing the experiment APK. The server will refuse to start with the stock image or a missing SMB configuration, so it cannot silently fall back to writing photo originals on the K40.

Use the trusted Homedroid terminal to provision a private JSON file at the module data path appdata/immich/smb/config.json. The JSON fields are host, port, server_name, share, directory, username, password, and optional domain. Use only a dedicated writable test directory. Keep this file in the application's private storage and set mode 0600. Do not store credentials in the APK, repository, or Actions secrets.

This first integration is only for an isolated test of static PNG, JPEG, and WebP originals up to 16 MiB. It does not implement HEIC, video, Live Photos, public sharing, full EXIF processing, or storage migration. Keep automatic gallery backup off during the demo. PostgreSQL stays in the existing local database path.

The package must permit anonymous reads for Homedroid's OCI downloader. The publish workflow and the APK build use the same pinned image tag. Verify the package can be read anonymously before updating the module on the K40.
