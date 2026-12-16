"""Bind accepted package receipts to frozen inputs. Only tag jobs may publish."""
import json
import os
import subprocess
import sys
import time
from pathlib import Path

from bundle_ci_candidate import ARCHITECTURES, VARIANTS, file_identity, raw
from offline_release import MAX_ATTACHMENT, read

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "deploy"))
from lifecycle.manifest import version_key  # noqa: E402

REPO = "wd-fz/Banira"
RELEASES = f"repos/{REPO}/releases"
BASE = Path("release")


def packages(version):
    for arch in ARCHITECTURES:
        for variant in VARIANTS:
            yield arch, variant, f"banira-offline-{version}-{arch}"


def required(version):
    assets = {"cli-manifest.json", "release-manifest.json", "ingress-manifest.json",
              "offline-index.json", "native-evidence.json", "verification.json",
              "release-provenance.jsonl", "ingress-provenance.jsonl", "offline-provenance.jsonl"}
    if version_key(version)[:3] >= (0, 6, 0):
        assets.add("compatibility.json")
    signed = [f"banira-{version}.tar.gz"]
    signed.extend(name + ".tar.gz" for _, _, name in packages(version))
    if version_key(version)[:3] >= (0, 6, 0):
        assets.add("storage-index.json")
        signed.extend(name.replace("banira-offline-", "banira-cas-") + ".tar.gz" for _, _, name in packages(version))
        signed.extend(name.replace("banira-offline-", "banira-delta-v0.5.1-to-") + ".tar.gz" for _, _, name in packages(version))
    for arch in ARCHITECTURES:
        signed.append(f"banira-linux-{arch}")
        assets.add(f"banira-linux-{arch}.spdx.json")
        for image in (*VARIANTS, "caddy", "caddy-dns"):
            for suffix in ("spdx", "vulnerabilities"):
                assets.add(f"banira-{image}-{arch}.{suffix}.json")
    return assets.union(signed, (name + ".sha256" for name in signed))


def index(version, commit):
    release = read(BASE / "release-manifest.json")
    ingress = read(BASE / "ingress-manifest.json")
    evidence = read(BASE / "native-evidence.json")
    verified = read(BASE / "verification.json")
    for manifest in (release, ingress, read(BASE / "cli-manifest.json")):
        if (manifest["version"], manifest["sourceCommit"]) != (version, commit):
            raise ValueError("Mismatched release revision")
    if "compatibility.json" in required(version):
        compatibility = read(BASE / "compatibility.json")
        if compatibility != {"schemaVersion": 1, "version": version, "sourceCommit": commit,
                             "minimumCli": "v0.7.0-0", "recommendedCli": version,
                             "agentProtocol": {"minimum": 1, "maximum": 1}}:
            raise ValueError("Mismatched compatibility metadata")
    if evidence["strict_blocks"] or evidence["revision"] != commit:
        raise ValueError("Missing security acceptance")
    result = []
    storage = []
    for arch, variant, stem in packages(version):
        receipt = read(BASE / (stem + ".json"))
        name = stem + ".tar.gz"
        identity = file_identity(BASE / name)
        if not 0 < identity["size"] <= MAX_ATTACHMENT:
            raise ValueError(f"Unpublishable package size for {name}")
        expected = dict(identity, arch=arch, variant=variant, version=version, sourceCommit=commit, name=name)
        if any(receipt[k] != v for k, v in expected.items()):
            raise ValueError(f"Archive differs from its accepted receipt for {name}")
        images = release["images"]
        app = images["base"]
        for role, image, key in (("application", app, variant), ("dns", ingress, "dns")):
            if receipt["images"][role] != {
                "indexDigest": image["digest"], "platformDigest": image["platforms"][arch],
                "imageId": evidence["images"][f"{key}-{arch}"]["config"],
            }:
                raise ValueError(f"Unexpected {role} digest for {name}")
        proxy = verified["standardProxy"][arch]
        if receipt["images"]["managed"] != {
            "imageId": proxy["config"], "indexDigest": proxy["indexDigest"], "platformDigest": proxy["platformDigest"]
        }:
            raise ValueError(f"Unexpected standard Caddy for {name}")
        result.append(receipt)
        if "storage-index.json" in required(version):
            transport = name.replace("banira-offline-", "banira-cas-")
            packed = file_identity(BASE / transport)
            if not 0 < packed["size"] < identity["size"]:
                raise ValueError(f"No measured v2 capacity benefit for {name}")
            delta = name.replace("banira-offline-", "banira-delta-v0.5.1-to-")
            patch = file_identity(BASE / delta)
            if not 0 < patch["size"] < packed["size"]:
                raise ValueError(f"No measured delta benefit for {name}")
            storage.append(dict(arch=arch, variant=variant, name=transport, **packed, images=receipt["images"],
                                delta=dict(name=delta, **patch, fromVersion="v0.5.1")))
    if storage:
        (BASE / "storage-index.json").write_bytes(raw(dict(schemaVersion=2, version=version,
                                                          sourceCommit=commit, packages=storage)) + b"\n")
    (BASE / "offline-index.json").write_bytes(raw(dict(schemaVersion=1, version=version,
                                                       sourceCommit=commit, packages=result)) + b"\n")
    for _, _, stem in packages(version):
        (BASE / (stem + ".json")).unlink()


