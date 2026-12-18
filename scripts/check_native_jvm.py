"""Verify actual JRE bytes, JVM inventory, and native/full CPE scans; never start a service."""
from __future__ import annotations

import argparse
import base64
from collections import Counter
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import platform
import re
import stat
import subprocess
import sys
import tarfile
import tempfile
import time
import uuid
from urllib.parse import parse_qsl, quote, unquote, urlencode, urlsplit, urlunsplit
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
LOCK = ROOT / "deployment/security/native-jvm-tools.json"
MAX_DATABASE_ARCHIVE_BYTES = 4 * 1024**3


class NativeGateError(ValueError):
    pass


def digest(path):
    result = hashlib.sha256()
    with Path(path).open("rb") as stream:
        while chunk := stream.read(8 * 1024 * 1024):
            result.update(chunk)
    return result.hexdigest()


def run(args, *, env=None, timeout=300):
    result = subprocess.run([str(a) for a in args], capture_output=True, env=env, timeout=timeout, check=False)
    if result.returncode:
        raise NativeGateError("A required native inventory/scanner operation failed")
    return result.stdout


def scanner_archive_response(info):
    match = re.fullmatch(r"https://github\.com/([^/?#]+)/([^/?#]+)/releases/download/([^/?#]+)/([^/?#]+)", info["url"])
    if not match:
        raise NativeGateError("Pinned scanner URL is not an official GitHub release asset")
    owner, repository, tag, name = match.groups()
    api = f"https://api.github.com/repos/{owner}/{repository}"
    metadata = Request(api + "/releases/tags/" + quote(unquote(tag), safe=""),
                       headers={"Accept": "application/vnd.github+json"})
    with urlopen(metadata, timeout=60) as response:
        raw = response.read(2 * 1024**2 + 1)
    if len(raw) > 2 * 1024**2:
        raise NativeGateError("Scanner release metadata exceeds its bound")
    release = json.loads(raw)
    assets = [asset for asset in release["assets"] if asset["name"] == unquote(name)]
    if (release.get("tag_name") != unquote(tag) or release.get("draft") is not False
            or len(assets) != 1 or assets[0].get("digest") != "sha256:" + info["archive_sha256"]
            or assets[0].get("size") != info["archive_bytes"] or type(assets[0].get("id")) is not int):
        raise NativeGateError("Official scanner asset differs from the pinned archive")
    # No GitHub token is required or forwarded to the public storage redirect.
    return urlopen(Request(api + "/releases/assets/" + str(assets[0]["id"]),
                           headers={"Accept": "application/octet-stream"}), timeout=60)


def executable(tool, lock, cache, tool_dir):
    spec = lock["tools"][tool]
    if platform.system() == "Windows":
        path = tool_dir / (tool + ".exe")
        if digest(path) != spec["windows_amd64"]["executable_sha256"]:
            raise NativeGateError("Pinned native scanner executable changed")
        return path
    if platform.system() != "Linux" or platform.machine().lower() not in {"amd64", "x86_64"}:
        raise NativeGateError("Native scanner platform is not pinned")
    info = spec["linux_amd64"]
    archive = cache / (tool + "-" + spec["version"] + ".tar.gz")
    cache.mkdir(parents=True, exist_ok=True)
    if not archive.exists():
        with scanner_archive_response(info) as response, archive.open("xb") as output:
            received = 0
            while block := response.read(1024 * 1024):
                received += len(block)
                if received > info["archive_bytes"]:
                    raise NativeGateError("Native scanner archive exceeds its bound")
                output.write(block)
    if archive.stat().st_size != info["archive_bytes"] or digest(archive) != info["archive_sha256"]:
        raise NativeGateError("Native scanner archive is incomplete or changed; preserve for investigation")
    with tarfile.open(archive) as source:
        candidates = [m for m in source if m.name == tool]
        if len(candidates) != 1 or not candidates[0].isfile() or candidates[0].size > 200 * 1024 * 1024:
            raise NativeGateError("Native scanner executable inventory is invalid")
        data = source.extractfile(candidates[0]).read()
    path = cache / tool
    if path.exists() and path.read_bytes() != data:
        raise NativeGateError("Cached scanner executable differs from verified archive")
    if not path.exists():
        path.write_bytes(data)
        path.chmod(0o755)
    return path


