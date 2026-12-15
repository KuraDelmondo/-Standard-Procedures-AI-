# -*- coding: utf-8 -*-
"""
《Standard Procedures》简体中文汉化补丁 —— 自动安装 / 校验 / 回滚 / 恢复脚本
================================================================================

运行方式（任选其一，需 Python 3.8+，仅使用标准库）：

  1) 自动识别游戏目录并安装（推荐，双击 install_zh_patch.bat 亦可）：
         python install_zh_patch.py

  2) 手动指定游戏目录（目录内含 Standard_Procedures.exe 与 Standard_Procedures.pck）：
         python install_zh_patch.py --game-dir "E:\\SteamLibrary\\steamapps\\common\\Standard Procedures"

  3) 仅校验当前安装状态 / 补丁文件完整性：
         python install_zh_patch.py --verify

  4) 恢复原版（从安装前的备份还原 Standard_Procedures.pck）：
         python install_zh_patch.py --restore
         python install_zh_patch.py --restore --game-dir "...."

  5) 查看安装状态与备份信息：
         python install_zh_patch.py --status

  6) 游戏已更新导致原版 pck 哈希不符时，强制覆盖（不推荐，可能造成版本不匹配）：
         python install_zh_patch.py --force

工作流程：
  [识别目录] → [检查 exe / pck / 补丁 pck] → [备份原版 pck 并校验 SHA-256]
  → [写入临时文件并校验] → [原子替换 Standard_Procedures.pck] → [安装后再次校验]
  任意一步失败都会自动删除临时文件；若替换后校验失败，会自动用备份回滚。

说明：
  * 汉化通过整体替换 Standard_Procedures.pck 实现；新 pck 仅修改了 project.binary
    （追加 ZhPatch 自动加载项）并新增 4 个文件，其余 11341 个原始文件字节保持不变。
  * 原版备份保存在游戏目录下：
        Standard_Procedures.pck.zh_backup   （原版 pck 完整副本）
        zh_patch_backup.json               （备份/安装校验清单）
  * 脚本不会修改游戏 exe、dll 或 Steam 文件。
"""

import argparse
import datetime
import hashlib
import json
import os
import re
import shutil
import sys
import tempfile

# ----------------------------------------------------------------------------
# 版本与校验常量（与随包分发的 Standard_Procedures.pck 对应）
# ----------------------------------------------------------------------------
PATCH_VERSION = "1.0.0"
ORIGINAL_PCK_SIZE = 318027452
ORIGINAL_PCK_SHA256 = "d8880c7f69c4cbe7376b381c3f7fbb122ebebfd95bbbbb8f36be4c7f4154839f"
PATCHED_PCK_SIZE = 326447528
PATCHED_PCK_SHA256 = "4c7caeb5f9137d27d2be5e052363c308caf63204d778713c350c722aeeb8c989"

GAME_EXE = "Standard_Procedures.exe"
GAME_PCK = "Standard_Procedures.pck"
PATCH_PCK = "Standard_Procedures.pck"          # 随脚本分发的已汉化 pck
BACKUP_SUFFIX = ".zh_backup"
META_NAME = "zh_patch_backup.json"
GAME_FOLDER = "Standard Procedures"

# 新 pck 相对原版新增/修改的文件清单（供输出与校验）
PATCHED_FILES = [
    ("修改", "project.binary", "在 autoload/SaveSystem 后追加 autoload/ZhPatch → *res://zh_patch.gd；条目数 146 → 147"),
    ("新增", "zh_patch.gd", "自动加载脚本：注册 zh_CN 翻译、动态句式规则与中文字体回退"),
    ("新增", "zh_patch/zh_translations.json", "简体中文静态词典（1152 条，UTF-8）"),
    ("新增", "zh_patch/zh_patterns.json", "动态文本正则翻译规则（109 条，用于 FPS、音量、大厅提示、按键提示等）"),
    ("新增", "zh_patch/zh_font.otf", "内置回退字体 Noto Sans SC Regular（SIL OFL 1.1，防止缺字/豆腐块）"),
]


def out(msg=""):
    try:
        sys.stdout.write(str(msg) + "\n")
    except UnicodeEncodeError:
        sys.stdout.write(str(msg).encode("utf-8", "replace").decode("ascii", "replace") + "\n")
    sys.stdout.flush()


