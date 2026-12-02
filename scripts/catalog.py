#!/usr/bin/env python3
"""Validate a Walden source tree and build its catalog or a portable config bundle."""
from argparse import ArgumentParser
from hashlib import sha256
import json
from pathlib import Path
import re
from zipfile import ZIP_DEFLATED, ZipFile

from jsonschema import Draft202012Validator

ROOT = Path(__file__).resolve().parent.parent
PATH_SEGMENT = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,127}")
CONFIG_LIMIT = 512 * 1024
ASSET_LIMIT = 256 * 1024


def reject_duplicate_keys(pairs):
    values = {}
    for key, value in pairs:
        if key in values:
            raise ValueError(f"duplicate JSON key: {key}")
        values[key] = value
    return values


def load_json(data):
    return json.loads(data.decode("utf-8"), object_pairs_hook=reject_duplicate_keys)


def encode(data):
    return (json.dumps(data, ensure_ascii=False, sort_keys=True, indent=2) + "\n").encode()


def read_file(root, relative, limit):
    parts = relative.split("/")
    if len(relative) > 512 or any(not PATH_SEGMENT.fullmatch(part) for part in parts):
        raise ValueError(f"invalid relative resource path: {relative}")
    path = root
    for part in parts:
        path /= part
        if path.is_symlink():
            raise ValueError(f"symbolic link in resource path: {relative}")
    if not path.is_file() or path.stat().st_size > limit:
        raise ValueError(f"missing or oversized resource: {relative}")
    return path.read_bytes()


def validator(relative):
    schema = load_json(read_file(ROOT, relative, CONFIG_LIMIT))
    Draft202012Validator.check_schema(schema)
    return Draft202012Validator(schema)


def validate_config(config, directory):
    manifest = read_file(directory, "config.json", CONFIG_LIMIT)
    config_data = load_json(manifest)
    config.validate(config_data)
    if config_data["id"] != directory.name:
        raise ValueError(f"manifest id differs from directory name: {directory}")
    launch = config_data["launch"]
    actions = launch.get("actions", [])
    ids = {action["id"] for action in actions}
    if len(ids) != len(actions) or launch.get("primaryId") not in ids | {None}:
        raise ValueError(f"invalid launch action IDs: {directory}")
    recipe = config_data.get("install", {})
    files = recipe.get("files", [])
    if len({file["path"] for file in files}) != len(files):
        raise ValueError(f"duplicate install target: {directory}")
    names = {file["asset"] for file in files if "asset" in file}
    resources = {name: read_file(directory, name, ASSET_LIMIT) for name in sorted(names)}
    for file in files:
        if "text" in file and len(file["text"].encode()) > ASSET_LIMIT:
            raise ValueError(f"oversized inline file: {file['path']}")
    asset_directory = directory / "assets"
    if asset_directory.is_symlink():
        raise ValueError(f"symbolic link: {asset_directory}")
    for asset in asset_directory.rglob("*"):
        if asset.is_symlink() or (not asset.is_dir() and asset.relative_to(directory).as_posix() not in names):
            raise ValueError(f"unreferenced or unsafe asset: {asset}")
    return config_data, manifest, resources


def entries(config, source):
    directory = source / "preset"
    if directory.is_symlink():
        raise ValueError("preset must be a regular directory")
    if not directory.exists():
        return []
    result = []
    for preset in sorted(directory.iterdir()):
        if not preset.is_dir() or preset.is_symlink():
            raise ValueError(f"expected a regular preset directory: {preset}")
        data, manifest, resources = validate_config(config, preset)
        base = data.get("install", {}).get("rootfs")
        if base is None:
            raise ValueError(f"published preset needs a rootfs source: {preset}")
        result.append({
            "id": data["id"], "name": data["name"], "summary": data.get("summary", ""),
            "version": data["version"], "base": f"{base['source'].capitalize()} {base['version']}",
            "manifest": f"preset/{data['id']}/config.json", "sha256": sha256(manifest).hexdigest(),
            "assets": {name: sha256(contents).hexdigest() for name, contents in resources.items()},
        })
    return result


def publish(source, revision, output):
    configs = entries(validator("schema/container-config/v2.schema.json"), source)
    shard_validator = validator("schema/catalog/preset-index-v1.schema.json")
    index_validator = validator("schema/catalog/index-v1.schema.json")
    shard = {"schema": 1, "revision": revision, "entries": configs}
    shard_validator.validate(shard)
    encoded_shard = encode(shard)
    if len(encoded_shard) > 1024 * 1024:
        raise ValueError("preset index exceeds 1 MiB")
    index = {"schema": 1, "revision": revision, "indexes": {
        "preset": {"path": "preset/index.json", "sha256": sha256(encoded_shard).hexdigest()},
    }}
    index_validator.validate(index)
    (output / "preset").mkdir(parents=True, exist_ok=True)
    (output / "preset/index.json").write_bytes(encoded_shard)
    (output / "index.json").write_bytes(encode(index))


def pack(source, preset_id, output):
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,63}", preset_id):
        raise ValueError("invalid preset ID")
    parent = source / "preset"
    directory = parent / preset_id
    if parent.is_symlink() or directory.is_symlink():
        raise ValueError("invalid preset directory")
    _, manifest, resources = validate_config(validator("schema/container-config/v2.schema.json"), directory)
    output.parent.mkdir(parents=True, exist_ok=True)
    with ZipFile(output, "w", compression=ZIP_DEFLATED) as bundle:
        bundle.writestr("config.json", manifest)
        for name, content in resources.items():
            bundle.writestr(name, content)


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, default=ROOT)
    commands = parser.add_subparsers(dest="command", required=True)
    build = commands.add_parser("index")
    build.add_argument("--revision", required=True)
    build.add_argument("--output", type=Path, required=True)
    bundle = commands.add_parser("bundle")
    bundle.add_argument("preset_id")
    bundle.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.command == "index":
        publish(args.source, args.revision, args.output)
    else:
        pack(args.source, args.preset_id, args.output)