def inventory(version):
    names = required(version)
    if {p.name for p in BASE.iterdir()} != names:
        raise ValueError("Missing or unexpected release assets")
    assets = {}
    for name in sorted(names):
        path = BASE / name
        if not path.is_file() or path.is_symlink() or not 0 < path.stat().st_size <= MAX_ATTACHMENT:
            raise ValueError(f"Invalid asset {name}")
        identity = file_identity(path)
        if name + ".sha256" in names:
            if (BASE / (name + ".sha256")).read_text().strip() != f"{identity['sha256']}  {name}":
                raise ValueError(f"Bad sidecar for {name}")
        assets[name] = (identity["size"], "sha256:" + identity["sha256"])
    return assets


def plan(assets, remote, draft):
    names = [item["name"] for item in remote]
    if len(set(names)) != len(names) or set(names) - assets.keys():
        raise ValueError("Duplicate or unexpected remote assets")
    missing = set(assets)
    stale = []
    for item in remote:
        name = item["name"]
        if item["state"] == "uploaded" and (item["size"], item["digest"]) == assets[name]:
            missing.remove(name)
        else:
            stale.append(item["id"])
    if missing and not draft:
        raise ValueError(f"Release assets differ, refusing promotion or overwrite: {sorted(missing)}")
    return stale, sorted(missing)


def gh(*args):
    return subprocess.check_output(["gh", *args], text=True)


def releases():
    # Authenticated list also includes private drafts, unlike GET by public tag.
    pages = json.loads(gh("api", "--paginate", "--slurp", RELEASES + "?per_page=100"))
    return [item for page in pages for item in page]


def state(version):
    matches = [item for item in releases() if item["tag_name"] == version]
    if len(matches) > 1:
        raise ValueError("Multiple releases for one tag")
    return matches[0] if matches else None


def ensure_release(version):
    current = state(version)
    if current is not None:
        return current
    gh("release", "create", version, "--verify-tag", "--draft", "--generate-notes",
       "--title", f"Banira {version}", "--notes-file", "release-notes.md")
    # GitHub's authenticated release list can lag behind a successful create.
    # Retry only the lookup. Never repeat the write or guess a release ID.
    for delay in (0, 1, 2, 4, 8, 15):
        if delay:
            time.sleep(delay)
        current = state(version)
        if current is not None:
            return current
    raise RuntimeError(f"Created draft for {version} is still not visible. Retry the publish job.")


