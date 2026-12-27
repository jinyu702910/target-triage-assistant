"""Release gate for current-version labels, files, launchers, and generated pages."""
from __future__ import annotations

import re
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
WORKSPACE = ROOT.parent
VERSION_FILE = ROOT / "VERSION"


def read(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8")
    except FileNotFoundError:
        failures.append(f"缺少文件：{path}")
        return ""


def require_file(path: Path) -> None:
    if not path.is_file():
        failures.append(f"缺少当前版本交付：{path}")


def require_text(path: Path, expected: str, label: str) -> None:
    if expected not in read(path):
        failures.append(f"{label} 未包含预期文字 {expected!r}：{path}")


def require_regex(path: Path, pattern: str, label: str) -> None:
    if not re.search(pattern, read(path), flags=re.MULTILINE):
        failures.append(f"{label} 未通过规则 {pattern!r}：{path}")


failures: list[str] = []
version = read(VERSION_FILE).strip()
if not re.fullmatch(r"[0-9]+[.][0-9]+", version):
    failures.append(f"VERSION 格式必须类似 3.6，当前为 {version!r}")

app = ROOT / "app.py"
template = ROOT / "widget_template.html"
offline = ROOT / "靶点梳理助手_离线演示.html"
builder = ROOT / "experiments" / "build_demo_v2.py"
report_builder = ROOT / "experiments" / "build_presenter_report.py"

# 自动版本源和运行接口。
require_text(app, 'APP_VERSION = (ROOT / "VERSION")', "app.py 应读取 VERSION")
require_text(app, '"platform_version":APP_VERSION', "健康接口应返回 APP_VERSION")
require_text(builder, "APP_VERSION", "离线页构建脚本应读取统一版本")
require_text(builder, '.replace("__APP_VERSION__", APP_VERSION)', "离线页构建脚本应替换版本占位符")

# 模板与生成后的实际页面。
template_text = read(template)
if template_text.count("__APP_VERSION__") < 4:
    failures.append("widget_template.html 中版本占位符少于 4 处，可能遗漏标题、导航、品牌或页脚")
if re.search(r"(?:研究空间|Research workspace|研究演示|<footer>)[^<]{0,80}v[0-9]+[.][0-9]+", template_text):
    failures.append("widget_template.html 仍有硬编码的用户可见版本号")
require_text(offline, f"靶点梳理助手 · 研究空间 v{version}", "离线页标题")
require_text(offline, f"Research workspace · v{version}", "离线页导航版本")
require_text(offline, f"研究演示 · v{version}", "离线页品牌版本")
require_text(offline, f"<footer>v{version} ·", "离线页页脚版本")
if "__APP_VERSION__" in read(offline):
    failures.append("离线页仍含 __APP_VERSION__，请重新运行 build_demo_v2.py")

# 四个启动入口必须读取 VERSION，不再手写版本号。
for name in ("一键启动.cmd", "一键演示.cmd", "一键评测.cmd"):
    path = ROOT / name
    require_text(path, "VERSION", f"{name} 应读取 VERSION")
    require_text(path, "%APP_VERSION%", f"{name} 应展示统一版本")
    if re.search(r"v[0-9]+[.][0-9]+", read(path)):
        failures.append(f"{name} 仍有硬编码版本号")
require_text(ROOT / "一键启动.sh", "VERSION", "一键启动.sh 应读取 VERSION")
require_text(ROOT / "一键启动.sh", "$APP_VERSION", "一键启动.sh 应展示统一版本")

# 深度挖掘的当前版本文档与交付文件。
require_text(WORKSPACE / "00_项目文件索引.md", f"当前交付版本为 **v{version}**", "项目文件索引")
require_text(ROOT / "AGENTS.md", f"当前版本：**v{version}**", "AGENTS 接手指南")
require_regex(ROOT / "README.md", rf"^# 当前版本 v{re.escape(version)}$", "README 当前版本标题")
require_file(WORKSPACE / f"项目交接_v{version}.md")
require_text(WORKSPACE / "Codex接手说明.md", f"当前版本 **v{version}**", "Codex 接手说明")
require_file(WORKSPACE / f"靶点梳理助手_v{version}_项目书.docx")
require_file(WORKSPACE / f"靶点梳理助手_v{version}_路演汇报.html")
require_file(WORKSPACE / f"靶点梳理助手_v{version}_全局实验报告_汇报讲解版.html")
require_text(WORKSPACE / f"靶点梳理助手_v{version}_路演汇报.html", f"v{version}", "当前路演")
require_text(WORKSPACE / f"靶点梳理助手_v{version}_全局实验报告_汇报讲解版.html", f"产品 v{version}", "当前全局报告")
require_text(report_builder, "APP_VERSION", "全局报告构建脚本应读取 VERSION")
require_text(report_builder, "v{APP_VERSION}", "全局报告输出文件名应使用统一版本")

# 根目录不应混入其他版本的当前交付；历史版本必须在归档目录。
root_versioned = re.compile(r"^靶点梳理助手_v([0-9]+[.][0-9]+)_")
for path in WORKSPACE.iterdir():
    match = root_versioned.match(path.name)
    if match and match.group(1) != version:
        failures.append(f"根目录发现非当前版本交付，请移入归档：{path.name}")

if failures:
    print(f"版本一致性检查失败（VERSION={version or '空'}）：")
    for index, failure in enumerate(failures, 1):
        print(f"  {index}. {failure}")
    sys.exit(1)

print(f"版本一致性检查通过：v{version}")
print("已检查健康接口、页面模板、离线生成页、启动入口、报告构建、接手文档和根目录交付文件。")
