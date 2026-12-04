#!/usr/bin/python
# coding: UTF-8
import getopt
import json
import shlex
import subprocess
import sys
import os

import urllib.parse
import urllib.error
import urllib.request

OPEN_FOLDER = False
OPEN_GOOGLE_PLAY = False
OPEN_NON_ORGANIC = False
OPEN_MARKET = False

MODE_HELP = {
    "-d": (
        "[-d] [--deeplink] --adid <设备广告 ID> <包名> <深度链接>",
        "  -d          测试 Google Ads 延迟深度链接（默认模式）",
        "  --adid ID   指定测试设备的 Android 广告 ID",
        "  --deeplink  注册并回查成功后，通过深度链接启动应用",
    ),
    "-f": ("-f [目录]", "  -f          打开目录，默认使用当前目录"),
    "-g": (
        "-g [-n] [--google-ads] <包名>",
        "  -g          打开 Google Play 应用详情页",
        "  -n          与 -g 搭配，附加非自然安装引荐参数",
        "  --google-ads 与 -g 搭配，在安装引荐参数中附加测试 gclid",
    ),
    "-m": ("-m <包名>", "  -m          通过 market:// 打开应用详情页"),
}


def print_help(mode=None, *, file=None):
    modes = (MODE_HELP[mode],) if mode else MODE_HELP.values()
    lines = ["用法:"]
    lines.extend(f"  python script/base/open.py {usage}" for usage, *_ in modes)
    lines.extend(("", "选项:"))
    for _, *options in modes:
        lines.extend(options)
    lines.append("  -h, --help  显示此帮助")
    print("\n".join(lines), file=file)

def open_folder(args):
    path = None
    if len(args) > 0:
        path = os.path.abspath(args[0])
    else:
        path = os.getcwd()
    print(f"[Logging...] 打开文件路径 : [{path}]")
    os.startfile(path)

def open_google_play(args, google_ads=False):
    if len(args) > 0:
        package_name = args[0]
        open_google_play_adb(package_name, OPEN_NON_ORGANIC, google_ads=google_ads)
    else:
        print_help("-g", file=sys.stderr)
def open_google_play_adb(pkgname, nonOrganic, google_ads=False):
    if pkgname != None and len(pkgname) > 0:
        if nonOrganic or google_ads:
            utm_source = "local"
            utm_medium = "cpc"
            utm_term = "shoes"
            utm_content = "logolink"
            utm_campaign = "spring_sale"
            referrer_source = f"referrer=utm_source%3D{utm_source}%26utm_medium%3D{utm_medium}%26utm_term%3D{utm_term}%26utm_content%3D{utm_content}%26utm_campaign%3D{utm_campaign}%26"
            if google_ads:
                referrer_source += "gclid%3Dtest-gclid"
            referrer = urllib.parse.quote(referrer_source)
            url=f"https://play.app.goo.gl/?link=https://play.google.com/store/apps/details?id={pkgname}%26{referrer}"
            print(f"[Logging...] 安装引荐网址 : {url}")
            print(f"[Logging...] 安装归因参数 : {urllib.parse.unquote(referrer_source)}")
        else:
            url=f"https://play.google.com/store/apps/details?id={pkgname}"
            print(f"[Logging...] 安装引荐网址 : {url}")
        cmdlist = ['adb','shell','am', 'start','-a', 'android.intent.action.VIEW', '-d', url]
        subprocess.call(cmdlist)
    else:
        print("[Logging...] 缺少包名信息")

def open_market(args):
    if len(args) > 0:
        package_name = args[0]
        url=f"market://details?id={package_name}"
        print(f"[Logging...] 安装引荐网址 : {url}")
        cmdlist = ['adb','shell','am', 'start','-a', 'android.intent.action.VIEW', '-d', url]
        subprocess.call(cmdlist)
    else:
        print_help("-m", file=sys.stderr)