def notes(version):
    prefix = f"https://github.com/{REPO}/releases/download/{version}"
    lines = ["## SQLite 单库版", "",
             "本版仅支持 SQLite。已使用外部数据库的实例请继续保留原版本和备份，不要直接升级或移除原连接配置。",
             "现有 SQLite 实例升级前请先更新本版原生 CLI，离线升级可使用本版完整包内的安装器。",
             "教师可在班级管理中按年级、班级、姓名和学号导入全校学生。统一初始密码容易被猜中，请提醒学生尽快改密。",
             "", "## 预制离线包", "", "按架构下载一个包和对应校验文件，在目标 Linux 主机上核对摘要、解压并运行 "
             "\x60bash install.sh\x60。需预装 Docker Engine 26+ 和 Compose 2.40.3+。内网 CA 模式无需访问镜像仓库。",
             "", "| 架构 | 数据库 | 下载 | 大小 | 校验 |", "|---|---|---|---:|---|"]
    for item in read(BASE / "offline-index.json")["packages"]:
        name = item["name"]
        url = f"{prefix}/{name}"
        lines.append(f"| {item['arch']} | SQLite | [{name}]({url}) | {item['size']/2**20:.1f} MiB "
                     f"| [SHA-256]({url}.sha256) |")
    lines.extend(["", "公网证书、DNS-01 自动签发与续期需要联网。",
                  f"[离线安装与升级手册](https://github.com/{REPO}/blob/{version}/docs/offline-install.md) · "
                  f"[发行索引]({prefix}/offline-index.json) · [离线包来源证明]({prefix}/offline-provenance.jsonl)"])
    if (BASE / "storage-index.json").is_file():
        lines.extend(["", "## 紧凑传输和增量升级", "", "使用本版原生 CLI 的 offline unpack 命令校验并还原完整包。",
                      "仅持有原始 v0.5.1 完整包的同架构 SQLite 实例可选 offline apply-delta。",
                      f"[v2 文件大小、摘要与入口镜像]({prefix}/storage-index.json)"])
    return "\n".join(lines) + "\n"


def remote_assets(endpoint):
    pages = json.loads(gh("api", "--paginate", "--slurp", endpoint + "/assets?per_page=100"))
    return [asset for page in pages for asset in page]


def publish(version):
    assets = inventory(version)
    Path("release-notes.md").write_text(notes(version))
    current = ensure_release(version)
    release_id = current["id"]
    endpoint = f"{RELEASES}/{release_id}"
    for attempt in range(3):
        current = json.loads(gh("api", endpoint))
        if current["tag_name"] != version:
            raise ValueError("Draft changed tag")
        stale, missing = plan(assets, remote_assets(endpoint), current["draft"])
        if not current["draft"]:
            print("Published release already matches all assets")
            return
        if not missing:
            break
        for asset_id in stale:
            if not json.loads(gh("api", endpoint))["draft"]:
                raise ValueError("Draft changed during retry")
            gh("api", "--method", "DELETE", f"{RELEASES}/assets/{asset_id}")
        try:
            gh("release", "upload", version, *(str(BASE / name) for name in missing))
        except subprocess.CalledProcessError:
            print(f"Upload attempt {attempt + 1} interrupted, checking draft before retry", flush=True)
            time.sleep(5 * (attempt + 1))
    current = json.loads(gh("api", endpoint))
    plan(assets, remote_assets(endpoint), False)
    if current["tag_name"] != version or not current["draft"]:
        raise ValueError("Draft changed before promotion")
    options = ["--draft=false"]
    if "-" in version:
        options.extend(["--prerelease", "--latest=false"])
    else:
        stable = [r for r in releases() if not r["draft"] and not r["prerelease"]]
        promote = all(version_key(version) > version_key(r["tag_name"]) for r in stable)
        options.append(f"--latest={str(promote).lower()}")
    gh("release", "edit", version, *options)
    result = json.loads(gh("api", endpoint))
    if result["draft"] or result["tag_name"] != version:
        raise ValueError("Promotion failed")
    plan(assets, remote_assets(endpoint), False)


if __name__ == "__main__":
    tag = os.environ["VERSION"]
    version_key(tag)
    if os.environ["GITHUB_REPOSITORY"] != REPO or os.environ["GITHUB_REF"] != "refs/tags/" + tag:
        raise ValueError("Only the project tag workflow can publish")
    if sys.argv[1:] == ["index"]:
        index(tag, os.environ["GITHUB_SHA"])
    elif sys.argv[1:] == ["publish"]:
        publish(tag)
    else:
        raise SystemExit("Expected index or publish")
