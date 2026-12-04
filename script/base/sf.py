#!/usr/bin/python
# coding: UTF-8
import base64
import json
import platform
from threading import Thread
import time
import re
import subprocess
import hashlib
import zipfile
import getopt
import io
import sys
import os
import xml.etree.ElementTree as ET
# 引入别的文件夹的模块
DIR = os.path.dirname(sys.argv[0])
COM_DIR = os.path.join(DIR, "..", "common")
COM_DIR = os.path.normpath(COM_DIR)
sys.path.append(COM_DIR)

import PathCompat
import Utils
import Log
import Common

SIGNINFO_MD5 = False
FILE_MD5 = False
STR_MD5 = False
APK_INFO = False
INSTALL_APK = False
INSTALL_XAPK = False
AXMLPRINTER = False
OPEN_IN_GP = False
CHECK_PROCESS = False
OPEN_NON_ORGANIC = False
apk_info = {}
apk_info["apkfile"] = None
apk_info["apklabel"] = None
apk_info["apkentry"] = None
apk_info["pkgname"] = None
apk_info["vercode"] = None
apk_info["vername"] = None
apk_info["classes_md5"] = None
apk_info["apk_md5"] = None
apk_info["apk_sha1"] = None
apk_info["apk_sha256"] = None
apk_info["sign_md5"] = None
apk_info["sign_sha1"] = None
apk_info["sign_sha256"] = None
apk_info["sign_file"] = None
apk_info["apk_size"] = None
apk_info["target_version"] = None
apk_info["min_version"] = None
apk_info["sign_detail"] = None
apk_info["dangerous_permissions"] = None


def addColonForString(ori_string):
    step = 2
    size = len(ori_string)
    dst_string = ""
    index = 0
    for s in ori_string:
        dst_string += s
        if (index % 2 == 1 and index < size - 1):
            dst_string += ":"
        index += 1
    return dst_string

def file_sign_info(keystorefilepath):
    filedir = os.path.dirname(keystorefilepath)
    keystorefile = os.path.basename(keystorefilepath)
    Log.out("[Logging...] 签名文件 : %s" % keystorefile, True)
    keystorename = os.path.basename(keystorefile)
    index = keystorename.rfind(".keystore")
    if index < 0:
        index = keystorename.rfind(".jks")
    if index < 0:
        Log.out("[Logging...] 不是一个有效的签名文件 : %s" % keystorefile, True)
        return None
    filename = keystorename[0:index]
    splits = filename.split("_")
    if (len(splits) < 3):
        Log.out("[Logging...] 无法获取签名文件信息,请重命名签名文件格式 <[alias]_[storepass]_[aliaspass].keystore/jks>", True)
        return None
    keystorealias = splits[0]
    if (splits[1] != "pwd"):
        keystorepass = splits[1]
    else:
        keystorepass = splits[2]

    if (keystorealias == "" or keystorepass == ""):
        Log.out("[Logging...] keystorealias or keystorepass is empty")
        sys.exit()

    global apk_info
    keystorepath = os.path.normpath(os.path.join(filedir, keystorefile))
    if Common.KEYTOOL == None or len(Common.KEYTOOL) <= 0 or not os.path.exists(PathCompat.fsPath(Common.KEYTOOL)):
        Log.out("[Logging...] 签名程序路径 : 无法找到签名文件 [keytool]")
    else:
        p = subprocess.Popen([Common.KEYTOOL, "-v", "-list", "-keystore", keystorepath, "-storepass", keystorepass], stdout=subprocess.PIPE)
        alllines = p.stdout.readlines()
        for line in alllines:
            tmp = Utils.parseString(line)
            tmp = tmp.replace("\r", "")
            tmp = tmp.replace("\n", "")
            tmp = tmp.strip()
            if tmp.startswith('MD5:'):
                apk_info['sign_md5'] = tmp.replace("MD5:", "").strip()
            if tmp.startswith('SHA1:'):
                apk_info['sign_sha1'] = tmp.replace("SHA1:", "").strip()
            if tmp.startswith('SHA256:'):
                apk_info['sign_sha256'] = tmp.replace("SHA256:", "").strip()

def md5_classes(apkFile):
    '''    输出classes.dex的MD5    '''
    global apk_info
    signfile = ""
    z = zipfile.ZipFile(PathCompat.fsPath(apkFile), "r")
    for f in z.namelist():
        if (f == "classes.dex"):
            signfile = f
    if (signfile != ""):
        result = hashlib.md5(z.read(signfile)).hexdigest()
        apk_info["classes_md5"] = addColonForString(result.upper())
    z.close()


def printsign_md5_with_jarsigner(apkFile):
    '''输出签名文件的MD5'''
    global apk_info
    keytool = Common.find_keytool_version_180()
    if keytool == None or len(keytool) <= 0:
        keytool = Common.KEYTOOL
    if keytool == None or len(keytool) <= 0 or not os.path.exists(PathCompat.fsPath(keytool)):
        Log.out("[Logging...] 签名程序路径 : 无法找到签名文件 [keytool]")
        return
    if apkFile != None and os.path.exists(PathCompat.fsPath(apkFile)):
        cmdlist = [keytool, "-printcert", "-jarfile", apkFile]
        Utils.printExecCmdString(cmdlist)
        process = subprocess.Popen(cmdlist, stdout=subprocess.PIPE, shell=False)
        process.wait()
        alllines = process.stdout.readlines()
        sign_md5 = None
        sign_sha256 = None
        sign_sha1 = None
        for line in alllines:
            tmp = Utils.parseString(line)
            if tmp != None and tmp.startswith("所有者:"):
                apk_info["sign_detail"] = tmp.replace("所有者: ", "").replace("\n", "")
            tmp = tmp.strip().lower()
            if (tmp.startswith("md5")):
                tmp = tmp[len("md5") + 1:]
                sign_md5 = tmp.replace(":", ":").strip().upper()
            if (tmp.startswith("sha256")):
                tmp = tmp[len("sha256") + 1:]
                sign_sha256 = tmp.strip().upper()
            if (tmp.startswith("sha1")):
                tmp = tmp[len("sha1") + 1:]
                sign_sha1 = tmp.strip().upper()
        apk_info["sign_md5"] = sign_md5
        apk_info["sign_sha256"] = sign_sha256
        apk_info["sign_sha1"] = sign_sha1

