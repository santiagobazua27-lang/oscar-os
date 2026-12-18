"""Comprueba que los nombres de paquete de oscard.doctor existen en los repositorios oficiales.

    python tools/comprobar_paquetes.py . resolute     (el segundo argumento: otra versión de Ubuntu)
    OSCAR_SOLO=greetd,cliphist python tools/comprobar_paquetes.py .   (solo esos nombres lógicos)

Consulta los índices públicos (archlinux.org, mdapi.fedoraproject.org, packages.debian.org y
packages.ubuntu.com) solo con nombres de paquete. Tarda varios minutos: packages.ubuntu.com es lento.
"""
import json, os, re, sys, time, urllib.error, urllib.request
from concurrent.futures import ThreadPoolExecutor
sys.path.insert(0, sys.argv[1] if len(sys.argv) > 1 else ".")
from oscard.doctor import FAMILIES, PACKAGES
from oscard.net import urlopen
UA = {"User-Agent": "oscar-os-package-check/0.1"}
UBUNTU = sys.argv[2] if len(sys.argv) > 2 else "resolute"
SOLO = {x for x in os.environ.get("OSCAR_SOLO", "").split(",") if x}
if SOLO:
    PACKAGES = {k: v for k, v in PACKAGES.items() if k in SOLO}

def get(url):
    for attempt in range(4):
        try:
            with urlopen(urllib.request.Request(url, headers=UA), timeout=30) as r:
                return r.status, r.read().decode("utf-8", "replace")
        except urllib.error.HTTPError as e:
            return e.code, ""
        except Exception:
            time.sleep(1.5 * (attempt + 1))
    return 0, ""

def arch(name):
    st, body = get(f"https://archlinux.org/packages/search/json/?name={name}")
    if st != 200: return f"?{st}"
    return ",".join(sorted({r["repo"] for r in json.loads(body).get("results", [])})) or "NO"

def fedora(name, branch):
    st, _ = get(f"https://mdapi.fedoraproject.org/{branch}/pkg/{name}")
    return "sí" if st == 200 else ("NO" if st in (400, 404) else f"?{st}")

def deb(site, suite, name):
    st, body = get(f"https://{site}/{suite}/{name}")
    t = re.search(r"<title>(.*?)</title>", body, re.S)
    t = t.group(1) if t else ""
    if "Details of package" in t: return "sí"
    if "Error" in t: return "NO"
    return f"?{st}"

cols = [("arch", lambda n: arch(n), 2), ("f44", lambda n: fedora(n, "f44"), 1), ("f45", lambda n: fedora(n, "f45"), 1),
        ("rawhide", lambda n: fedora(n, "rawhide"), 1),
        ("deb13", lambda n: deb("packages.debian.org", "trixie", n), 0), ("ub24.04", lambda n: deb("packages.ubuntu.com", "noble", n), 0),
        ("ub" + UBUNTU, lambda n: deb("packages.ubuntu.com", UBUNTU, n), 0)]
jobs = []
for col, fn, fam in cols:
    names = sorted({alt for v in PACKAGES.values() for item in v[fam].split() for alt in item.split("|")})
    jobs += [(col, n, fn) for n in names]
with ThreadPoolExecutor(5) as ex:
    res = list(ex.map(lambda j: (j[0], j[1], j[2](j[1])), jobs))
table = {}
for col, n, r in res: table.setdefault(col, {})[n] = r
for logical, per in PACKAGES.items():
    print(f"{logical}")
    for fam_i, fam in enumerate(FAMILIES):
        for item in per[fam_i].split():
            for alt in item.split("|"):
                marks = [f"{c}={table[c].get(alt, '-')}" for c, _, f in cols if f == fam_i]
                print(f"   {fam:6} {alt:36} " + "  ".join(marks))
