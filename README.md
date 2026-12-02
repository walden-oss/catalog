# Walden Catalog

Community resources for [Walden](https://github.com/walden-oss/app).

## Container configurations

Each entry lives in `preset/<id>/config.json`. Use the
[version 2 schema](schema/container-config/v2.schema.json) for new entries.
Put resources in `assets/` beside the manifest and use paths such as
`assets/niri/config.kdl` in `install.files[].asset`. The destination
`install.files[].path` is absolute inside the guest. Set `replace: true`
to overwrite a file during installation.

The [Fedora/Niri configuration](preset/fedora-niri/config.json) demonstrates
a pinned rootfs, a desktop launcher and a packaged KDL file.

To create a portable bundle:

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r scripts/requirements.txt
.venv/bin/python scripts/catalog.py bundle fedora-niri --output dist/fedora-niri.waldenbundle
```

A bundle contains the configuration and its resources. Walden can download
the declared rootfs or use a matching local archive.

## Submit a resource

Open a resource issue or submit a PR with the manifest, assets and test
results. The review covers commands, destination files, asset provenance
and licenses. After merge, the publish workflow generates the root index
and the preset index on the `catalog` branch. Each index identifies the
source commit used to retrieve the manifests and files.

New resource types get their own directories, schemas and generated indexes.

An accepted Issue creates a proposal branch. The workflow opens a draft PR
when the optional `CATALOG_PROPOSAL_TOKEN` has repository pull request write
access. Otherwise it posts the compare link for a maintainer to open the PR.