def printsign_md5_with_apksigner(apkFile):
    cmdlist = [Common.JAVA(), "-jar", Common.APKSIGNER, "verify", "-print-certs", apkFile]
    Utils.printExecCmdString(cmdlist)
    process = subprocess.Popen(cmdlist, stdout=subprocess.PIPE, shell=False)
    #process.wait()
    alllines = process.stdout.readlines()
    sign_md5 = None
    sign_sha256 = None
    sign_sha1 = None
    sign_detail = None
    for line in alllines:
        tmp = Utils.parseString(line)
        tmp = tmp.strip()
        if (tmp.startswith("Signer #1 certificate MD5 digest:")):
            tmp = tmp[len("Signer #1 certificate MD5 digest:") + 1:]
            tmp = tmp.strip().upper()
            tmp_list = []
            length = len(tmp)
            for index in range(0, length):
                tmp_list.append(tmp[index])
                if index % 2 == 1 and index < length - 1:
                    tmp_list.append(":")
            sign_md5 = "".join(tmp_list)
        elif (tmp.startswith("Signer #1 certificate SHA-1 digest:")):
            tmp = tmp[len("Signer #1 certificate SHA-1 digest:") + 1:]
            tmp = tmp.strip().upper()
            tmp_list = []
            length = len(tmp)
            for index in range(0, length):
                tmp_list.append(tmp[index])
                if index % 2 == 1 and index < length - 1:
                    tmp_list.append(":")
            sign_sha1 = "".join(tmp_list)
        elif (tmp.startswith("Signer #1 certificate SHA-256 digest:")):
            tmp = tmp[len("Signer #1 certificate SHA-256 digest:") + 1:]
            tmp = tmp.strip().upper()
            tmp_list = []
            length = len(tmp)
            for index in range(0, length):
                tmp_list.append(tmp[index])
                if index % 2 == 1 and index < length - 1:
                    tmp_list.append(":")
            sign_sha256 = "".join(tmp_list)
        elif (tmp.startswith("Signer #1 certificate DN:")):
            sign_detail = tmp[len("Signer #1 certificate DN:") + 1:]
    apk_info["sign_md5"] = sign_md5
    apk_info["sign_sha256"] = sign_sha256
    apk_info["sign_sha1"] = sign_sha1
    apk_info["sign_detail"] = sign_detail