def sha256_file(path, bufsize=8 * 1024 * 1024):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while True:
            b = f.read(bufsize)
            if not b:
                break
            h.update(b)
    return h.hexdigest()


def now_iso():
    return datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def script_dir():
    return os.path.dirname(os.path.abspath(__file__))


# ----------------------------------------------------------------------------
# 自动识别游戏目录
# ----------------------------------------------------------------------------
def _steam_libraries_from_registry():
    dirs = []
    roots = []
    try:
        import winreg  # type: ignore
        for hive, key in [
            (winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam"),
            (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node\Valve\Steam"),
            (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Valve\Steam"),
        ]:
            try:
                with winreg.OpenKey(hive, key) as k:
                    for name in ("SteamPath", "InstallPath"):
                        try:
                            v, _ = winreg.QueryValueEx(k, name)
                            if v:
                                roots.append(os.path.normpath(str(v)))
                        except OSError:
                            pass
            except OSError:
                pass
    except Exception:
        pass
    # 常见默认位置
    roots += [
        r"C:\Program Files (x86)\Steam",
        r"C:\Program Files\Steam",
        r"D:\Steam",
        r"E:\Steam",
        r"D:\SteamLibrary",
        r"E:\SteamLibrary",
        r"F:\SteamLibrary",
        r"D:\Games\SteamLibrary",
        r"E:\Games\SteamLibrary",
    ]
    seen = set()
    for r in roots:
        r = os.path.abspath(r)
        if r in seen:
            continue
        seen.add(r)
        # Steam 根目录下的 libraryfolders.vdf
        for vdf in (os.path.join(r, "steamapps", "libraryfolders.vdf"),
                    os.path.join(r, "config", "libraryfolders.vdf")):
            try:
                txt = open(vdf, "r", encoding="utf-8", errors="ignore").read()
                for m in re.finditer(r'"path"\s+"([^"]+)"', txt):
                    lib = m.group(1).replace("\\\\", "\\")
                    dirs.append(lib)
                # 旧格式："1" "D:\\SteamLibrary"
                for m in re.finditer(r'^\s*"\d+"\s+"([A-Za-z]:[^"]+)"', txt, re.M):
                    dirs.append(m.group(1).replace("\\\\", "\\"))
            except OSError:
                pass
        dirs.append(r)
    # 环境变量中可能的额外盘符
    env = os.environ.get("SP_GAME_DIR")
    if env:
        dirs.insert(0, env)
    result = []
    for d in dirs:
        result.append(os.path.join(d, "steamapps", "common", GAME_FOLDER))
        result.append(os.path.join(d, "common", GAME_FOLDER))
        result.append(d)
    return result


def find_game_dir(explicit=None):
    if explicit:
        d = os.path.abspath(os.path.expanduser(explicit.strip('"').strip("'")))
        if os.path.isfile(os.path.join(d, GAME_PCK)) or os.path.isfile(os.path.join(d, GAME_EXE)):
            return d
        raise SystemExit("[错误] 指定目录中未找到 %s：%s" % (GAME_PCK, d))
    cands = []
    env = os.environ.get("SP_GAME_DIR")
    if env:
        cands.append(env)
    cands += _steam_libraries_from_registry()
    # 脚本所在目录及其相邻目录
    sd = script_dir()
    cands += [sd, os.path.join(sd, GAME_FOLDER), os.path.dirname(sd)]
    seen = set()
    for d in cands:
        if not d:
            continue
        d = os.path.abspath(d)
        if d in seen:
            continue
        seen.add(d)
        if os.path.isfile(os.path.join(d, GAME_EXE)) and os.path.isfile(os.path.join(d, GAME_PCK)):
            return d
    raise SystemExit(
        "[错误] 未能自动识别游戏目录。\n"
        "       请确认游戏已安装，或使用参数手动指定：\n"
        "       python install_zh_patch.py --game-dir \"E:\\SteamLibrary\\steamapps\\common\\Standard Procedures\""
    )


def patch_source_path():
    p = os.path.join(script_dir(), PATCH_PCK)
    if not os.path.isfile(p):
        raise SystemExit("[错误] 未找到随脚本分发的汉化 pck：%s\n       请确保它与安装脚本位于同一目录。" % p)
    return p


def safe_remove(path):
    try:
        if os.path.isfile(path):
            os.remove(path)
    except OSError:
        pass


def read_meta(game_dir):
    p = os.path.join(game_dir, META_NAME)
    try:
        with open(p, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return None


def write_meta(game_dir, meta):
    p = os.path.join(game_dir, META_NAME)
    tmp = p + ".tmp"
    with open(tmp, "w", encoding="utf-8", newline="\n") as f:
        json.dump(meta, f, ensure_ascii=False, indent=2)
    os.replace(tmp, p)


def copy_verify(src, dst, expected_sha, expected_size=None):
    """复制 src→dst（先写 .tmp 再原子替换），并校验大小与 SHA-256。"""
    tmp = dst + ".zh_tmp"
    safe_remove(tmp)
    try:
        h = hashlib.sha256()
        size = 0
        with open(src, "rb") as fi, open(tmp, "wb") as fo:
            while True:
                b = fi.read(8 * 1024 * 1024)
                if not b:
                    break
                fo.write(b)
                h.update(b)
                size += len(b)
            fo.flush()
            os.fsync(fo.fileno())
        if expected_size is not None and size != expected_size:
            raise RuntimeError("大小不符：期望 %d，实际 %d" % (expected_size, size))
        if h.hexdigest() != expected_sha:
            raise RuntimeError("SHA-256 不符：期望 %s，实际 %s" % (expected_sha, h.hexdigest()))
        os.replace(tmp, dst)
    finally:
        safe_remove(tmp)


def check_environment(game_dir, force=False):
    exe = os.path.join(game_dir, GAME_EXE)
    pck = os.path.join(game_dir, GAME_PCK)
    if not os.path.isfile(exe):
        raise SystemExit("[错误] 未找到游戏程序：%s" % exe)
    if not os.path.isfile(pck):
        raise SystemExit("[错误] 未找到游戏资源包：%s" % pck)
    size = os.path.getsize(pck)
    sha = sha256_file(pck)
    if size == PATCHED_PCK_SIZE and sha == PATCHED_PCK_SHA256:
        return "installed", size, sha
    if size == ORIGINAL_PCK_SIZE and sha == ORIGINAL_PCK_SHA256:
        return "original", size, sha
    if force:
        return "other", size, sha
    raise SystemExit(
        "[错误] 当前 Standard_Procedures.pck 与补丁对应的原版不一致。\n"
        "       当前大小=%d SHA-256=%s\n"
        "       期望原版大小=%d SHA-256=%s\n"
        "       可能是游戏已更新或文件被其它补丁修改。为避免破坏游戏，安装已中止。\n"
        "       如确认仍要覆盖，可添加 --force 参数（不推荐）。" % (size, sha, ORIGINAL_PCK_SIZE, ORIGINAL_PCK_SHA256)
    )


def do_install(game_dir, force=False):
    exe = os.path.join(game_dir, GAME_EXE)
    pck = os.path.join(game_dir, GAME_PCK)
    backup = pck + BACKUP_SUFFIX
    meta = read_meta(game_dir) or {}

    out("== 《Standard Procedures》简体中文汉化补丁 v%s ==" % PATCH_VERSION)
    out("游戏目录：%s" % game_dir)

    # 1. 校验补丁源文件
    src = patch_source_path()
    out("[1/6] 校验补丁文件 ...")
    src_sha = sha256_file(src)
    src_size = os.path.getsize(src)
    if src_size != PATCHED_PCK_SIZE or src_sha != PATCHED_PCK_SHA256:
        raise SystemExit("[错误] 补丁 pck 校验失败（文件可能损坏）：\n       %s\n       SHA-256=%s" % (src, src_sha))
    out("      补丁 pck 完整（%d 字节，SHA-256 校验通过）" % src_size)

    # 2. 校验当前环境
    out("[2/6] 检查游戏目录与当前版本 ...")
    state, cur_size, cur_sha = check_environment(game_dir, force)
    if state == "installed":
        out("      检测到当前已安装本汉化补丁（SHA-256 一致），无需重复安装。")
        out("      如需恢复原版，请运行：python install_zh_patch.py --restore")
        return 0
    if state == "original":
        out("      当前为原版 pck（%d 字节，SHA-256 校验通过）" % cur_size)
    else:
        out("      [警告] 当前 pck 非已知原版（已使用 --force），将直接覆盖；备份会保存当前文件。")

    # 3. 备份原版
    out("[3/6] 备份原版资源包 ...")
    backup_ok = False
    if os.path.isfile(backup) and meta.get("backup_sha256"):
        if os.path.getsize(backup) == meta.get("backup_size") and sha256_file(backup) == meta.get("backup_sha256"):
            backup_ok = True
            out("      已存在校验有效的原版备份，直接复用：%s" % backup)
    if not backup_ok:
        # 若已有旧备份但来源不是当前原版，仍以当前文件重新备份
        copy_verify(pck, backup, cur_sha, cur_size)
        meta = {
            "patch_version": PATCH_VERSION,
            "game_dir": game_dir,
            "backup_file": os.path.basename(backup),
            "backup_size": cur_size,
            "backup_sha256": cur_sha,
            "patched_size": PATCHED_PCK_SIZE,
            "patched_sha256": PATCHED_PCK_SHA256,
            "backed_up_at": now_iso(),
            "state": "backed_up",
        }
        write_meta(game_dir, meta)
        out("      已备份并校验：%s" % backup)
    else:
        meta["game_dir"] = game_dir
        meta["patch_version"] = PATCH_VERSION
        meta["patched_size"] = PATCHED_PCK_SIZE
        meta["patched_sha256"] = PATCHED_PCK_SHA256
        write_meta(game_dir, meta)

    # 4. 应用到游戏目录
    out("[4/6] 写入汉化资源包 ...")
    try:
        copy_verify(src, pck, PATCHED_PCK_SHA256, PATCHED_PCK_SIZE)
    except Exception as e:
        out("      [失败] 写入汉化资源包出错：%s" % e)
        # 回滚
        if backup_ok and os.path.isfile(backup):
            out("      正在从备份回滚 ...")
            try:
                bsha = sha256_file(backup)
                bsize = os.path.getsize(backup)
                copy_verify(backup, pck, bsha, bsize)
                out("      已回滚到安装前状态。")
            except Exception as e2:
                raise SystemExit("[严重] 回滚失败：%s\n       请手动把 %s 复制为 %s。" % (e2, backup, pck))
        raise SystemExit(1)

    # 5. 安装后校验
    out("[5/6] 安装后校验 ...")
    try:
        inst_sha = sha256_file(pck)
        inst_size = os.path.getsize(pck)
        if inst_size != PATCHED_PCK_SIZE or inst_sha != PATCHED_PCK_SHA256:
            raise RuntimeError("安装后文件校验不一致")
    except Exception as e:
        out("      [失败] 安装后校验失败：%s，正在回滚 ..." % e)
        bsha = sha256_file(backup)
        copy_verify(backup, pck, bsha, os.path.getsize(backup))
        raise SystemExit("[错误] 已自动回滚到原版，安装未完成。")
    meta["state"] = "installed"
    meta["installed_at"] = now_iso()
    write_meta(game_dir, meta)
    out("      校验通过：大小=%d，SHA-256=%s" % (inst_size, inst_sha[:16] + "..."))

    # 6. 输出文件清单
    out("[6/6] 安装完成！新增/修改的 pck 内文件：")
    for kind, path, desc in PATCHED_FILES:
        out("      [%s] %-34s %s" % (kind, path, desc))
    out("")
    out("备份位置：%s" % backup)
    out("启动游戏即可生效（界面、菜单、提示、字幕、剧情文本均为简体中文）。")
    out("如需恢复原版：python install_zh_patch.py --restore")
    return 0


def do_restore(game_dir):
    pck = os.path.join(game_dir, GAME_PCK)
    backup = pck + BACKUP_SUFFIX
    meta = read_meta(game_dir) or {}
    out("== 《Standard Procedures》简体中文汉化补丁 —— 恢复原版 ==")
    out("游戏目录：%s" % game_dir)
    if not os.path.isfile(backup):
        raise SystemExit("[错误] 未找到原版备份：%s\n       无法恢复。若游戏为 Steam 版，可在 Steam 中验证游戏文件完整性。" % backup)
    bsha = sha256_file(backup)
    bsize = os.path.getsize(backup)
    expect = meta.get("backup_sha256") or ORIGINAL_PCK_SHA256
    out("[1/3] 校验备份文件 ...")
    if bsha != expect:
        raise SystemExit("[错误] 备份文件校验失败（期望 %s，实际 %s），已中止恢复。" % (expect, bsha))
    out("      备份有效（%d 字节，SHA-256 校验通过）" % bsize)
    if os.path.isfile(pck) and os.path.getsize(pck) == bsize and sha256_file(pck) == bsha:
        out("[2/3] 当前 pck 已经是原版，无需恢复。")
        return 0
    out("[2/3] 还原 Standard_Procedures.pck ...")
    try:
        copy_verify(backup, pck, bsha, bsize)
    except Exception as e:
        raise SystemExit("[错误] 恢复失败：%s" % e)
    out("[3/3] 校验还原结果 ...")
    if sha256_file(pck) != bsha:
        raise SystemExit("[错误] 还原后校验不一致，请手动检查。")
    meta["state"] = "restored"
    meta["restored_at"] = now_iso()
    write_meta(game_dir, meta)
    out("已恢复为原版游戏。备份仍保留在：%s" % backup)
    return 0


def do_verify(game_dir):
    pck = os.path.join(game_dir, GAME_PCK)
    src = patch_source_path()
    out("== 校验 ==")
    out("游戏目录：%s" % game_dir)
    cur_sha = sha256_file(pck)
    cur_size = os.path.getsize(pck)
    src_sha = sha256_file(src)
    out("当前 pck：%d 字节  SHA-256=%s" % (cur_size, cur_sha))
    out("随包补丁：%d 字节  SHA-256=%s  (%s)" % (os.path.getsize(src), src_sha, "有效" if src_sha == PATCHED_PCK_SHA256 else "损坏"))
    if cur_sha == PATCHED_PCK_SHA256:
        out("状态：已安装汉化补丁，文件校验通过。")
        return 0
    if cur_sha == ORIGINAL_PCK_SHA256:
        out("状态：当前为原版，尚未安装汉化补丁。")
        return 2
    out("状态：当前 pck 既不是已知原版也不是本补丁（可能是游戏更新或其它修改）。")
    return 3


def do_status(game_dir):
    pck = os.path.join(game_dir, GAME_PCK)
    backup = pck + BACKUP_SUFFIX
    meta = read_meta(game_dir)
    out("== 状态 ==")
    out("游戏目录：%s" % game_dir)
    out("当前 pck 大小：%d" % os.path.getsize(pck))
    out("原版备份存在：%s" % ("是" if os.path.isfile(backup) else "否"))
    if meta:
        out("安装清单：")
        for k in ("patch_version", "state", "backed_up_at", "installed_at", "restored_at", "backup_sha256", "patched_sha256"):
            if k in meta:
                out("  %-16s %s" % (k, meta[k]))
    if os.path.isfile(pck):
        sha = sha256_file(pck)
        if sha == PATCHED_PCK_SHA256:
            out("当前状态：汉化补丁已安装（校验通过）")
        elif sha == ORIGINAL_PCK_SHA256:
            out("当前状态：原版")
        else:
            out("当前状态：未知（SHA-256=%s）" % sha)
    return 0


def main():
    ap = argparse.ArgumentParser(
        description="《Standard Procedures》简体中文汉化补丁安装/恢复脚本",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="示例：\n"
               "  python install_zh_patch.py\n"
               "  python install_zh_patch.py --game-dir \"E:\\SteamLibrary\\steamapps\\common\\Standard Procedures\"\n"
               "  python install_zh_patch.py --verify\n"
               "  python install_zh_patch.py --restore\n",
    )
    ap.add_argument("--game-dir", "-d", help="手动指定游戏目录（含 Standard_Procedures.exe）")
    ap.add_argument("--restore", action="store_true", help="从备份恢复原版")
    ap.add_argument("--verify", action="store_true", help="只校验补丁与安装状态")
    ap.add_argument("--status", action="store_true", help="查看安装状态与备份信息")
    ap.add_argument("--force", action="store_true", help="允许覆盖非已知原版的 pck（不推荐）")
    args = ap.parse_args()

    game_dir = find_game_dir(args.game_dir)
    if args.restore:
        return do_restore(game_dir)
    if args.verify:
        return do_verify(game_dir)
    if args.status:
        return do_status(game_dir)
    return do_install(game_dir, force=args.force)


if __name__ == "__main__":
    sys.exit(main() or 0)
