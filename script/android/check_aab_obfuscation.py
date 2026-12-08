#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""检查 Android App Bundle 中 DEX 标识符的混淆占比。

该脚本不依赖 androguard、Android SDK 或 Java，直接读取 AAB 中的 DEX 表。
优先读取有效的 R8 构建元数据，回退结果作为本地估算。
"""
import sys as _pathSys
from pathlib import Path as _Path
_pathSys.path.append(str(_Path(__file__).resolve().parents[1] / "common"))
import PathCompat

import argparse
import hashlib
import html
import json
import re
import struct
import sys
import unicodedata
import zipfile
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path


OBFUSCATED_NAME = re.compile(r"^[A-Za-z_$][A-Za-z0-9_$]*$")
JAVA_KEYWORDS = {
    "id", "in", "is", "to",
    "get", "set", "run", "main", "ok", "on", "of", "do", "io",
}
R8_JSON_PATH = "BUNDLE-METADATA/com.android.tools/r8.json"
MODULE_DEX_ENTRY = re.compile(r"[^/]+/dex/classes(?:[0-9]+)?\.dex")
R8_MIN_PATCH = {(8, 10): 33, (8, 11): 23, (8, 12): 19, (8, 13): 4}
MAPPING_PATH = "BUNDLE-METADATA/com.android.tools.build.obfuscation/proguard.map"
CHINA_TIMEZONE = timezone(timedelta(hours=8))


def read_uleb128(data, offset):
    value = 0
    for shift in range(0, 35, 7):
        if offset >= len(data):
            break
        byte = data[offset]
        offset += 1
        if shift == 28 and byte > 0x0F:
            break
        value |= (byte & 0x7F) << shift
        if byte & 0x80 == 0:
            return value, offset
    raise ValueError("DEX 中发现无效的 ULEB128")


def u32(data, offset):
    return struct.unpack_from("<I", data, offset)[0]


def u16(data, offset):
    return struct.unpack_from("<H", data, offset)[0]


def is_obfuscated_name(name):
    """识别典型 R8/ProGuard 名称，降低常见短业务名的误报。"""
    if not name or not OBFUSCATED_NAME.match(name):
        return False
    if len(name) <= 2:
        return name not in JAVA_KEYWORDS
    if len(name) <= 4 and name.islower() and not any(c in name for c in "aeiou"):
        return True
    # a、b、aa、ab 这类名称是 R8/ProGuard 最常见的输出。
    return len(name) <= 3 and name.islower() and name.isalpha()


def descriptor_to_class_name(descriptor):
    if descriptor.startswith("L") and descriptor.endswith(";"):
        return descriptor[1:-1].replace("/", ".")
    return descriptor


def is_minified_class(item):
    """按 AndroidX AAB 分析器的类名和包名长度规则估算。"""
    package_name, _, class_name = item["owner"].rpartition(".")
    return len(class_name) <= 2 or (
        len(class_name) <= 3 and all(len(part) <= 2 for part in package_name.split("."))
    )


def parse_dex(data, dex_name):
    if len(data) < 0x70 or data[:4] != b"dex\n":
        raise ValueError("不是有效的 DEX 文件")

    string_count, string_offset = u32(data, 0x38), u32(data, 0x3C)
    type_count, type_offset = u32(data, 0x40), u32(data, 0x44)
    field_count, field_offset = u32(data, 0x50), u32(data, 0x54)
    method_count, method_offset = u32(data, 0x58), u32(data, 0x5C)
    class_count, class_offset = u32(data, 0x60), u32(data, 0x64)

    strings = []
    for index in range(string_count):
        offset = u32(data, string_offset + index * 4)
        _, offset = read_uleb128(data, offset)
        end = data.find(b"\0", offset)
        if end < 0:
            raise ValueError("DEX 字符串表损坏")
        strings.append(data[offset:end].decode("utf-8", errors="replace"))

    type_strings = [strings[u32(data, type_offset + i * 4)] for i in range(type_count)]
    fields = []
    for i in range(field_count):
        offset = field_offset + i * 8
        fields.append((u16(data, offset), u32(data, offset + 4)))
    methods = []
    for i in range(method_count):
        offset = method_offset + i * 8
        methods.append((u16(data, offset), u16(data, offset + 2), u32(data, offset + 4)))

    symbols = {"class": [], "method": [], "field": []}
    for i in range(class_count):
        offset = class_offset + i * 32
        class_idx, class_data_offset = u32(data, offset), u32(data, offset + 24)
        descriptor = type_strings[class_idx]
        owner = descriptor_to_class_name(descriptor)
        symbols["class"].append({
            "name": owner.rsplit(".", 1)[-1], "descriptor": descriptor, "owner": owner,
        })
        if not class_data_offset:
            continue

        # 四个成员列表各自从零累加索引，只统计实际定义。
        offset = class_data_offset
        counts = []
        for _ in range(4):
            count, offset = read_uleb128(data, offset)
            counts.append(count)
        for count, category in zip(counts, ("field", "field", "method", "method")):
            member_ids = fields if category == "field" else methods
            member_index = 0
            for _ in range(count):
                delta, offset = read_uleb128(data, offset)
                member_index += delta
                _, offset = read_uleb128(data, offset)  # 访问标志
                if category == "method":
                    _, offset = read_uleb128(data, offset)  # 代码偏移
                entry = member_ids[member_index]
                if entry[0] != class_idx:
                    raise ValueError("DEX 成员定义的所属类不匹配")
                name = strings[entry[-1]]
                if name not in ("<init>", "<clinit>"):
                    symbols[category].append({"name": name, "owner": owner})

    return {
        "name": dex_name,
        "classes": len(symbols["class"]),
        "methods": len(symbols["method"]),
        "fields": len(symbols["field"]),
        "symbols": symbols,
    }


def calculate_stats(dex_reports, excluded_prefixes):
    totals = Counter()
    obfuscated = Counter()
    examples = {"class": [], "method": [], "field": []}
    for dex in dex_reports:
        for category, items in dex["symbols"].items():
            for item in items:
                owner = item.get("owner", item.get("descriptor", ""))
                if any(owner.startswith(prefix) for prefix in excluded_prefixes):
                    continue
                if category == "class" and "$" in item["descriptor"]:
                    continue
                totals[category] += 1
                is_obfuscated = (
                    is_minified_class(item) if category == "class"
                    else is_obfuscated_name(item["name"])
                )
                if is_obfuscated:
                    obfuscated[category] += 1
                    if len(examples[category]) < 20:
                        examples[category].append(item["name"])

    total = totals["class"]
    obfuscated_total = obfuscated["class"]
    categories = {}
    for category in ("class", "method", "field"):
        count = totals[category]
        hit = obfuscated[category]
        categories[category] = {
            "total": count,
            "obfuscated": hit,
            "percentage": round(hit * 100.0 / count, 2) if count else 0.0,
        }
    return {
        "total_symbols": total,
        "obfuscated_symbols": obfuscated_total,
        "obfuscation_percentage": obfuscated_total * 100.0 / total if total else 0.0,
        "categories": categories,
        "examples": examples,
    }


def read_disabled_percentage(stats, key):
    value = stats.get(key)
    if type(value) not in (int, float) or not 0 <= value <= 100:
        return None
    return value


def read_r8_metadata(bundle, bundle_checksums):
    """验证 R8 版本、统计字段和 DEX SHA-256。"""
    try:
        raw = bundle.read(R8_JSON_PATH)
    except KeyError:
        return None

    try:
        metadata = json.loads(raw.decode("utf-8-sig"))
        if not isinstance(metadata, dict):
            raise ValueError("r8.json 根节点应为对象")

        version = metadata.get("version")
        match = re.fullmatch(r"([0-9]+)\.([0-9]+)\.([0-9]+)(?:[-+].*)?", str(version))
        if not match:
            raise ValueError("无法识别 R8 版本 {}".format(version))
        major, minor, patch = map(int, match.groups())
        if (major, minor) < (8, 10) or patch < R8_MIN_PATCH.get((major, minor), 0):
            raise ValueError("R8 {} 的统计可能溢出".format(version))

        stats = metadata.get("stats")
        if not isinstance(stats, dict):
            raise ValueError("缺少 stats 对象")
        no_obfuscation = read_disabled_percentage(stats, "noObfuscationPercentage")
        if no_obfuscation is None:
            raise ValueError("noObfuscationPercentage 应为 0 到 100 的数值")

        dex_files = metadata.get("dexFiles")
        if not isinstance(dex_files, list) or not dex_files:
            raise ValueError("缺少 dexFiles 列表")
        metadata_checksums = Counter()
        for item in dex_files:
            checksum = item.get("checksum") if isinstance(item, dict) else None
            if not isinstance(checksum, str) or not re.fullmatch(r"[0-9a-fA-F]{64}", checksum):
                raise ValueError("dexFiles 包含无效的 SHA-256")
            metadata_checksums[checksum.lower()] += 1
        if metadata_checksums != bundle_checksums:
            raise ValueError("DEX SHA-256 与 AAB 实际 DEX 不匹配")
    except ValueError as exc:
        return {"valid": False, "error": str(exc)}

    no_optimization = read_disabled_percentage(stats, "noOptimizationPercentage")
    no_shrinking = read_disabled_percentage(stats, "noShrinkingPercentage")
    return {
        "source_type": "google_play_r8_metadata",
        "valid": True,
        "obfuscation_percentage": 100 - no_obfuscation,
        "no_obfuscation_percentage": no_obfuscation,
        "optimization_percentage": None if no_optimization is None else 100 - no_optimization,
        "shrinking_percentage": None if no_shrinking is None else 100 - no_shrinking,
        "bundle_dex_count": sum(bundle_checksums.values()),
    }


def read_mapping_stats(bundle, dex_reports):
    """按 Google/Android AAB 分析器的类级口径统计 mapping。"""
    try:
        text = bundle.read(MAPPING_PATH).decode("utf-8", errors="replace")
    except KeyError:
        return None
    class_mapping = {}
    member_total = member_obfuscated = 0
    class_line = re.compile(r"^([^\s].*?)\s+->\s+([^:]+):$")
    member_line = re.compile(r"^\s+(.+?)\s+->\s+([^\s]+)$")
    for line in text.splitlines():
        match = class_line.match(line)
        if match:
            original_name, obfuscated_name = match.groups()
            class_mapping[obfuscated_name] = {
                "original": original_name,
                "obfuscated": original_name != obfuscated_name,
            }
            continue
        match = member_line.match(line)
        if match:
            member_total += 1
            original = match.group(1).rsplit(" ", 1)[-1].split("(", 1)[0].rsplit(".", 1)[-1]
            member_obfuscated += int(original != match.group(2).split("(", 1)[0])
    dex_classes = []
    for dex in dex_reports:
        for item in dex["symbols"]["class"]:
            class_name = descriptor_to_class_name(item["descriptor"])
            # 官方 AAB 分析器只统计 DEX 顶层类，不重复统计内部类。
            if "$" not in item["descriptor"]:
                dex_classes.append(class_name)
    dex_classes = sorted(set(dex_classes))
    class_total = len(dex_classes)
    matched_classes = [class_mapping[name] for name in dex_classes if name in class_mapping]
    if not matched_classes:
        return None
    class_obfuscated = sum(item["obfuscated"] for item in matched_classes)
    return {
        "source": MAPPING_PATH,
        "source_type": "proguard_mapping_estimate",
        "obfuscation_percentage": class_obfuscated * 100.0 / class_total,
        "categories": {
            "class": {"total": class_total, "obfuscated": class_obfuscated,
                       "percentage": class_obfuscated * 100.0 / class_total if class_total else 0.0},
        },
        "mapping_classes": len(class_mapping),
        "mapping_classes_found_in_dex": len(matched_classes),
        "member_diagnostic": {
            "total": member_total,
            "obfuscated": member_obfuscated,
            "percentage": round(member_obfuscated * 100.0 / member_total, 2) if member_total else 0.0,
        },
    }


def display_width(value):
    """计算文本在等宽终端中的显示宽度，中文通常占两列。"""
    return sum(
        2 if unicodedata.east_asian_width(char) in ("W", "F") else 1
        for char in str(value)
    )


def table_cell(value, width, align="left"):
    text = str(value)
    padding = max(0, width - display_width(text))
    if align == "right":
        return " " * padding + text
    return text + " " * padding


def table_row(values, widths, aligns=None):
    aligns = aligns or ["left"] * len(values)
    return " ".join(
        table_cell(value, width, align)
        for value, width, align in zip(values, widths, aligns)
    )


def print_table(headers, rows, aligns=None):
    """在控制台绘制带完整边框的等宽表格。"""
    aligns = aligns or ["left"] * len(headers)
    widths = [
        max(
            display_width(header),
            *(display_width(row[index]) for row in rows),
        ) + 2
        for index, header in enumerate(headers)
    ]
    border = "+" + "+".join("-" * width for width in widths) + "+"
    print(border)
    print("|" + "|".join(
        table_cell(" " + str(header), width, "left")
        for header, width in zip(headers, widths)
    ) + "|")
    print(border)
    for row in rows:
        cells = []
        for value, width, align in zip(row, widths, aligns):
            text = str(value)
            if align == "right":
                cells.append(" " + table_cell(text, width - 1, "right"))
            else:
                cells.append(table_cell(" " + text, width, "left"))
        print("|" + "|".join(cells) + "|")
    print(border)


def render_html(report, output_path):
    stats = report["statistics"]
    rows = []
    for category, value in stats["categories"].items():
        percentage = value.get("percentage")
        status = "通过" if percentage is None or percentage >= report["threshold_percentage"] else "低于阈值"
        rows.append("<tr><td>{}</td><td>{}</td><td>{}</td><td>{}</td><td>{}</td></tr>".format(
            html.escape(category), value.get("total", "-"), value.get("obfuscated", "-"),
            "-" if percentage is None else "{:.2f}%".format(percentage), status))
    comparison_rows = []
    for result in report.get("detection_results", []):
        comparison_rows.append("<tr><td>{}</td><td>{}</td><td>{}</td></tr>".format(
            html.escape(result["name"]),
            "{:.2f}%".format(result["obfuscation_percentage"]),
            "采用" if result["selected"] else "对比"))
    html_text = """<!doctype html><meta charset="utf-8"><title>AAB 混淆检测报告</title>