def printsign_md5_with_meta_inf(apkFile):
    global apk_info
    sign_md5 = None
    sign_sha256 = None
    sign_sha1 = None
    sign_detail = None

    def read_length(data, offset):
        first = data[offset]
        offset += 1
        if first < 0x80:
            return first, offset
        size = first & 0x7F
        if size <= 0:
            raise ValueError("invalid asn1 length")
        length = int.from_bytes(data[offset:offset + size], byteorder="big")
        return length, offset + size

    def read_tlv(data, offset):
        start = offset
        tag = data[offset]
        offset += 1
        length, offset = read_length(data, offset)
        end = offset + length
        return tag, start, offset, end

    def iter_children(data, start, end):
        offset = start
        while offset < end:
            tag, item_start, value_start, item_end = read_tlv(data, offset)
            yield tag, item_start, value_start, item_end
            offset = item_end

    def decode_oid(oid_bytes):
        if oid_bytes == None or len(oid_bytes) <= 0:
            return None
        values = []
        first = oid_bytes[0]
        values.append(str(first // 40))
        values.append(str(first % 40))
        value = 0
        for item in oid_bytes[1:]:
            value = (value << 7) | (item & 0x7F)
            if (item & 0x80) == 0:
                values.append(str(value))
                value = 0
        return ".".join(values)

    def decode_string(tag, value_bytes):
        try:
            if tag in (0x0C, 0x13, 0x16, 0x14, 0x1A):
                return value_bytes.decode("utf-8", "ignore")
            if tag == 0x1E:
                return value_bytes.decode("utf-16-be", "ignore")
            if tag == 0x1C:
                return value_bytes.decode("utf-32-be", "ignore")
            if tag == 0x12:
                return value_bytes.decode("ascii", "ignore")
            return value_bytes.decode("utf-8", "ignore")
        except:
            return None

    def extract_subject_string(cert_bytes):
        oid_name_map = {
            "2.5.4.3": "CN",
            "2.5.4.6": "C",
            "2.5.4.7": "L",
            "2.5.4.8": "ST",
            "2.5.4.10": "O",
            "2.5.4.11": "OU",
            "1.2.840.113549.1.9.1": "EMAILADDRESS",
        }
        cert_tag, _, cert_value_start, cert_end = read_tlv(cert_bytes, 0)
        if cert_tag != 0x30:
            return None
        cert_items = list(iter_children(cert_bytes, cert_value_start, cert_end))
        if len(cert_items) < 1:
            return None
        tbs_tag, _, tbs_value_start, tbs_end = cert_items[0]
        if tbs_tag != 0x30:
            return None

        tbs_items = list(iter_children(cert_bytes, tbs_value_start, tbs_end))
        index = 0
        if len(tbs_items) > 0 and tbs_items[0][0] == 0xA0:
            index += 1
        index += 1  # serialNumber
        index += 1  # signature
        index += 1  # issuer
        index += 1  # validity
        if len(tbs_items) <= index:
            return None

        subject_tag, _, subject_value_start, subject_end = tbs_items[index]
        if subject_tag != 0x30:
            return None

        subject_parts = []
        for set_tag, _, set_value_start, set_end in iter_children(cert_bytes, subject_value_start, subject_end):
            if set_tag != 0x31:
                continue
            for seq_tag, _, seq_value_start, seq_end in iter_children(cert_bytes, set_value_start, set_end):
                if seq_tag != 0x30:
                    continue
                seq_items = list(iter_children(cert_bytes, seq_value_start, seq_end))
                if len(seq_items) < 2:
                    continue
                oid_tag, _, oid_value_start, oid_end = seq_items[0]
                value_tag, _, value_start, value_end = seq_items[1]
                if oid_tag != 0x06:
                    continue
                oid_value = decode_oid(cert_bytes[oid_value_start:oid_end])
                attr_name = oid_name_map.get(oid_value, oid_value)
                attr_value = decode_string(value_tag, cert_bytes[value_start:value_end])
                if attr_name != None and attr_value != None and attr_value != "":
                    subject_parts.append("%s=%s" % (attr_name, attr_value))
        if len(subject_parts) <= 0:
            return None
        return ", ".join(subject_parts)

    def extract_first_certificate(sign_block_bytes):
        content_tag, _, content_value_start, content_end = read_tlv(sign_block_bytes, 0)
        if content_tag != 0x30:
            return None
        content_items = list(iter_children(sign_block_bytes, content_value_start, content_end))
        if len(content_items) < 2:
            return None
        oid_tag, _, oid_value_start, oid_end = content_items[0]
        if oid_tag != 0x06:
            return None
        oid_value = decode_oid(sign_block_bytes[oid_value_start:oid_end])
        if oid_value != "1.2.840.113549.1.7.2":
            return None
        signed_data_tag, _, signed_data_value_start, _ = content_items[1]
        if signed_data_tag != 0xA0:
            return None
        seq_tag, _, seq_value_start, seq_end = read_tlv(sign_block_bytes, signed_data_value_start)
        if seq_tag != 0x30:
            return None

        for item_tag, _, item_value_start, item_end in iter_children(sign_block_bytes, seq_value_start, seq_end):
            if item_tag != 0xA0:
                continue
            cert_offset = item_value_start
            while cert_offset < item_end:
                cert_tag, cert_start, _, cert_end = read_tlv(sign_block_bytes, cert_offset)
                if cert_tag == 0x30:
                    return sign_block_bytes[cert_start:cert_end]
                cert_offset = cert_end
        return None

    if apkFile == None or not os.path.exists(PathCompat.fsPath(apkFile)):
        return

    cert_bytes = None
    try:
        with zipfile.ZipFile(PathCompat.fsPath(apkFile), "r") as zf:
            sign_files = []
            for file_name in zf.namelist():
                upper_name = file_name.upper()
                if upper_name.startswith("META-INF/") and (
                    upper_name.endswith(".RSA") or upper_name.endswith(".DSA") or upper_name.endswith(".EC")
                ):
                    sign_files.append(file_name)
            for sign_file in sign_files:
                try:
                    cert_bytes = extract_first_certificate(zf.read(sign_file))
                    if cert_bytes != None:
                        apk_info["sign_file"] = sign_file
                        break
                except:
                    continue
    except:
        cert_bytes = None

    if cert_bytes != None:
        sign_md5 = addColonForString(hashlib.md5(cert_bytes).hexdigest().upper())
        sign_sha1 = addColonForString(hashlib.sha1(cert_bytes).hexdigest().upper())
        sign_sha256 = addColonForString(hashlib.sha256(cert_bytes).hexdigest().upper())
        sign_detail = extract_subject_string(cert_bytes)

    apk_info["sign_md5"] = sign_md5
    apk_info["sign_sha256"] = sign_sha256
    apk_info["sign_sha1"] = sign_sha1
    apk_info["sign_detail"] = sign_detail

def md5_signfile(apkFile):
    '''输出一般文件的MD5'''
    if apkFile != None and apkFile.endswith(".apk"):
        printsign_md5_with_apksigner(apkFile)
    if apk_info["sign_md5"] == None or len(apk_info["sign_md5"]) <= 0:
        printsign_md5_with_meta_inf(apkFile)
    if apk_info == None:
        return
    sign_sha1 = apk_info.get('sign_sha1')
    if sign_sha1 == None:
        return
    try:
        sign_sh1_str = sign_sha1.replace(':', '').strip()
        key_hashing = base64.b64encode(bytes.fromhex(sign_sh1_str)).decode()
        apk_info["key_hashing"] = key_hashing
    except:pass


def get_app_info(apkFile):
    '''输出apk的包信息'''
    global apk_info
    apk_info["apkfile"] = apkFile
    apkname, ext = os.path.splitext(apkFile)
    if ext == ".apk":
        cmdlist = [Common.AAPT2_BIN, "d", "badging", apkFile]
        process = subprocess.Popen(cmdlist, stdout=subprocess.PIPE, shell=False)
        tmppkg = ""
        tmp = ""
        alllines = process.stdout.readlines()
        for line in alllines:
            tmp = Utils.parseString(line)
            if (tmp.startswith("package: ")):
                try:
                    tmppkg = tmp[len("package: "):]
                    tmppkg = tmppkg.replace("\r", "")
                    tmppkg = tmppkg.replace("\n", "")
                    tmppkg = tmppkg.replace("'", "")
                    tmpsplit = tmppkg.split(" ")
                    if tmpsplit != None and len(tmpsplit) >= 3:
                        apk_info["pkgname"] = tmpsplit[0].split("=")[1]
                        apk_info["vercode"] = tmpsplit[1].split("=")[1]
                        apk_info["vername"] = tmpsplit[2].split("=")[1]
                except:
                    pass
            elif (tmp.startswith("application-label")):
                try:
                    tmppkg = tmp
                    tmppkg = tmppkg.replace("\r", "")
                    tmppkg = tmppkg.replace("\n", "")
                    tmppkg = tmppkg.replace("'", "")
                    label = tmppkg.split(":")[1]
                    apk_info["apklabel"] = label
                except:
                    pass
            elif tmp.startswith("launchable-activity"):
                m = re.search(r"name='([^']+)'", tmp)
                if m:
                    apk_info["apkentry"] = m.group(1)
            elif (tmp.startswith("targetSdkVersion")):
                try:
                    tmppkg = tmp
                    tmppkg = tmppkg.replace("\r", "")
                    tmppkg = tmppkg.replace("\n", "")
                    tmppkg = tmppkg.replace("'", "")
                    target_version = tmppkg.split(":")[1]
                    apk_info["target_version"] = target_version
                except:
                    pass
            elif (tmp.startswith("sdkVersion")):
                try:
                    tmppkg = tmp
                    tmppkg = tmppkg.replace("\r", "")
                    tmppkg = tmppkg.replace("\n", "")
                    tmppkg = tmppkg.replace("'", "")
                    min_version = tmppkg.split(":")[1]
                    apk_info["min_version"] = min_version
                except:
                    pass
        cmdlist = [Common.AAPT_BIN, "d", "xmltree", apkFile, "AndroidManifest.xml"]
        process = subprocess.Popen(cmdlist, stdout=subprocess.PIPE, shell=False)
        xmltree_lines = Utils.parseString(process.stdout.read()).strip()
        # 先提取 Activity 名称
        activities, system_permissions = parse_activities_from_xmltree(xmltree_lines)
        apk_info["apk_network"] = check_ad_network(activities)
        apk_info["dangerous_permissions"] = check_dangerous_permissions(system_permissions)
    elif ext == ".xapk":
        jobj = readpkgnamefromxapk(apkFile)
        apk_info["apklabel"] = jobj["name"] if "name" in jobj else None
        apk_info["pkgname"] = jobj["package_name"] if "package_name" in jobj else None
        apk_info["vercode"] = jobj["version_code"] if "version_code" in jobj else None
        apk_info["vername"] = jobj["version_name"] if "version_name" in jobj else None
        apk_info["min_version"] = jobj["min_sdk_version"] if "min_sdk_version" in jobj else None
        apk_info["target_version"] = jobj["target_sdk_version"] if "target_sdk_version" in jobj else None
    elif ext == ".aab":
        cmdlist = [Common.JAVA(), "-jar", Common.BUNDLE_TOOL, "dump", "manifest", "--bundle", apkFile]
        process = subprocess.Popen(cmdlist, stdout=subprocess.PIPE, shell=True)
        manifest_content = Utils.parseString(process.stdout.read()).strip()
        if manifest_content:
            manifest_root = ET.fromstring(manifest_content)
            android_ns = "{http://schemas.android.com/apk/res/android}"

            def get_android_attr(node, attr_name):
                return node.get(android_ns + attr_name)

            resource_dump_cache = {}

            def dump_resource_values(resource_name):
                if resource_name in resource_dump_cache:
                    return resource_dump_cache[resource_name]

                cmdlist = [Common.JAVA(), "-jar", Common.BUNDLE_TOOL, "dump", "resources", "--bundle", apkFile, "--resource", resource_name, "--values"]
                process = subprocess.Popen(cmdlist, stdout=subprocess.PIPE, shell=True)
                resource_output = Utils.parseString(process.stdout.read()).strip()
                resource_dump_cache[resource_name] = resource_output
                return resource_output

            def parse_resource_values(resource_output):
                if resource_output is None or len(resource_output) <= 0:
                    return []

                candidates = []
                preferred_candidates = []
                lines = resource_output.splitlines()

                def add_candidate(value, preferred=False):
                    if value is None:
                        return
                    value = value.strip()
                    if len(value) <= 0:
                        return
                    if preferred:
                        if value not in preferred_candidates:
                            preferred_candidates.append(value)
                    elif value not in candidates:
                        candidates.append(value)

                for line in lines:
                    stripped_line = line.strip()
                    if len(stripped_line) <= 0:
                        continue

                    ref_match = re.search(r'\[REF\]\s*(@[^\s]+)', stripped_line)
                    if ref_match:
                        add_candidate(ref_match.group(1), "(default)" in stripped_line)

                    quoted_values = re.findall(r'"([^"]+)"', stripped_line)
                    for quoted_value in quoted_values:
                        add_candidate(quoted_value, "(default)" in stripped_line)

                    value_match = re.search(r'value\s*[:=]\s*(.+)$', stripped_line)
                    if value_match:
                        raw_value = value_match.group(1).strip().strip('"')
                        add_candidate(raw_value, "(default)" in stripped_line)

                ordered_candidates = []
                for candidate in preferred_candidates + candidates:
                    if candidate not in ordered_candidates:
                        ordered_candidates.append(candidate)
                return ordered_candidates

            def resolve_label_value(label_value, visited=None, depth=0):
                if label_value is None or len(label_value) <= 0:
                    return label_value
                if not label_value.startswith("@"):
                    return label_value
                if depth >= 10:
                    return label_value

                if visited is None:
                    visited = set()

                resource_name = label_value[1:]
                if ":" in resource_name:
                    resource_name = resource_name.split(":", 1)[1]
                if resource_name in visited:
                    return label_value

                visited.add(resource_name)
                resource_output = dump_resource_values(resource_name)
                candidate_values = parse_resource_values(resource_output)
                if len(candidate_values) <= 0:
                    return label_value

                for candidate in candidate_values:
                    if candidate.startswith("@"):
                        resolved_value = resolve_label_value(candidate, visited, depth + 1)
                        if resolved_value is not None and len(resolved_value) > 0 and not resolved_value.startswith("@"):
                            return resolved_value

                for candidate in reversed(candidate_values):
                    if candidate.startswith("@"):
                        continue
                    if "/" in candidate and " " not in candidate:
                        continue
                    if candidate.startswith("string/") or candidate.startswith("drawable/") or candidate.startswith("mipmap/") or candidate.startswith("color/"):
                        continue
                    return candidate

                return label_value

            def is_launcher_component(node):
                for intent_filter in node.findall("intent-filter"):
                    has_main_action = False
                    has_launcher_category = False
                    for action in intent_filter.findall("action"):
                        if get_android_attr(action, "name") == "android.intent.action.MAIN":
                            has_main_action = True
                            break
                    for category in intent_filter.findall("category"):
                        if get_android_attr(category, "name") == "android.intent.category.LAUNCHER":
                            has_launcher_category = True
                            break
                    if has_main_action and has_launcher_category:
                        return True
                return False

            apk_info["pkgname"] = manifest_root.get("package")
            apk_info["vercode"] = get_android_attr(manifest_root, "versionCode")
            apk_info["vername"] = get_android_attr(manifest_root, "versionName")

            uses_sdk = manifest_root.find("uses-sdk")
            if uses_sdk is not None:
                apk_info["min_version"] = get_android_attr(uses_sdk, "minSdkVersion")
                apk_info["target_version"] = get_android_attr(uses_sdk, "targetSdkVersion")

            activities = []
            application = manifest_root.find("application")
            if application is not None:
                apk_info["apklabel"] = resolve_label_value(get_android_attr(application, "label"))
                for node in application.findall("activity"):
                    activity_name = get_android_attr(node, "name")
                    if activity_name:
                        activities.append(activity_name)
                        if apk_info["apkentry"] is None and is_launcher_component(node):
                            apk_info["apkentry"] = activity_name
                for node in application.findall("activity-alias"):
                    target_activity = get_android_attr(node, "targetActivity")
                    if target_activity and apk_info["apkentry"] is None and is_launcher_component(node):
                        apk_info["apkentry"] = target_activity
            apk_info["apk_network"] = check_ad_network(activities)

            permissions = []
            for node in manifest_root.findall("uses-permission"):
                permission_name = get_android_attr(node, "name")
                if permission_name:
                    permissions.append(permission_name)
            apk_info["dangerous_permissions"] = check_dangerous_permissions(permissions)

def parse_activities_from_xmltree(xmltree_lines):
    """
    从 aapt dump xmltree 输出中提取所有 Activity 类名
    xmltree_lines: List[str] 或 多行文本
    返回 List[str]
    """
    activities = []
    system_permissions = []
    current_is_activity = False
    current_is_permission = False

    if isinstance(xmltree_lines, str):
        xmltree_lines = xmltree_lines.splitlines()

    for line in xmltree_lines:
        line = line.strip()
        if line.startswith("E: activity") or line.startswith("E: activity-alias"):
            current_is_activity = True
            current_is_permission = False
        elif line.startswith("E: uses-permission") or line.startswith("E: uses-permission-sdk-23"):
            current_is_permission = True
            current_is_activity = False
        elif current_is_activity and line.startswith("A: android:name"):
            match = re.search(r'"(.*?)"', line)
            if match:
                activities.append(match.group(1))
            current_is_activity = False
        elif current_is_permission and line.startswith("A: android:name"):
            match = re.search(r'"(.*?)"', line)
            if match:
                system_permissions.append(match.group(1))
            current_is_permission = False

    return activities, system_permissions

def check_ad_network(activities):
    """
    返回命中的广告平台列表
    """
    try:
        curdir = os.path.dirname(os.path.abspath(sys.argv[0]))
        android_dir = os.path.normpath(os.path.join(curdir, "..", "android"))
        ad_info_file = os.path.join(android_dir, "ad_info.json")

        if not os.path.exists(PathCompat.fsPath(ad_info_file)):
            return []

        with open(PathCompat.fsPath(ad_info_file), "r", encoding="utf-8") as f:
            ad_info_json = json.load(f)

        hit_platforms = set()
        for activity in activities:
            if not activity:
                continue
            for item in ad_info_json:
                platform = item.get("ad_platform")
                prefixes = item.get("ad_prefix", [])
                for prefix in prefixes:
                    if prefix in activity:  # 你要求的“前缀包含”规则
                        hit_platforms.add(platform)
                        break

        return sorted(hit_platforms)

    except Exception as e:
        Log.out(f"[Logging...] 获取广告平台失败: {e}")
        return []

def check_dangerous_permissions(permissions):
    if not permissions: return []
    highRiskPermissionSet = [
            "android.permission.QUERY_ALL_PACKAGES",
            "android.permission.SYSTEM_ALERT_WINDOW",
            "android.permission.REQUEST_INSTALL_PACKAGES",
            "android.permission.MANAGE_EXTERNAL_STORAGE",
            "android.permission.READ_PHONE_STATE",
            "android.permission.READ_PHONE_NUMBERS",
            "android.permission.ACCESS_FINE_LOCATION",
            "android.permission.ACCESS_COARSE_LOCATION",
            "android.permission.ACCESS_BACKGROUND_LOCATION",
            "android.permission.POST_NOTIFICATIONS",
            "android.permission.RECORD_AUDIO",
            "android.permission.CAMERA",
            "android.permission.READ_CONTACTS",
            "android.permission.WRITE_CONTACTS",
            "android.permission.READ_CALENDAR",
            "android.permission.WRITE_CALENDAR",
            "android.permission.FOREGROUND_SERVICE",
            "android.permission.SCHEDULE_EXACT_ALARM",
            "android.permission.USE_FULL_SCREEN_INTENT",
            "android.permission.READ_SMS",
            "android.permission.SEND_SMS",
            "android.permission.RECEIVE_SMS",
            "android.permission.READ_CALL_LOG",
            "android.permission.WRITE_CALL_LOG",
            "android.permission.BODY_SENSORS",
            "android.permission.ACTIVITY_RECOGNITION",
            "android.permission.USE_BIOMETRIC",
            "android.permission.USE_FINGERPRINT",
    ]
    dangerous_permission = []
    for permission in permissions:
        if permission in highRiskPermissionSet:
            dangerous_permission.append(permission.replace("android.permission.", ""))
    return dangerous_permission

def readapkinfo(apkFile, function):
    function(apkFile)


def processapk(args, function):
    for file in args:
        if (os.path.isdir(PathCompat.fsPath(file))):
            listfiles = os.listdir(PathCompat.fsPath(file))
            for apkfile in listfiles:
                apkpath = os.path.join(file, apkfile)
                apkname, ext = os.path.splitext(apkpath)
                if ext == ".apk" or ext == ".xapk" or ext == ".aab":
                    readapkinfo(os.path.abspath(apkpath), function)
        else:
            apkname, ext = os.path.splitext(file)
            if ext == ".apk" or ext == ".xapk" or ext == ".aab":
                readapkinfo(os.path.abspath(file), function)


def processFileMd5(args):
    global apk_info
    for file in args:
        if (os.path.isdir(PathCompat.fsPath(file))):
            listfiles = os.listdir(PathCompat.fsPath(file))
            for apkfile in listfiles:
                apkpath = os.path.join(file, apkfile)
                if (os.path.isfile(PathCompat.fsPath(os.path.abspath(apkpath)))):
                    apk_info["apk_file"] = os.path.abspath(apkpath)
                    file_md5(os.path.abspath(apkpath))
                    file_sh1(os.path.abspath(apkpath))
                    file_sh256(os.path.abspath(apkpath))
                    file_sign_info(os.path.abspath(apkpath))
        else:
            if (os.path.isfile(PathCompat.fsPath(os.path.abspath(file)))):
                apk_info["apk_file"] = os.path.abspath(file)
                file_md5(os.path.abspath(file))
                file_sh1(os.path.abspath(file))
                file_sh256(os.path.abspath(file))
                file_sign_info(os.path.abspath(file))


def formatSize(bytesLen):
    """格式化文件大小"""
    try:
        bytesLen = float(bytesLen)
        kb = bytesLen / 1024
    except:
        print("传入的字节格式不对")
        return "Error"

    if kb >= 1024:
        M = kb / 1024
        if M >= 1024:
            G = M / 1024
            return "%.2fG" % (G)
        else:
            return "%.2fM" % (M)
    else:
        return "%.2fkb" % (kb)


def file_md5(strFile):
    """计算文件md5"""
    global apk_info
    m = hashlib.md5()
    file = io.FileIO(strFile, 'rb')
    bytesRead = file.read(1024)
    while(bytesRead != b''):
        m.update(bytesRead)
        bytesRead = file.read(1024)
    file.close()
    md5value = m.hexdigest()
    apk_info["apk_md5"] = addColonForString(md5value.upper())


def file_sh1(strFile):
    """计算文件hash"""
    global apk_info
    sha1 = hashlib.sha1()
    file = io.FileIO(strFile, 'rb')
    bytesRead = file.read(1024)
    while(bytesRead != b''):
        sha1.update(bytesRead)
        bytesRead = file.read(1024)
    file.close()
    sh1value = sha1.hexdigest()
    apk_info["apk_sha1"] = addColonForString(sh1value.upper())


def file_sh256(strFile):
    """计算文件hash256"""
    global apk_info
    sha256 = hashlib.sha256()
    file = io.FileIO(strFile, 'rb')
    bytesRead = file.read(1024)
    while(bytesRead != b''):
        sha256.update(bytesRead)
        bytesRead = file.read(1024)
    file.close()
    sh256value = sha256.hexdigest()
    apk_info["apk_sha256"] = addColonForString(sh256value.upper())


def file_size(strFile):
    """计算文件大小"""
    try:
        size = os.path.getsize(PathCompat.fsPath(strFile))
        apk_info["apk_size"] = formatSize(size)
    except:
        pass


def string_md5(srcStr):
    """计算字符串的md5值"""
    if (len(srcStr) > 0):
        md5 = hashlib.md5(srcStr[0].encode('utf-8')).hexdigest()
        Log.out("[MD5..] " + md5)
    else:
        Log.out("[Logging...] 缺少参数")


def check_arg(args):
    if (len(args) > 0):
        for arg in args:
            if (os.path.isfile(PathCompat.fsPath(arg)) == False and os.path.isdir(PathCompat.fsPath(arg)) == False):
                Log.out("[Logging...] 此文件不存在 : {}".format(os.path.abspath(arg)))
                args.remove(arg)
    Log.out("")
    if (len(args) <= 0):
        Log.out("[Logging...] 缺少必要文件")
        sys.exit()


def input_no(start, end):
    try:
        while True:
            i = input("请输入设备顺序 : ")
            if i != None and i.isdigit() and int(i) >= start and int(i) <= end:
                return i
    except:
        Log.out("")
    return 1


def wait_usb_devices():
    Log.out("\n[Logging...] 等待设备连接")
    try:
        cmd = [Common.ADB, "wait-for-device"]
        devices = []
        p = subprocess.Popen(cmd, stdout=subprocess.PIPE, shell=False)
        p.wait()
    except:
        pass
    Log.out("[Logging...] 设备连接成功\n")


def get_select_devices():
    wait_usb_devices()
    try:
        cmd = [Common.ADB, "devices", "-l"]
        devices = []
        p = subprocess.Popen(cmd, stdout=subprocess.PIPE, shell=False)
        p.wait(5)
        allLines = p.stdout.readlines()
        for s in allLines:
            s = Utils.parseString(s)
            s = s.replace("\r", "")
            s = s.replace("\n", "")
            if (s.startswith("List") or len(s) == 0):
                continue
            devices.append([re.split("\s+", s)[0], s])
        if (len(devices) > 0):
            Log.out("发现的设备列表 : ")
            for index in range(0, len(devices)):
                Log.out("%s : %s" % (index + 1, devices[index][1]))
            no = 1
            if (len(devices) > 1):
                no = input_no(1, len(devices))
            return devices[int(no) - 1][0]
    except:
        pass
    return None


def install_apk(args):
    if (len(args) > 0):
        cmd = [Common.ADB, "-d", "install", "-t", "-r", args[0]]
        device = get_select_devices()
        if device != None and len(device) > 0:
            cmd = [Common.ADB, "-s", device, "install", "-t", "-r", args[0]]
            Log.out("[Logging...] 正在安装 : [%s] %s" %
                    (device, os.path.abspath(args[0])))
        elif device == None:
            Log.out("[Logging...] 没有发现设备")
            time.sleep(2)
            return
        else:
            Log.out("[Logging...] 正在安装 : " + os.path.abspath(args[0]))
        result = subprocess.Popen(cmd, stdout=subprocess.PIPE, shell=False)
        execret = result.stdout.readlines()
        allret = ""
        success = False
        for s in execret:
            s = Utils.parseString(s)
            s = s.replace("\r", "")
            s = s.replace("\n", "")
            allret = allret + s + "\n"
            if (s.lower() == "success"):
                success = True
        Log.out(allret)
        if (success == False):
            Common.pause()
        else:
            time.sleep(2)


def install_multiple_apks(xapk, apks):
    if (len(apks) > 0):
        cmd = [Common.ADB, "-d", "install-multiple", "-t", "-r"] + apks
        device = get_select_devices()
        if device != None and len(device) > 0:
            cmd = [Common.ADB, "-s", device,
                   "install-multiple", "-t", "-r"] + apks
            Log.out("[Logging...] 正在安装 : [%s] %s" %
                    (device, os.path.abspath(xapk)))
        elif device == None:
            Log.out("[Logging...] 没有发现设备")
            time.sleep(2)
            return
        else:
            Log.out("[Logging...] 正在安装 : %s" % os.path.abspath(xapk))
        result = subprocess.Popen(cmd, stdout=subprocess.PIPE, shell=False)
        execret = result.stdout.readlines()
        allret = ""
        success = False
        for s in execret:
            s = Utils.parseString(s)
            s = s.replace("\r", "")
            s = s.replace("\n", "")
            allret = allret + s + "\n"
            if (s.lower() == "success"):
                success = True
        Log.out(allret)
        if (success == False):
            Common.pause()


def install_xapk(args):
    if (len(args) > 0):
        basefilename, ext = os.path.splitext(os.path.basename(args[0]))
        if not os.path.exists(PathCompat.fsPath(basefilename)):
            os.mkdir(PathCompat.fsPath(basefilename))
        zf = zipfile.ZipFile(PathCompat.fsPath(os.path.abspath(args[0])), "r")
        apklist = []
        for file in zf.namelist():
            if (file != None and file.endswith(".apk")):
                apklist += [os.path.join(os.getcwd(), basefilename, file)]
                zf.extract(file, PathCompat.fsPath(basefilename))
        install_multiple_apks(args[0], apklist)
        Log.out("[Logging...] 删除临时文件 : %s" % basefilename)
        Utils.deletedir(basefilename)
        time.sleep(2)


def print_xml(args):
    manifest = ""
    if (len(args) > 0):
        if (len(args[0]) >= 4 and args[0][-4:] == ".apk"):
            zf = zipfile.ZipFile(PathCompat.fsPath(os.path.abspath(args[0])), "r")
            for file in zf.namelist():
                if (file == "AndroidManifest.xml"):
                    manifest = file
                    break
            if (manifest != ""):
                tmpfile = os.path.basename(manifest)
                f = open(PathCompat.fsPath(tmpfile), "wb")
                f.write(zf.read(manifest))
                f.close()
                cmd = [Common.JAVA(), "-jar", Common.AXMLPRINTER_JAR, tmpfile]
                subprocess.call(cmd)
                os.remove(PathCompat.fsPath(tmpfile))
            zf.close()


def readpkgnamefromxapk(xapk_path):
    try:
        zf = zipfile.ZipFile(PathCompat.fsPath(xapk_path), "r")
        content = zf.read("manifest.json")
        zf.close()
        import json
        return json.loads(content)
    except:
        pass
    return {}


def get_package_name(args):
    global apk_info
    apk_path = None
    xapk_path = None
    pkgname = None
    for file in args:
        apkname, ext = os.path.splitext(file)
        if (ext == ".apk"):
            apk_path = os.path.abspath(file)
            break
        elif (ext == ".xapk"):
            xapk_path = os.path.abspath(file)
            break

    if (apk_path != None and len(apk_path) > 0):
        output = "[Logging...] 当前应用路径 : [%s]" % apk_path
        Log.out(output)
        get_app_info(apk_path)
        pkgname = apk_info.get("pkgname")
    elif (xapk_path != None and len(xapk_path) > 0):
        output = "[Logging...] 当前应用路径 : [%s]" % xapk_path
        Log.out(output)
        xapkobj = readpkgnamefromxapk(xapk_path)
        pkgname = xapkobj.get("package_name")
    output = "[Logging...] 当前应用包名 : [%s]" % pkgname
    Log.out(output)
    return pkgname


def openApkGPInBrowser(args):
    """
    通过浏览器打开googleplay上的详情页面
    """
    pkgname = get_package_name(args)
    import webbrowser
    webbrowser.open(
        "https://play.google.com/store/apps/details?id=%s" % pkgname)

def open_non_organic(args):
    if (len(args) > 0):
        global apk_info
        get_app_info(args[0])
        if "pkgname" in apk_info:
            pkgname = apk_info.get("pkgname")
            import open
            Log.out(f"[Logging...] 安卓应用名称 : {apk_info.get('apklabel')}")
            Log.out(f"[Logging...] 安卓应用包名 : {pkgname}")
            Log.out(f"[Logging...] 安卓应用版本 : {apk_info.get('vername')}({apk_info.get('vercode')})")
            Log.out("请选择GP归因方式")
            Log.out("  1. 普通GP归因(默认)")
            Log.out("  2. Google Ads 归因")
            Log.out("  0. 取消")
            while True:
                try:
                    choice = input("请输入选项 [1/2/0]：").strip()
                except (EOFError, KeyboardInterrupt):
                    return
                if choice == "0":
                    return
                if choice in ("", "1", "2"):
                    open.open_google_play_adb(pkgname, True, google_ads=(choice == "2"))
                    return
                Log.out("无效选项，请输入 1、2 或 0。")
        else:
            Log.out("[Logging...] 不是APK/AAB/XAPK文件")
    else:
        Log.out("[Logging...] 缺少参数")

def check_apk_process(args):
    device = get_select_devices()
    if device != None and len(device) > 0:
        user_id = None
        pkgname = get_package_name(args)
        if pkgname != None:
            cmd = [Common.ADB, "-s", device, "shell", "ps"]
            result = subprocess.Popen(cmd, stdout=subprocess.PIPE, shell=False)
            execret = result.stdout.readlines()
            for item in execret:
                item = Utils.parseString(item)
                item_list = item.split()
                if pkgname in item_list:
                    user_id = item_list[0]
            if user_id != None and user_id.strip() != "":
                global dump_process
                dump_process = True
                print()
                thread = Thread(target=start_process_check, args=(device, user_id))
                thread.daemon = True
                thread.start()
                while True:
                    exit_flag = input()
                    if exit_flag == 'e' or exit_flag == "E":
                        dump_process = False
                        break;
                thread.join()
            else:
                Log.out("[Logging...] 应用包未执行")
    elif device == None:
        Log.out("[Logging...] 没有发现设备")
        time.sleep(2)
        return
dump_process = False
def start_process_check(device, user_id):
    cmd = [Common.ADB, "-s", device, "shell", "ps", "|", "grep", user_id]
    while dump_process:
        subprocess.call(cmd)
        print()
        time.sleep(1)

def calc_maxlen():
    """计算每一行文字长度"""
    global apk_info
    max_len = 0
    for key in apk_info:
        if apk_info[key] != None:
            ilen = len(apk_info[key])
            if ilen > max_len:
                max_len = ilen
    return max_len

def print_apkinfo():
    global apk_info
    max_len = calc_maxlen()
    dash_len = 13 + max_len
    Log.out("-" * dash_len)
    output = " 文件名称 | %s" % apk_info["apkfile"]
    Log.out(output)

    Log.out("-" * dash_len)
    output = " 应用名称 | %s" % apk_info["apklabel"]
    Log.out(output)

    Log.out("-" * dash_len)
    output = " 应用入口 | %s" % apk_info["apkentry"]
    Log.out(output)

    Log.out("-" * dash_len)
    output = " 应用包名 | %s" % apk_info["pkgname"]
    Log.out(output)

    Log.out("-" * dash_len)
    output = " 应用版本 | %s" % apk_info["vercode"]
    Log.out(output)

    Log.out("-" * dash_len)
    output = " 应用版本 | %s " % apk_info["vername"]
    Log.out(output)

    Log.out("-" * dash_len)
    output = " 最小版本 | %s " % apk_info["min_version"]
    Log.out(output)

    Log.out("-" * dash_len)
    output = " 目标版本 | %s " % apk_info["target_version"]
    Log.out(output)

    Log.out("-" * dash_len)
    output = " 文件大小 | %s " % apk_info["apk_size"]
    Log.out(output)

    if "dangerous_permissions" in apk_info:
        Log.out("-" * dash_len)
        output = " 敏感权限 | [\u001B[31m%s\u001B[0m] " % ",".join(apk_info["dangerous_permissions"] or [])
        Log.out(output)

    if "apk_network" in apk_info:
        Log.out("-" * dash_len)
        output = " 广告平台 | [%s] " % ",".join(apk_info["apk_network"] or [])
        Log.out(output)

    Log.out("-" * dash_len)
    output = " 签名摘要 | %s" % apk_info["sign_md5"]
    Log.out(output)

    Log.out("-" * dash_len)
    output = " 签名哈希 | %s" % apk_info["sign_sha1"]
    Log.out(output)

    Log.out("-" * dash_len)
    output = " 签名哈希 | %s" % apk_info["sign_sha256"]
    Log.out(output)

    Log.out("-" * dash_len)
    output = " 签名详情 | %s" % apk_info["sign_detail"]
    Log.out(output)

    key_hashing = apk_info.get('key_hashing')
    if key_hashing != None:
        Log.out("-" * dash_len)
        output = " 散列密钥 | %s" % key_hashing
        Log.out(output)

    if apk_info["sign_file"] != None and len(apk_info["sign_file"]) > 0:
        Log.out("-" * dash_len)
        output = " 签名文件 | %s" % apk_info["sign_file"]
        Log.out(output)

    #Log.out("-" * dash_len)
    #output = " 内部摘要 | %s" % apk_info["classes_md5"]
    # Log.out(output)

    Log.out("-" * dash_len)
    output = " 文件摘要 | %s" % apk_info["apk_md5"]
    Log.out(output)

    Log.out("-" * dash_len)
    output = " 文件哈希 | %s" % apk_info["apk_sha1"]
    Log.out(output)

    Log.out("-" * dash_len)
    output = " 文件哈希 | %s" % apk_info["apk_sha256"]
    Log.out(output)
    Log.out("-" * dash_len)


# start ============================================================================================
if (len(sys.argv) < 2):
    Log.out("[Logging...] 脚本缺少参数 : %s <src_apk> 输出APK文件信息" %
            os.path.basename(sys.argv[0]), True)
    Log.out("                          : -m <file> 输出文件的MD5值")
    Log.out("                          : -s <string> 输出字符串的MD5值")
    Log.out("                          : -p <apk file> 输出APK详细信息")
    Log.out("                          : -i <apk file> 安装APK文件")
    Log.out("                          : -x <xapk file> 安装XAPK文件")
    Log.out("                          : -a <apk file> 输出APK AndroidManifest信息")
    Log.out("                          : -g <apk file> 打开APK的GP详情")
    Log.out("                          : -u <apk file> 检测APK的运行进程")
    Log.out("                          : -n <apk file> 模拟APK归因")
    sys.exit()

try:
    opts, args = getopt.getopt(sys.argv[1:], "pmsiaxgun")
    for op, value in opts:
        if (op == "-m"):
            FILE_MD5 = True
        elif (op == "-s"):
            STR_MD5 = True
        elif (op == "-p"):
            APK_INFO = True
        elif (op == "-i"):
            INSTALL_APK = True
        elif (op == "-x"):
            INSTALL_XAPK = True
        elif (op == "-a"):
            AXMLPRINTER = True
        elif (op == "-g"):
            OPEN_IN_GP = True
        elif op == '-u':
            CHECK_PROCESS = True
        elif op == '-n':
            OPEN_NON_ORGANIC = True
except getopt.GetoptError as err:
    Log.out(err)
    sys.exit()

# 求字符串的MD5值
if STR_MD5 == True:
    string_md5(args)
    sys.exit()

check_arg(args)
# 安装apk
if INSTALL_APK == True:
    install_apk(args)
    sys.exit()
# 安装apk
if INSTALL_XAPK == True:
    install_xapk(args)
    sys.exit()
# 打印Android xml 文件
if AXMLPRINTER == True:
    print_xml(args)
    sys.exit()

if FILE_MD5 == True:
    processFileMd5(args)
    max_len = calc_maxlen()
    dash_len = 13 + max_len
    Log.out("-" * dash_len)
    output = " 文件名称 | %s" % apk_info["apk_file"]
    Log.out(output)
    Log.out("-" * dash_len)
    output = " 文件摘要 | %s" % apk_info["apk_md5"]
    output += "\n"
    output += " 文件哈希 | %s" % apk_info["apk_sha1"]
    output += "\n"
    output += " 文件哈希 | %s" % apk_info["apk_sha256"]
    output += "\n"
    if apk_info.get('sign_md5') != None:
        output += "\n"
        output += ("-" * dash_len)
        output += "\n"
        output += " 签名摘要 | %s" % apk_info["sign_md5"]
    if apk_info.get('sign_sha1') != None:
        output += "\n"
        output += " 签名哈希 | %s" % apk_info["sign_sha1"]
    if apk_info.get('sign_sha256') != None:
        output += "\n"
        output += " 签名哈希 | %s" % apk_info["sign_sha256"]
    Log.out(output)
    Log.out("-" * dash_len)
elif APK_INFO == True:
    processapk(args, get_app_info)
    processapk(args, file_size)
    processapk(args, md5_signfile)
    processapk(args, file_md5)
    processapk(args, file_sh1)
    processapk(args, file_sh256)
    print_apkinfo()
    Log.out("")
elif OPEN_IN_GP == True:
    openApkGPInBrowser(args)
    sys.exit(0)
elif CHECK_PROCESS:
    check_apk_process(args)
elif OPEN_NON_ORGANIC == True:
    open_non_organic(args)
Common.pause()
