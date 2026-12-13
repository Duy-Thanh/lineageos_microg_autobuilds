#!/usr/bin/env python3
"""Resolve PRODUCT_PACKAGES of a partner_gms product makefile into an install plan.

Usage: microg_plan.py <repo_dir> <product_mk>  -> prints "src<TAB>dest" lines (dest relative to /product)
Fails loudly on anything it does not understand, instead of silently skipping it.
"""
import os, re, sys

repo, product_mk = sys.argv[1], sys.argv[2]

def die(msg):
    print(f"::error::{msg}", file=sys.stderr); sys.exit(1)

def logical_lines(path):
    buf = ""
    for raw in open(path):
        line = raw.split("#", 1)[0].rstrip("\n")
        if line.rstrip().endswith("\\"):
            buf += line.rstrip()[:-1] + " "; continue
        yield (buf + line).strip(); buf = ""
    if buf.strip(): yield buf.strip()

# 1. PRODUCT_PACKAGES from the product makefile (following -include $(LOCAL_PATH)/...)
wanted = []
def read_product(path):
    for l in logical_lines(path):
        m = re.match(r"PRODUCT_PACKAGES\s*\+?:?=\s*(.*)", l)
        if m: wanted.extend(m.group(1).split()); continue
        m = re.match(r"-?include\s+\$\(LOCAL_PATH\)/(\S+)$", l)
        if m: read_product(os.path.join(os.path.dirname(path), m.group(1))); continue
        if l: die(f"{path}: unsupported line: {l}")
read_product(product_mk)
if not wanted: die(f"No PRODUCT_PACKAGES in {product_mk}")

# 2. Parse every Android.mk into module dicts
modules = {}
for d, _, files in os.walk(repo):
    if "Android.mk" not in files or "/.git" in d: continue
    mk = os.path.join(d, "Android.mk"); cur = None
    for l in logical_lines(mk):
        if not l or l.startswith(("ifneq", "ifeq", "endif", "else", "LOCAL_PATH")): continue
        if "CLEAR_VARS" in l: cur = {"_dir": d, "_mk": mk}; continue
        if "BUILD_PREBUILT" in l:
            if not cur or "LOCAL_MODULE" not in cur: die(f"{mk}: prebuilt without LOCAL_MODULE")
            modules[cur["LOCAL_MODULE"]] = cur; cur = None; continue
        m = re.match(r"(LOCAL_\w+)\s*(\+?:?=)\s*(.*)", l)
        if m and cur is not None:
            k, op, v = m.groups()
            v = v.replace("$(LOCAL_MODULE)", cur.get("LOCAL_MODULE", ""))
            cur[k] = (cur.get(k, "") + " " + v).strip() if op == "+=" else v
            continue
        if l.startswith("include "): die(f"{mk}: unsupported include: {l}")
        die(f"{mk}: unrecognized line: {l}")

# 3. Expand LOCAL_REQUIRED_MODULES transitively
todo, seen = list(wanted), []
while todo:
    n = todo.pop(0)
    if n in seen: continue
    if n not in modules: die(f"Module '{n}' is not defined in any Android.mk")
    seen.append(n); todo += modules[n].get("LOCAL_REQUIRED_MODULES", "").split()

# 4. Map each module to a destination under /product
for n in seen:
    m = modules[n]; cls = m.get("LOCAL_MODULE_CLASS")
    srcs = m.get("LOCAL_SRC_FILES", "").split()
    if len(srcs) != 1: die(f"{n}: expected exactly one LOCAL_SRC_FILES, got {srcs}")
    src = os.path.join(m["_dir"], srcs[0])
    if cls == "APPS":
        if m.get("LOCAL_PRODUCT_MODULE") != "true": die(f"{n}: APK not marked as product module")
        sub = "priv-app" if m.get("LOCAL_PRIVILEGED_MODULE") == "true" else "app"
        dest = f"{sub}/{n}/{n}.apk"
    elif cls == "ETC":
        p = m.get("LOCAL_MODULE_PATH", "")
        if p.startswith("$(TARGET_OUT_PRODUCT_ETC)"):
            rel = "etc" + p[len("$(TARGET_OUT_PRODUCT_ETC)"):]
        elif not p and m.get("LOCAL_PRODUCT_MODULE") == "true":
            rel = "etc"
        else:
            die(f"{n}: unsupported or non-product LOCAL_MODULE_PATH '{p}'")
        dest = os.path.normpath(f"{rel}/{n}")
    else:
        die(f"{n}: unsupported LOCAL_MODULE_CLASS '{cls}'")
    print(f"{src}\t{dest}")