<style>body{{font:14px sans-serif;max-width:900px;margin:32px auto;color:#222}}table{{border-collapse:collapse;width:100%}}td,th{{border:1px solid #ddd;padding:8px;text-align:left}}th{{background:#f5f5f5}}.warn{{color:#b42318}}code{{background:#f5f5f5;padding:2px 4px}}</style>
<h1>AAB DEX 混淆检测报告</h1><p>文件：<code>{file}</code>　生成时间：{time}</p>
<p>总体混淆占比：<strong>{overall:.2f}%</strong>，阈值：{threshold:.2f}%</p>
<table><tr><th>类别</th><th>总数</th><th>疑似混淆</th><th>占比</th><th>结果</th></tr>{rows}</table>
<h2>多方式检测结果</h2>
<table><tr><th>检测方式</th><th>混淆占比</th><th>状态</th></tr>{comparison_rows}</table>
<h2>说明</h2><p>数据来源：{source}。使用 r8.json 时，该值采用 Google Play 官方构建元数据；只有缺少官方元数据时才回退到 mapping 文件或 DEX 名称启发式。</p>
""".format(file=html.escape(report["input"]), time=html.escape(report["generated_at"]),
           overall=stats["obfuscation_percentage"], threshold=report["threshold_percentage"],
           source=html.escape(report["source"]), rows="".join(rows),
           comparison_rows="".join(comparison_rows))
    Path(PathCompat.fsPath(output_path)).write_text(html_text, encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description="检测 AAB 中 DEX 标识符的混淆占比并生成报告")
    parser.add_argument("aab", type=Path, help="待检测的 .aab 文件")
    parser.add_argument("--threshold", type=float, default=25.0, help="阈值百分比，默认 25")
    parser.add_argument("--exclude-prefix", action="append", default=[],
                        help="仅对 DEX 名称估算排除类名前缀，可重复传入，例如 --exclude-prefix com.google.")
    args = parser.parse_args()
    if not 0 <= args.threshold <= 100:
        parser.error("--threshold 必须在 0 到 100 之间")
    if not args.aab.is_file():
        parser.error("AAB 文件不存在：{}".format(args.aab))
    try:
        with zipfile.ZipFile(PathCompat.fsPath(args.aab)) as bundle:
            dex_entries = sorted(
                (entry for entry in bundle.infolist() if entry.filename.endswith(".dex")),
                key=lambda entry: entry.filename,
            )
            if not dex_entries:
                raise ValueError("AAB 中未找到 .dex 条目")
            if len({entry.filename for entry in dex_entries}) != len(dex_entries):
                raise ValueError("AAB 包含同名 DEX 条目")
            dex_reports = []
            dex_checksums = Counter()
            for entry in dex_entries:
                data = bundle.read(entry)
                dex_reports.append(parse_dex(data, entry.filename))
                # 资源目录中的独立 DEX 计入报告，但不属于本次 R8 编译输出。
                if MODULE_DEX_ENTRY.fullmatch(entry.filename):
                    dex_checksums[hashlib.sha256(data).hexdigest()] += 1
            metadata_stats = read_r8_metadata(bundle, dex_checksums)
            mapping_stats = read_mapping_stats(bundle, dex_reports)
    except (OSError, zipfile.BadZipFile, KeyError, IndexError, ValueError, struct.error) as exc:
        print("检测失败：{}".format(exc), file=sys.stderr)
        return 2

    heuristic_stats = calculate_stats(dex_reports, args.exclude_prefix)
    valid_r8_stats = metadata_stats and metadata_stats.get("valid", True)
    if valid_r8_stats:
        statistics = {
            "total_symbols": None,
            "obfuscated_symbols": None,
            "obfuscation_percentage": metadata_stats["obfuscation_percentage"],
            "categories": {
                "class": {"total": None, "obfuscated": None, "percentage": None},
                "method": {"total": None, "obfuscated": None, "percentage": None},
                "field": {"total": None, "obfuscated": None, "percentage": None},
            },
            "no_obfuscation_percentage": metadata_stats["no_obfuscation_percentage"],
        }
        source = "AAB 内 r8.json（Google Play 指标来源）"
    elif mapping_stats:
        statistics = mapping_stats
        source = "AAB 内 proguard.map（本地映射估算，非 Google Play 精确值）"
    else:
        statistics = heuristic_stats
        source = "DEX 顶层类名称启发式（无法获得 Google Play 元数据）"

    detection_results = []
    if valid_r8_stats:
        detection_results.append({
            "name": "Google Play r8.json",
            "source_type": metadata_stats["source_type"],
            "obfuscation_percentage": metadata_stats["obfuscation_percentage"],
            "selected": True,
        })
    if mapping_stats:
        detection_results.append({
            "name": "proguard.map（本地估算）",
            "source_type": "proguard_mapping_estimate",
            "obfuscation_percentage": mapping_stats["obfuscation_percentage"],
            "selected": not valid_r8_stats,
        })
    detection_results.append({
        "name": "DEX 顶层类名称启发式",
        "source_type": "dex_heuristic",
        "obfuscation_percentage": heuristic_stats["obfuscation_percentage"],
        "selected": not valid_r8_stats and not mapping_stats,
    })

    report = {
        "input": str(args.aab.resolve()),
        "generated_at": datetime.now(CHINA_TIMEZONE).isoformat(),
        "threshold_percentage": args.threshold,
        "source": source,
        "r8_metadata_error": None if valid_r8_stats or not metadata_stats else metadata_stats.get("error"),
        "source_type": metadata_stats["source_type"] if valid_r8_stats else (
            mapping_stats["source_type"] if mapping_stats else "dex_heuristic"),
        "detection_results": detection_results,
        "dex_files": [{key: value for key, value in dex.items() if key != "symbols"} for dex in dex_reports],
        "statistics": statistics,
    }
    print("AAB：{}".format(args.aab))
    percentage = statistics["obfuscation_percentage"]
    passed = percentage >= args.threshold
    print("DEX 解压后总大小：{} 字节".format(sum(entry.file_size for entry in dex_entries)))
    print("总体混淆占比：{:.4f}%（阈值 {:.4f}%，{}）".format(
        percentage, args.threshold, "达到阈值" if passed else "低于阈值"))
    print("退出码依据本地混淆阈值。Play 的 DEX 大小适用范围及其他指标需单独核对。")
    print("")
    print("报告信息")
    print("文件：{}".format(report["input"]))
    print("生成时间：{}".format(report["generated_at"]))
    print("数据来源：{}".format(report["source"]))
    print("说明：使用有效 r8.json 时，混淆率来自 Google Play 官方构建元数据；"
          "缺少或无法验证官方元数据时，回退到 proguard.map 或 DEX 名称启发式，"
          "回退结果仅作为本地估算，不能保证与 Google Play 完全一致。")
    print("")
    print("各方式检测结果：")
    if report["r8_metadata_error"]:
        print("  警告：r8.json 无效，未按 Google Play 官方元数据采用：{}".format(
            report["r8_metadata_error"]))
    if valid_r8_stats:
        print("  r8.json DEX 校验：匹配（{} 个 DEX）".format(metadata_stats["bundle_dex_count"]))
        r8_metrics = []
        for metric in ("shrinking", "optimization", "obfuscation"):
            value = metadata_stats[metric + "_percentage"]
            formatted_value = "无数据" if value is None else "{:.2f}%".format(value)
            r8_metrics.append("{}={}".format(metric, formatted_value))
        print("  Stats: {}".format(", ".join(r8_metrics)))
    print("")
    print("多方式检测结果")
    detection_rows = []
    for result in report["detection_results"]:
        detection_rows.append([
            result["name"],
            "{:.2f}%".format(result["obfuscation_percentage"]),
            "采用" if result["selected"] else "对比",
        ])
    print_table(["检测方式", "混淆占比", "状态"], detection_rows,
                ["left", "right", "left"])
    print("")
    print("分类统计")
    category_rows = []
    for category, value in report["statistics"]["categories"].items():
        if value.get("percentage") is None:
            category_rows.append([category, "-", "-", "-", "无明细"])
        else:
            status = "诊断"
            if category == "class":
                status = "通过" if value["percentage"] >= args.threshold else "低于阈值"
            category_rows.append([
                category,
                value["total"],
                value["obfuscated"],
                "{:.2f}%".format(value["percentage"]),
                status,
            ])
    print_table(["类别", "总数", "疑似混淆", "占比", "结果"], category_rows,
                ["left", "right", "right", "right", "left"])
    return 0 if passed else 1


if __name__ == "__main__":
    sys.exit(main())
