# Where files live

The person who installs OpenVoiceUI chooses once where files are kept: a **folder** on their machine, or a **bucket** of their
own (Cloudflare R2, or any other S3 compatible one). Links, pages, the voice agent and the player work the same either way.

    STORAGE=folder            STORAGE_FOLDER=/any/folder
    STORAGE=bucket            STORAGE_ENDPOINT, STORAGE_BUCKET, STORAGE_KEY_ID, STORAGE_SECRET

## Rules

* One root, always the same parts inside: `uploads/`, `songs/`, `pictures/`, `recordings/`. A song is never among the uploads.
* One bucket (or one prefix) per customer. A program only ever holds the key of its own.
* Public addresses do not change: `/uploads/<name>`, `/generated_music/<name>` stay, with the same sign-in rules, download names and
  byte ranges (seeking in audio and video). The browser never talks to the bucket.
* **The local folder is always the working place.** The app and the agent read and write plain files. With a bucket, each finished file
  is copied there, checked by size and hash, and noted; only a checked file may leave the local folder when room is needed. A file that is
  asked for and is not local is fetched back first. So existing code that opens a path keeps working.
* A file that could not be copied stays local, is tried again and is shown on the storage screen. Nothing is called saved in the bucket before it was read back.
* Changing the choice later starts a move with progress: copy, check, switch. The old place is left as it was.
* Deleting in the app keeps today's behaviour (a renamed file), in both places.

## Steps, one pull request each

1. A storage module under `app/files/` with the folder kind, and `STORAGE_FOLDER` honoured everywhere (`app/files/paths.py` is the one place that
   knows the root). About 190 mentions of the uploads folder in 33 files, most of them in `app/files/static_files.py`, already go through it.
2. The bucket kind: copy, check, fetch back. Tests against a local S3 stand-in, no network.
3. Storage screen in the admin page: where files are, how many wait, change it.
