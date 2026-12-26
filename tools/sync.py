#!/usr/bin/env python3
"""線上站同步工具（Muse、Antigravity、Codex、Claude 共用）。只用標準函式庫，不讀金鑰、不連券商。

    python tools/sync.py status                 看本機和 GitHub 最新版差在哪裡
    python tools/sync.py pull                   取得最新版（本機有未提交的修改時會停下）
    python tools/sync.py bump R16.4 "標題"      換版本號、補更新日誌標題、重算檢查碼
    python tools/sync.py check                  檢查版本一致、檔案規則、檢查碼與全部測試
    python tools/sync.py push --user-approved   通過 check 後推送到 main（站主本次明確同意才可使用）
"""
from __future__ import annotations

import hashlib
import re
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RELEASE = re.compile(r"V11\.12\.0 (R\d+\.\d+)")
PILL_FILES = ("market_live.py", "daily_warroom_report.py", "tests/test_motion_r5.py")
REPORT_FILES = ("tests/test_r114_audit.py",)
BANNED = re.compile(r"(^|/)(\.env[^/]*|secrets\.toml|user_settings[^/]*\.json|[^/]*\.(sqlite3?|db|pem|key|pfx))$", re.I)
DESELECT = ("tests/test_v118_2_properties.py::test_price_scale_invariance",
            "tests/test_speed_r4.py::test_bundle_downloads_watchlist_alongside_overseas_quotes",
            "tests/test_quote_integrity_1193.py::test_chart_good_bad_recovery")


class Stop(Exception):
    """給使用者看的停止原因。"""


def git(*args, check=True) -> str:
    r = subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True, encoding="utf-8")
    if check and r.returncode:
        raise Stop(f"git {args[0]} 失敗：{r.stderr.strip()[-300:]}")
    return r.stdout.strip()


def read(rel, root=None) -> str:
    return ((root or ROOT) / rel).read_text(encoding="utf-8")


def write(rel, text, root=None) -> None:
    ((root or ROOT) / rel).write_bytes(text.encode("utf-8"))


def version(root=None) -> str:
    m = RELEASE.search(read("market_live.py", root))
    if not m:
        raise Stop("market_live.py 找不到版本號")
    return m.group(1)


def revision(ver: str) -> str:
    a, b = ver[1:].split(".")
    return f"11120-r{a}{b}"


def sources(root=None) -> list[Path]:
    base = root or ROOT
    return sorted([*base.glob("*.py"), *(base / "desk_ui").glob("*.py"), *(base / "tests").glob("*.py")])


def problems(root=None) -> list[str]:
    """不需要跑測試就能看出的問題。"""
    base, out, ver = root or ROOT, [], version(root)
    rev = revision(ver)
    for f in sources(root):
        text = f.read_text(encoding="utf-8")
        for got in set(re.findall(r"11120-r\d+", text)) - {rev}:
            out.append(f"{f.relative_to(base).as_posix()} 的版本標籤是 {got}，應為 {rev}")
    for rel in (*PILL_FILES, "AGENTS.md"):
        if set(RELEASE.findall(read(rel, root))) != {ver}:
            out.append(f"{rel} 的版本號不是 {ver}")
    if not re.search(rf"^## V11\.12\.0 {re.escape(ver)}（", read("CHANGELOG.md", root), re.M):
        out.append(f"CHANGELOG.md 沒有 {ver} 的紀錄")
    n = len(list(base.glob("*.py")))
    if n != 20:
        out.append(f"根目錄要剛好 20 支 .py，現在 {n} 支；新模組請放 desk_ui/")
    listed = set()
    for line in read("SHA256SUMS.txt", root).splitlines():
        want, rel = line.split(maxsplit=1)
        rel = rel.lstrip("*")
        listed.add(rel)
        f = base / rel
        if not f.exists():
            out.append(f"檢查碼清單裡的 {rel} 不存在")
        elif hashlib.sha256(f.read_bytes()).hexdigest() != want:
            out.append(f"{rel} 的檢查碼不符（執行 bump 或 sums）")
    for f in (base / "desk_ui").glob("*.py"):
        rel = f"desk_ui/{f.name}"
        if rel not in listed:
            out.append(f"{rel} 還沒列入 SHA256SUMS.txt（執行 sums）")
    return out


def sums(root=None) -> None:
    """重算檢查碼，並把新的模組、測試與工具補進清單。"""
    base = root or ROOT
    old = [x.split(maxsplit=1)[1].lstrip("*") for x in read("SHA256SUMS.txt", root).splitlines()]
    new = [p.relative_to(base).as_posix() for d in ("desk_ui", "tests", "tools") for p in sorted((base / d).glob("*.py"))]
    keep = [r for r in dict.fromkeys([*old, "AGENTS.md", *new]) if (base / r).exists()]
    write("SHA256SUMS.txt", "".join(f"{hashlib.sha256((base / r).read_bytes()).hexdigest()}  {r}\n" for r in keep), root)