def validate_snapshot_age(spec, *, now=None):
    now = now or datetime.now(timezone.utc)
    built = datetime.fromisoformat(spec["built"].replace("Z", "+00:00"))
    age = (now - built).total_seconds()
    if age < -300 or age > spec["max_snapshot_age_days"] * 86400:
        raise NativeGateError("Native advisory snapshot is stale or in the future")


def _unique_pairs(pairs):
    value = {}
    for key, item in pairs:
        if key in value:
            raise NativeGateError("Duplicate database metadata key")
        value[key] = item
    return value


def current_database_snapshot(spec, output_dir, evidence, *, now=None):
    """Pin one fresh publisher snapshot before downloading or importing its bytes."""
    url = spec["distribution_url"]
    if url != "https://grype.anchore.io/databases/v6/latest.json":
        raise NativeGateError("Native database distribution must be the official schema-v6 publisher")
    request = Request(url, headers={"User-Agent": "grype/0.121.0", "Accept-Encoding": "identity"})
    with urlopen(request, timeout=60) as response:
        if response.geturl() != url:
            raise NativeGateError("Native database distribution redirected outside its pinned publisher")
        raw = response.read(1024 * 1024 + 1)
    if len(raw) > 1024 * 1024:
        raise NativeGateError("Native database distribution exceeds its bound")
    published = json.loads(raw, object_pairs_hook=_unique_pairs)
    if not isinstance(published, dict):
        raise NativeGateError("Native database publisher metadata must be an object")
    path = published.get("path")
    checksum = published.get("checksum")
    built = published.get("built")
    if (published.get("status") != "active" or published.get("schemaVersion") != spec["schema"]
            or not isinstance(path, str)
            or not re.fullmatch(r"vulnerability-db_" + re.escape(spec["schema"])
                                + r"_\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z_\d+\.tar\.zst", path)
            or not isinstance(checksum, str) or not re.fullmatch(r"sha256:[0-9a-f]{64}", checksum)
            or not isinstance(built, str)
            or not re.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z", built)):
        raise NativeGateError("Native database publisher schema/path/checksum/build metadata is invalid")
    resolved = dict(spec, url=url.rsplit("/", 1)[0] + "/" + path + "?" + urlencode({"checksum": checksum}),
                    archive_sha256=checksum.removeprefix("sha256:"), built=built)
    validate_snapshot_age(resolved, now=now)
    (output_dir / "publisher-snapshot.json").write_bytes(raw)
    evidence["distribution"] = {"url": url, "response_sha256": hashlib.sha256(raw).hexdigest(),
                                "selected_archive": resolved["url"]}
    return resolved


def validate_database(path, spec, *, now=None):
    """Validate a concrete fingerprint, including a freshly recorded derived fingerprint."""
    validate_snapshot_age(spec, now=now)
    if not path.is_file() or path.stat().st_size != spec["db_bytes"] or digest(path) != spec["db_sha256"]:
        raise NativeGateError("Pinned native advisory database bytes differ")


def _database_fingerprint(path):
    if not path.exists() or not stat.S_ISREG(path.lstat().st_mode):
        raise NativeGateError("Database artifact must be a regular file, not a symlink")
    return {"bytes": path.stat().st_size, "sha256": digest(path)}


def _save_database_evidence(evidence, output_dir):
    (output_dir / "database-preparation.json").write_text(
        json.dumps(evidence, indent=2) + "\n", encoding="utf-8"
    )


def _download_database_archive(spec, destination, evidence):
    parsed = urlsplit(spec["url"])
    query = parse_qsl(parsed.query, keep_blank_values=True)
    if (parsed.scheme != "https" or parsed.username or parsed.password or parsed.fragment
            or [v for k, v in query if k == "checksum"] != ["sha256:" + spec["archive_sha256"]]
            or not re.fullmatch(r"[0-9a-f]{64}", spec["archive_sha256"])):
        raise NativeGateError("Pinned database archive URL/checksum is invalid")
    # go-getter also consumes the checksum query locally rather than sending it to the server.
    transport = urlunsplit(parsed._replace(query=urlencode([(k, v) for k, v in query if k != "checksum"])))
    observed = {"identity_url": spec["url"], "transport_url": transport,
                "expected_sha256": spec["archive_sha256"], "max_bytes": MAX_DATABASE_ARCHIVE_BYTES}
    headers = {"User-Agent": "grype/0.121.0", "Accept-Encoding": "identity"}
    observed["request_headers"] = headers
    evidence["archive"] = observed
    received, hashed, started = 0, hashlib.sha256(), time.monotonic()
    try:
        with urlopen(Request(transport, headers=headers), timeout=60) as response, destination.open("xb") as output:
            if urlsplit(response.geturl()).scheme != "https":
                raise NativeGateError("Pinned database archive redirected outside HTTPS")
            length = response.headers.get("Content-Length")
            expected_length = int(length) if length is not None else None
            observed["content_length"] = expected_length
            if expected_length is not None and not 0 < expected_length <= MAX_DATABASE_ARCHIVE_BYTES:
                raise NativeGateError("Pinned database archive length exceeds its bound")
            while block := response.read(1024 * 1024):
                received += len(block)
                hashed.update(block)
                if received > MAX_DATABASE_ARCHIVE_BYTES or time.monotonic() - started > 900:
                    raise NativeGateError("Pinned database archive download exceeds its bound")
                output.write(block)
        if (not received or (expected_length is not None and received != expected_length)
                or hashed.hexdigest() != spec["archive_sha256"]):
            raise NativeGateError("Pinned database archive is incomplete or its SHA256 differs")
        observed["verified"] = True
    finally:
        observed.update(actual_bytes=received, actual_sha256=hashed.hexdigest())


def _database_command(args, *, env, evidence, stage, timeout=300):
    evidence["stage"] = stage
    operation = {"stage": stage, "argv": [str(a) for a in args]}
    evidence.setdefault("operations", []).append(operation)
    try:
        result = subprocess.run(operation["argv"], capture_output=True, env=env, timeout=timeout, check=False)
    except subprocess.TimeoutExpired:
        operation["timed_out"] = True
        raise NativeGateError("Required database operation timed out") from None
    operation.update(exit_code=result.returncode,
                     stdout_tail=result.stdout.decode("utf-8", errors="replace")[-16384:],
                     stderr_tail=result.stderr.decode("utf-8", errors="replace")[-16384:])
    if result.returncode:
        raise NativeGateError("Required database operation failed: " + stage)
    return result.stdout


class PreparedDatabase:
    """A fresh controlled import, never an arbitrary pre-existing DB or external receipt."""

    def __init__(self, path, spec, env, evidence, output_dir, *, now=None):
        self.path, self.spec, self.env = path, spec, env
        self.evidence, self.output_dir, self.now = evidence, output_dir, now
        self.fingerprint = _database_fingerprint(path)
        self.metadata_path = path.with_name("import.json")
        self.metadata_fingerprint = _database_fingerprint(self.metadata_path)
        evidence["derived_database"] = {"path": str(path), **self.fingerprint}
        evidence["import_metadata_sha256"] = self.metadata_fingerprint["sha256"]

    def assert_unchanged(self, stage):
        self.evidence["stage"] = stage
        try:
            validate_snapshot_age(self.spec, now=self.now)
            observed = _database_fingerprint(self.path)
            self.evidence.setdefault("derived_integrity_checks", []).append({"stage": stage, **observed})
            if observed != self.fingerprint or _database_fingerprint(self.metadata_path) != self.metadata_fingerprint:
                raise NativeGateError("Controlled imported database changed after preparation")
        except Exception as error:
            self.evidence.update(failure_stage=stage, error_type=type(error).__name__)
            raise
        finally:
            _save_database_evidence(self.evidence, self.output_dir)


def prepare_database(grype, spec, cache_root, output_dir, env, evidence, *, now=None):
    """Authenticate the immutable archive, then attest one pinned-tool local import."""
    evidence.update(stage="resolve-snapshot", identity="immutable-archive-controlled-import")
    try:
        if "distribution_url" in spec:
            spec = current_database_snapshot(spec, output_dir, evidence, now=now)
        evidence.update(stage="validate-snapshot",
                        snapshot={k: spec[k] for k in ("url", "archive_sha256", "schema", "client_schema", "built", "max_snapshot_age_days")},
                        historical_hydrated_reference={"sha256": spec["db_sha256"], "bytes": spec["db_bytes"],
                                                       "role": "historical observation, not the derived-byte gate"})
        validate_snapshot_age(spec, now=now)
        evidence["import_tool"] = {"path": str(grype), "sha256": digest(grype)}
        cache_root.mkdir(parents=True, exist_ok=True)
        fresh = Path(tempfile.mkdtemp(prefix="verified-import-", dir=cache_root)).resolve()
        db = fresh / "6/vulnerability.db"
        evidence.update(fresh_cache=str(fresh), preexisting_database_reused=False)
        if db.exists():
            raise NativeGateError("Fresh database import directory was not empty")
        active_env = {k: v for k, v in env.items() if not k.startswith("GRYPE_")}
        active_env.update(GRYPE_DB_CACHE_DIR=str(fresh), GRYPE_DB_AUTO_UPDATE="false",
                          GRYPE_DB_VALIDATE_BY_HASH_ON_START="true", GRYPE_DB_VALIDATE_AGE="true",
                          GRYPE_CHECK_FOR_APP_UPDATE="false")
        config = output_dir / "database-config.json"
        config.write_text(json.dumps({"db": {"cache-dir": str(fresh), "auto-update": False,
                                              "validate-by-hash-on-start": True, "validate-age": True},
                                      "check-for-app-update": False}), encoding="utf-8")
        archive = output_dir / "pinned-advisory-db.tar.zst"
        evidence["stage"] = "download-archive"
        _download_database_archive(spec, archive, evidence)
        archive_fingerprint = _database_fingerprint(archive)
        if (archive_fingerprint["sha256"] != spec["archive_sha256"]
                or archive_fingerprint["bytes"] != evidence["archive"]["actual_bytes"]):
            raise NativeGateError("Verified archive changed before local import")
        _database_command([grype, "--config", config, "db", "import", archive.resolve()],
                          env=active_env, evidence=evidence, stage="local-import", timeout=900)
        if _database_fingerprint(archive) != archive_fingerprint:
            raise NativeGateError("Verified archive changed during local import")
        evidence["stage"] = "validate-import-metadata"
        metadata_path = fresh / "6/import.json"
        if (db.resolve() != db or metadata_path.resolve() != metadata_path or not metadata_path.is_file()
                or not stat.S_ISREG(metadata_path.lstat().st_mode) or metadata_path.stat().st_size > 65536):
            raise NativeGateError("Imported database metadata/path is unsafe")
        metadata = json.loads(metadata_path.read_text(encoding="utf-8"), object_pairs_hook=_unique_pairs)
        evidence["import_metadata"] = metadata
        if (set(metadata) != {"digest", "source", "client_version"}
                or metadata.get("source") != "manual import" or metadata.get("client_version") != spec["client_schema"]
                or not re.fullmatch(r"xxh64:[0-9a-f]{16}", metadata.get("digest", ""))):
            raise NativeGateError("Controlled import metadata differs from the pinned client/schema")
        prepared = PreparedDatabase(db, spec, active_env, evidence, output_dir, now=now)
        status = json.loads(_database_command([grype, "--config", config, "db", "status", "-o", "json"],
                                              env=active_env, evidence=evidence, stage="validate-status"))
        evidence["validated_status"] = status
        if (status.get("valid") is not True or status.get("error")
                or status.get("schemaVersion") != spec["schema"] or status.get("built") != spec["built"]
                or status.get("from") != "manual import" or status.get("path") != str(db)):
            raise NativeGateError("Controlled database status/path/schema/built differs")
        # Grype status with forced checksum validation verifies actual DB against import.json's xxh64.
        prepared.assert_unchanged("after-status")
        evidence["stage"] = "prepared"
        return prepared
    except Exception as error:
        evidence.update(failure_stage=evidence.get("stage"), error_type=type(error).__name__)
        raise
    finally:
        _save_database_evidence(evidence, output_dir)


def validate_jvm(sbom, profile, expected):
    artifacts = sbom.get("artifacts", [])
    jvms = [a for a in artifacts if a.get("foundBy") == "java-jvm-cataloger"]
    if len(artifacts) != 1 or len(jvms) != 1:
        raise NativeGateError("Exactly one actual JVM must be identified; missing or extra runtimes block")
    artifact = jvms[0]
    release = artifact.get("metadata", {}).get("release", {})
    required = {"javaVersion": expected["java_version"], "semanticVersion": expected["semantic_version"],
                "implementor": expected["implementor"], "sourceRepo": expected["source_repo"],
                "libc": profile["libc"], "osArch": "x86_64", "osName": "Linux", "imageType": "JRE"}
    if (artifact.get("type") != "binary" or artifact.get("metadataType") != "java-jvm-installation"
            or artifact.get("version") != expected["version"]
            or any(release.get(k) != v for k, v in required.items())
            or not any(c.get("cpe") == expected["cpe"] and c.get("source") == "declared" for c in artifact.get("cpes", []))
            or not any(p.get("path") == profile["release_path"] for p in artifact.get("locations", []))):
        raise NativeGateError("Actual JVM version/source/ABI/location/CPE differs from its pinned profile")
    return {"name": artifact["name"], "version": artifact["version"], "cpe": expected["cpe"]}


def verify_jre_tar(stream, expected):
    observed = {}
    total = 0
    with tarfile.open(fileobj=stream, mode="r|*") as archive:
        for member in archive:
            name = member.name.removeprefix("./").rstrip("/")
            if member.isdir() or name in {"", "."}:
                continue
            if PurePosixPath(name).is_absolute() or ".." in PurePosixPath(name).parts or name in observed:
                raise NativeGateError("Actual JRE file inventory is unsafe or ambiguous")
            if member.issym():
                observed[name] = {"type": "symlink", "target": member.linkname}
            elif member.isfile():
                total += member.size
                if total > 400 * 1024 * 1024 or len(observed) > 2000:
                    raise NativeGateError("Actual JRE file inventory exceeds its bound")
                hashed = hashlib.sha256()
                source = archive.extractfile(member)
                while block := source.read(1024 * 1024):
                    hashed.update(block)
                observed[name] = {"type": "file", "sha256": hashed.hexdigest(), "bytes": member.size}
            else:
                raise NativeGateError("Unexpected actual JRE file type")
    if observed != expected:
        raise NativeGateError("Actual JRE binary/resource bytes differ from official fixed archive")
    return {"verified_entries": len(observed), "verified_regular_bytes": total}


def validate_source(sbom, inspection):
    source = sbom.get("source", {}).get("metadata", {})
    if sbom.get("source", {}).get("type") != "image" or source.get("userInput") != inspection.get("Id"):
        raise NativeGateError("Syft inventory lacks the actual immutable image source")
    config_bytes = base64.b64decode(source.get("config", ""), validate=True)
    manifest_bytes = base64.b64decode(source.get("manifest", ""), validate=True)
    if not config_bytes or not manifest_bytes or max(len(config_bytes), len(manifest_bytes)) > 4 * 1024 * 1024:
        raise NativeGateError("Actual image source config/manifest is missing or oversized")
    config_id = "sha256:" + hashlib.sha256(config_bytes).hexdigest()
    manifest_id = "sha256:" + hashlib.sha256(manifest_bytes).hexdigest()
    config, manifest = json.loads(config_bytes), json.loads(manifest_bytes)
    if (source.get("imageID") != config_id or source.get("manifestDigest") != manifest_id
            or manifest.get("config", {}).get("digest") != config_id
            or config.get("rootfs", {}).get("diff_ids") != inspection.get("RootFS", {}).get("Layers")
            or config.get("architecture") != "amd64" or config.get("os") != "linux"
            or inspection.get("Architecture") != "amd64" or inspection.get("Os") != "linux"):
        raise NativeGateError("Syft config/manifest hash chain differs from actual inspected filesystem")
    for key in ("User", "Env", "Entrypoint", "WorkingDir"):
        if config.get("config", {}).get(key) != inspection.get("Config", {}).get(key):
            raise NativeGateError("Syft image runtime configuration differs from actual inspection")


def validate_full_inventory(sbom, profile):
    artifacts = sbom.get("artifacts", [])
    if not artifacts or any(not a.get("name") or not a.get("version") or a["version"] in {"unknown", "(devel)"} for a in artifacts):
        raise NativeGateError("Full inventory package/version is unknown")
    counts = Counter(a.get("type") for a in artifacts)
    if any(counts[key] < count for key, count in profile["minimum_packages"].items()):
        raise NativeGateError("Full JVM/image inventory coverage is below its reviewed package baseline")


def validate_scan(report, sbom):
    descriptor = report.get("descriptor", {})
    image_id = sbom.get("source", {}).get("metadata", {}).get("imageID")
    if (not isinstance(image_id, str) or not re.fullmatch(r"sha256:[0-9a-f]{64}", image_id)
            or descriptor.get("name") != "grype" or descriptor.get("version") != "0.121.0"
            or not isinstance(report.get("matches"), list)
            or descriptor.get("db", {}).get("status", {}).get("valid") is not True):
        raise NativeGateError("Native scanner report or valid advisory DB evidence is missing")
    if report.get("source", {}).get("target", {}).get("imageID") != sbom.get("source", {}).get("metadata", {}).get("imageID"):
        raise NativeGateError("Scanner report does not bind to the actual image inventory")
    if report.get("ignoredMatches"):
        raise NativeGateError("Native scanner ignored findings are not authorized")
    counts = Counter({"High": 0, "Critical": 0, "Unknown": 0, "Medium": 0, "Low": 0, "Negligible": 0})
    for item in report["matches"]:
        severity = item.get("vulnerability", {}).get("severity")
        if severity not in counts:
            raise NativeGateError("Native scanner finding severity is unknown")
        counts[severity] += 1
    if counts["High"] or counts["Critical"] or counts["Unknown"]:
        raise NativeGateError("Native/full image scan has blocking HIGH/CRITICAL/UNKNOWN findings")
    return dict(counts)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--image", required=True)
    parser.add_argument("--profile", required=True, choices=["business-java", "keycloak"])
    parser.add_argument("--output-dir", required=True, type=Path)
    parser.add_argument("--tool-dir", type=Path, default=ROOT / ".cache/native-jvm/tools")
    parser.add_argument("--db-cache", type=Path, default=ROOT / ".cache/native-jvm/grype-db")
    args = parser.parse_args()
    args.output_dir.mkdir(parents=True, exist_ok=False)
    summary = {"passed": False, "image": args.image, "profile": args.profile, "services_started": False}
    try:
        lock = json.loads(LOCK.read_text(encoding="utf-8"))
        profile = lock["profiles"][args.profile]
        manifest = ROOT / profile["file_manifest"]
        if digest(manifest) != profile["file_manifest_sha256"]:
            raise NativeGateError("Official JRE file manifest changed")
        syft = executable("syft", lock, args.tool_dir, args.tool_dir)
        grype = executable("grype", lock, args.tool_dir, args.tool_dir)
        env = {k: v for k, v in os.environ.items() if not k.startswith(("SYFT_", "GRYPE_"))}
        env.update(GRYPE_CHECK_FOR_APP_UPDATE="false", SYFT_CHECK_FOR_APP_UPDATE="false")
        summary["database"] = {}
        prepared = prepare_database(grype, lock["database"], args.db_cache, args.output_dir,
                                    env, summary["database"])
        env = prepared.env
        inspection = json.loads(run(["docker", "image", "inspect", args.image]))[0]
        image = inspection["Id"]
        summary["actual_image_id"] = image
        name = "dr-native-jvm-inventory-" + uuid.uuid4().hex[:12]
        run(["docker", "create", "--name", name, "--label", "com.deepresearch.purpose=native-jvm-inventory", "--network", "none", "--entrypoint", "/bin/true", image])
        summary["created_audit_container_retained"] = name
        base = str(PurePosixPath(profile["release_path"]).parent)
        process = subprocess.Popen(["docker", "cp", name + ":" + base + "/.", "-"], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        try:
            summary["actual_JRE_bytes"] = verify_jre_tar(process.stdout, json.loads(manifest.read_text(encoding="utf-8"))["entries"])
            if process.wait(timeout=30):
                raise NativeGateError("Could not read actual JRE files")
        finally:
            if process.poll() is None:
                process.terminate()
                process.wait(timeout=10)
        configuration = args.output_dir / "grype-config.json"
        configuration.write_text(json.dumps({"ignore": [], "only-fixed": False, "only-notfixed": False, "check-for-app-update": False}), encoding="utf-8")
        syft_configuration = args.output_dir / "syft-config.json"
        syft_configuration.write_text(json.dumps({"exclude": [], "check-for-app-update": False}), encoding="utf-8")
        for mode in ("native", "full"):
            sbom_path = args.output_dir / (mode + "-syft.json")
            command = [syft, "--config", syft_configuration, "scan", "docker:" + image, "-o", "syft-json=" + str(sbom_path), "--quiet"]
            if mode == "native":
                command += ["--override-default-catalogers", "java-jvm-cataloger"]
            run(command, env=env)
            sbom = json.loads(sbom_path.read_text(encoding="utf-8"))
            validate_source(sbom, inspection)
            if mode == "native":
                summary["JVM"] = validate_jvm(sbom, profile, profile["expected_jvm"])
            else:
                validate_full_inventory(sbom, profile)
            report_path = args.output_dir / (mode + "-grype.json")
            run([grype, "--config", configuration, "sbom:" + str(sbom_path), "-o", "json", "--file", report_path, "--quiet"], env=env)
            prepared.assert_unchanged("after-" + mode + "-scan")
            report = json.loads(report_path.read_text(encoding="utf-8"))
            summary[mode] = {"packages": len(sbom["artifacts"]), "raw_counts": validate_scan(report, sbom), "sbom_sha256": digest(sbom_path), "report_sha256": digest(report_path)}
            if mode == "full" and args.profile == "business-java":
                from scripts.check_backend_busybox_20261113 import collect_and_assess

                summary["backend_busybox"] = collect_and_assess(name, report, sbom, args.output_dir / "backend-busybox", run)
        summary["passed"] = True
    except Exception as error:
        summary["error_type"] = type(error).__name__
        if isinstance(error, NativeGateError):
            summary["error"] = str(error)
    (args.output_dir / "summary.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({key: summary[key] for key in ("passed", "actual_image_id", "error_type", "error") if key in summary}))
    raise SystemExit(0 if summary["passed"] else 1)


if __name__ == "__main__":
    main()
