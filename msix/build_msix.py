"""마이크로소프트 스토어에 올릴 MSIX 꾸러미를 만든다.

순서: exe(exe_만들기.bat 로 만든 것) + 아이콘 + 설명서(AppxManifest) → resources.pri → .msix
스토어에 올리는 꾸러미는 서명하지 않는다(스토어가 마이크로소프트 이름으로 서명해 준다).

필요한 도구(makeappx·makepri)는 처음 실행할 때 NuGet 의 공식 묶음
Microsoft.Windows.SDK.BuildTools 를 msix/.tools 에 받아 쓴다(시스템에 설치하지 않음).
"""

from __future__ import annotations

import configparser
import re
import shutil
import subprocess
import sys
import urllib.request
import zipfile
from pathlib import Path
from xml.sax.saxutils import escape

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
TOOLS = HERE / ".tools"
OUT = HERE / "out"
LAYOUT = OUT / "layout"
SDK_VERSION = "10.0.28000.3231"
EXE = ROOT / "exe" / "PDF가리기.exe"


def fail(msg: str) -> None:
    print(f"\n[중단] {msg}")
    sys.exit(1)


def tool(name: str) -> Path:
    found = sorted(TOOLS.glob(f"sdk/bin/*/x64/{name}"))
    if found:
        return found[-1]
    print("포장 도구를 처음 받습니다(약 22MB, 한 번만)...")
    TOOLS.mkdir(parents=True, exist_ok=True)
    url = ("https://api.nuget.org/v3-flatcontainer/microsoft.windows.sdk.buildtools/"
           f"{SDK_VERSION}/microsoft.windows.sdk.buildtools.{SDK_VERSION}.nupkg")
    pkg = TOOLS / "buildtools.zip"
    urllib.request.urlretrieve(url, pkg)
    with zipfile.ZipFile(pkg) as z:
        z.extractall(TOOLS / "sdk")
    pkg.unlink()
    found = sorted(TOOLS.glob(f"sdk/bin/*/x64/{name}"))
    if not found:
        fail(f"{name} 을(를) 찾지 못했습니다.")
    return found[-1]


def run(args: list) -> None:
    r = subprocess.run([str(a) for a in args], capture_output=True, text=True, encoding="utf-8", errors="replace")
    if r.returncode != 0:
        print(r.stdout[-3000:], r.stderr[-3000:])
        fail(f"{Path(args[0]).name} 이(가) 실패했습니다.")


def read_version() -> str:
    text = (ROOT / "version_info.txt").read_text(encoding="utf-8")
    m = re.search(r"StringStruct\('FileVersion',\s*'(\d+)\.(\d+)\.(\d+)'\)", text)
    if not m:
        fail("version_info.txt 에서 FileVersion 을 찾지 못했습니다.")
    return f"{m[1]}.{m[2]}.{m[3]}.0"        # 스토어는 마지막 자리가 0 이어야 한다


def main() -> None:
    if not EXE.exists():
        fail("exe 가 없습니다. 먼저 exe_만들기.bat 를 실행하세요.")
    newest_src = max(p.stat().st_mtime for p in ROOT.glob("*.py"))
    if newest_src > EXE.stat().st_mtime:
        print("※ 주의: 코드가 exe 보다 나중에 고쳐졌습니다. exe_만들기.bat 로 exe 를 먼저 새로 만드는 것이 좋습니다.")

    cfg = configparser.ConfigParser()
    cfg.read(HERE / "store_identity.ini", encoding="utf-8")
    ident = cfg["identity"]
    version = read_version()
    values = {
        "IDENTITY_NAME": ident["identity_name"].strip(),
        "PUBLISHER": ident["publisher"].strip(),
        "PUBLISHER_DISPLAY_NAME": ident["publisher_display_name"].strip(),
        "DISPLAY_NAME": ident["display_name"].strip(),
        "VERSION": version,
    }
    test_identity = "LocalTest" in values["IDENTITY_NAME"]

    # 1. 꾸러미 안에 들어갈 파일 늘어놓기
    shutil.rmtree(LAYOUT, ignore_errors=True)
    (LAYOUT / "Assets").mkdir(parents=True)
    shutil.copy2(EXE, LAYOUT / "pdf-blackout.exe")
    for png in (HERE / "Assets").glob("*.png"):
        shutil.copy2(png, LAYOUT / "Assets" / png.name)
    manifest = (HERE / "AppxManifest.template.xml").read_text(encoding="utf-8")
    for key, val in values.items():
        manifest = manifest.replace("{" + key + "}", escape(val, {'"': "&quot;"}))
    if "{" in re.sub(r"<!--.*?-->", "", manifest, flags=re.S):
        fail("설명서에 채우지 못한 {값}이 남았습니다.")
    (LAYOUT / "AppxManifest.xml").write_text(manifest, encoding="utf-8")

    # 2. 아이콘 크기별 파일(scale-100/200 등)을 고르는 resources.pri
    makepri = tool("makepri.exe")
    cfgxml = OUT / "priconfig.xml"
    run([makepri, "createconfig", "/cf", cfgxml, "/dq", "ko-KR", "/pv", "10.0.0", "/o"])
    # 꾸러미 하나에 다 넣으므로, 크기·언어별로 pri 를 나누지 않게 한다
    text = cfgxml.read_text(encoding="utf-8")
    cfgxml.write_text(re.sub(r"\s*<packaging>.*?</packaging>", "", text, flags=re.S), encoding="utf-8")
    run([makepri, "new", "/pr", LAYOUT, "/cf", cfgxml, "/mn", LAYOUT / "AppxManifest.xml",
         "/of", LAYOUT / "resources.pri", "/o"])

    # 3. 꾸러미 만들기
    suffix = "_시험용" if test_identity else ""
    msix = OUT / f"pdf-blackout_{version}_x64{suffix}.msix"
    run([tool("makeappx.exe"), "pack", "/d", LAYOUT, "/p", msix, "/o"])

    mb = msix.stat().st_size / 1024 / 1024
    print(f"\n완료: {msix}  ({mb:.1f}MB, 판 {version})")
    if test_identity:
        print("※ 지금은 임시 식별 정보로 만든 시험용 꾸러미입니다.\n"
              "  스토어에 올리려면 msix/store_identity.ini 에 파트너 센터의 값을 넣고 다시 만드세요.")


if __name__ == "__main__":
    main()