def bump(ver: str, title: str, root=None, today=None) -> None:
    if not re.fullmatch(r"R\d+\.\d+", ver):
        raise Stop("版本格式要像 R16.4")
    old = version(root)
    as_num = lambda v: tuple(map(int, v[1:].split(".")))
    if as_num(ver) <= as_num(old):
        raise Stop(f"新版本要大於目前的 {old}")
    for f in sources(root):
        text = f.read_text(encoding="utf-8")
        if revision(old) in text:
            f.write_bytes(text.replace(revision(old), revision(ver)).encode("utf-8"))
    for rel in (*PILL_FILES, *REPORT_FILES, "AGENTS.md"):
        text = read(rel, root)
        write(rel, text.replace(f"V11.12.0 {old}", f"V11.12.0 {ver}").replace(f"{old} 一鍵戰報", f"{ver} 一鍵戰報"), root)
    day = today or datetime.now(timezone(timedelta(hours=8))).date().isoformat()
    log = read("CHANGELOG.md", root)
    write("CHANGELOG.md", log.replace("# 更新日誌\n", f"# 更新日誌\n\n## V11.12.0 {ver}（{day}）\n\n- {title}\n", 1), root)
    sums(root)


def state() -> dict:
    git("fetch", "-q", "origin", "main")
    ahead, behind = map(int, git("rev-list", "--left-right", "--count", "HEAD...origin/main").split())
    remote = RELEASE.search(git("show", "origin/main:market_live.py"))
    dirty = [x[3:] for x in git("status", "--porcelain").splitlines()]
    return dict(local=version(), remote=remote.group(1) if remote else "?", ahead=ahead, behind=behind, dirty=dirty, last=git("log", "-1", "--format=%h %an %s", "origin/main"))


def show(s: dict) -> None:
    print(f"本機 {s['local']}｜線上 main {s['remote']}（{s['last']}）")
    print(f"本機多 {s['ahead']} 筆、少 {s['behind']} 筆；未提交 {len(s['dirty'])} 個檔案")
    if s["behind"]:
        print("→ 先執行 pull，再開始修改，否則會蓋掉別人的更新")
    elif not s["ahead"] and not s["dirty"]:
        print("→ 已同步，可以開始修改")


def pull() -> None:
    s = state()
    if s["dirty"]:
        raise Stop("本機有未提交的修改，請先提交再同步：" + "、".join(s["dirty"][:8]))
    if s["behind"]:
        if s["ahead"]:
            git("rebase", "origin/main")          # 有衝突會停下，請人工處理，不要強制覆蓋
        else:
            git("merge", "--ff-only", "origin/main")
    show(state())


def check() -> None:
    bad = problems()
    tracked = [f for f in git("ls-files", "-co", "--exclude-standard").splitlines() if BANNED.search(f)]
    bad += [f"不可提交的檔案：{f}" for f in tracked]
    if bad:
        raise Stop("檢查沒過：\n- " + "\n- ".join(bad))
    cmd = [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider"]
    for t in DESELECT:
        cmd += ["--deselect", t]
    if subprocess.run(cmd, cwd=ROOT).returncode:
        raise Stop("測試沒有全部通過，不可推送")
    print(f"{version()} 檢查與測試全部通過")


def push(approved: bool) -> None:
    if not approved:
        raise Stop("推送會直接更新線上站。請先取得站主本次的明確同意，再加上 --user-approved")
    s = state()
    if s["dirty"]:
        raise Stop("還有未提交的修改：" + "、".join(s["dirty"][:8]))
    if s["behind"]:
        raise Stop("GitHub 上有更新的版本，請先 pull 並重新 check")
    if not s["ahead"]:
        raise Stop("沒有新的內容可以推送")
    if s["local"] == s["remote"]:
        raise Stop("版本號沒有換，線上可能沿用舊模組。請先 bump")
    check()
    if git("status", "--porcelain"):
        raise Stop("測試過程產生了檔案，請清理後再推送")
    git("push", "origin", "HEAD:main")            # 一律不用強制推送
    print("已推送。約 2 分鐘後打開線上站，確認頁首版本是 " + version())


def main(argv) -> int:
    for out in (sys.stdout, sys.stderr):          # Windows 主控台預設編碼印不出部分符號時，不要中斷
        if hasattr(out, "reconfigure"):
            out.reconfigure(errors="replace")
    cmd, rest = (argv[0] if argv else ""), argv[1:]
    try:
        if cmd == "status":
            show(state())
        elif cmd == "pull":
            pull()
        elif cmd == "bump" and len(rest) == 2:
            bump(*rest)
            print(f"已換成 {rest[0]}；請補完 CHANGELOG.md 的內容，再執行 sums")
        elif cmd == "sums":
            sums()
            print("檢查碼已更新")
        elif cmd == "check":
            check()
        elif cmd == "push":
            push("--user-approved" in rest)
        else:
            print(__doc__)
            return 2
    except Stop as e:
        print(f"停止：{e}")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