def open_deep_link(args, ad_id, direct=False):
    if len(args) != 2 or not all(arg.strip() for arg in args):
        print("[失败] 检查参数：需要包名和深度链接。", file=sys.stderr)
        print_help("-d", file=sys.stderr)
        return 2
    package_name, deep_link = args
    if not ad_id or not ad_id.strip():
        print("[失败] 检查参数：请通过 --adid 传入测试设备的 Android 广告 ID。", file=sys.stderr)
        print_help("-d", file=sys.stderr)
        return 2

    print("[成功] 检查参数。", flush=True)
    package_arg = shlex.quote(package_name)
    step = "解析启动器 Activity"
    try:
        resolve_command = (
            "cmd package resolve-activity --brief --user current "
            f"-a android.intent.action.MAIN -c android.intent.category.LAUNCHER -p {package_arg}"
        )
        resolved = subprocess.run(
            ["adb", "shell", resolve_command], check=True, stdout=subprocess.PIPE, text=True,
        )
        component = next(
            (line.strip() for line in reversed(resolved.stdout.splitlines())
             if line.strip().startswith(f"{package_name}/")),
            None,
        )
        if component is None:
            print(f"[失败] {step}：未找到 {package_name} 的启动入口。", file=sys.stderr, flush=True)
            step = "检查当前 Android 用户下的应用安装状态"
            installed = subprocess.run(
                ["adb", "shell", f"pm path --user current {package_arg}"],
                stdout=subprocess.PIPE, text=True,
            )
            if any(line.startswith("package:") for line in installed.stdout.splitlines()):
                print(f"[成功] {step}：{package_name} 已安装。", flush=True)
            else:
                print(f"[失败] {step}：找不到 {package_name}，请核对 applicationId。", file=sys.stderr, flush=True)
            return 1
        print(f"[成功] {step}：{component}", flush=True)
    except FileNotFoundError:
        print(f"[失败] {step}：找不到 adb，请将 Android SDK platform-tools 加入 PATH。", file=sys.stderr)
        return 1
    except subprocess.CalledProcessError as error:
        print(f"[失败] {step}：ADB 退出码 {error.returncode}。", file=sys.stderr)
        return error.returncode

    endpoint = "https://www.googleadservices.com/pagead/conversion/app/deeplink"
    query = {"rdid": ad_id.strip(), "id_type": "adid", "bundleid": package_name, "ddl_test": "1"}
    step = "登记测试链接"
    try:
        # 先登记测试链接，再查询服务端当前返回的链接。
        register_query = urllib.parse.urlencode(dict(query, deeplink=deep_link))
        with urllib.request.urlopen(f"{endpoint}?{register_query}", timeout=15):
            pass
        print(f"[成功] Google Ads {step}。", flush=True)
        step = "回查测试链接"
        with urllib.request.urlopen(f"{endpoint}?{urllib.parse.urlencode(query)}", timeout=15) as response:
            result = json.load(response)
        if not isinstance(result, dict) or result.get("deeplink") != deep_link:
            print(f"[失败] Google Ads {step}：返回的深度链接与输入不一致。", file=sys.stderr)
            return 1
        print(f"[成功] Google Ads {step}：返回的链接与输入一致。", flush=True)
    except urllib.error.HTTPError as error:
        print(f"[失败] Google Ads {step}（HTTP {error.code}）。", file=sys.stderr)
        return 1
    except urllib.error.URLError as error:
        reason = str(error.reason).replace(query["rdid"], "<广告 ID>").replace(deep_link, "<深度链接>")
        print(f"[失败] Google Ads {step}：无法连接 www.googleadservices.com（{reason}）。", file=sys.stderr)
        return 1
    except TimeoutError:
        print(f"[失败] Google Ads {step}：请求超时。", file=sys.stderr)
        return 1
    except ValueError:
        print(f"[失败] Google Ads {step}：响应格式无效。", file=sys.stderr)
        return 1
    except OSError as error:
        print(f"[失败] Google Ads {step}（{type(error).__name__}）。", file=sys.stderr)
        return 1

    try:
        if direct:
            launch_command = (
                "am start -W --user current -a android.intent.action.VIEW "
                f"-c android.intent.category.BROWSABLE -d {shlex.quote(deep_link)} -p {package_arg}"
            )
        else:
            launch_command = (
                "am start -W --user current -a android.intent.action.MAIN "
                f"-c android.intent.category.LAUNCHER -n {shlex.quote(component)}"
            )
        for step, command in (
            ("开启延迟深度链接测试模式", f"setprop debug.deferred.deeplink {package_arg}"),
            ("开启 Firebase Analytics 调试模式", f"setprop debug.firebase.analytics.app {package_arg}"),
            ("启动应用", launch_command),
        ):
            subprocess.run(["adb", "shell", command], check=True)
            print(f"[成功] {step}。", flush=True)
    except FileNotFoundError:
        print(f"[失败] {step}：找不到 adb，请将 Android SDK platform-tools 加入 PATH。", file=sys.stderr)
        return 1
    except subprocess.CalledProcessError as error:
        print(f"[失败] {step}：ADB 退出码 {error.returncode}。", file=sys.stderr)
        return error.returncode
    return 0


if __name__ == "__main__":
    opts, args = getopt.getopt(sys.argv[1:], "hdfgnm", ["help", "adid=", "deeplink", "google-ads"])
    ad_id = None
    direct_deep_link = False
    explicit_deep_link = False
    show_help = False
    google_ads = False
    for op, value in opts:
        if op in ("-h", "--help"):
            show_help = True
        elif op == "-d":
            explicit_deep_link = True
        elif op == "--deeplink":
            direct_deep_link = True
        elif op == "--adid":
            ad_id = value
        elif op == "--google-ads":
            google_ads = True
        elif (op == "-f"):
            OPEN_FOLDER = True
        elif (op == '-g'):
            OPEN_GOOGLE_PLAY = True
        elif (op == '-n'):
            OPEN_NON_ORGANIC = True
        elif (op == '-m'):
            OPEN_MARKET = True
        else:
            OPEN_FOLDER = True
    mode = next(
        (option for option, enabled in (
            ("-d", explicit_deep_link),
            ("-f", OPEN_FOLDER),
            ("-m", OPEN_MARKET),
            ("-g", OPEN_GOOGLE_PLAY),
        ) if enabled),
        None,
    )
    if show_help:
        print_help(mode or ("-g" if OPEN_NON_ORGANIC else None))
        sys.exit(0)
    if mode == "-f":
        open_folder(args)
    elif mode == "-m":
        open_market(args)
    elif mode == "-g":
        open_google_play(args, google_ads=google_ads)
    else:
        sys.exit(open_deep_link(args, ad_id, direct=direct_deep_link))
