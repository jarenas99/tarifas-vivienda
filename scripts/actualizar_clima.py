#!/usr/bin/env python3
"""
Clima de año típico (TMYx) por estación para el módulo de ventilación cruzada.

Fuente: climate.onebuilding.org, archivos EPW TMYx de México (región WMO 4).
Publica:
  docs/clima/index.json        lista de estaciones (id, nombre, estado, lat, lon, periodo)
  docs/clima/<id>.json          8,760 horas: temperatura de bulbo seco (°C x10),
                                velocidad del viento (m/s x10) y dirección (grados)

Uso:  python scripts/actualizar_clima.py
"""
import io, json, re, sys, zipfile, datetime as dt
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
SAL = RAIZ / "docs" / "clima"
BASE = "https://climate.onebuilding.org/WMO_Region_4_North_and_Central_America/MEX_Mexico/"
UA = {"User-Agent": "Mozilla/5.0 (Programa Vivienda Sustentable SENER; clima)"}


def elegir_archivos(html):
    """Un archivo por estación: el TMYx general si existe; si no, el periodo más reciente."""
    links = sorted(set(re.findall(r'href="([^"]*?MEX_[^"/]+?_TMYx(?:\.\d{4}-\d{4})?\.zip)"', html)))
    por_est = {}
    for l in links:
        m = re.search(r"MEX_([A-Z]{2,3})_(.+?)\.(\d{5,6})_TMYx(?:\.(\d{4})-(\d{4}))?\.zip$", l)
        if not m:
            continue
        edo, nombre, wmo, a1, a2 = m.groups()
        rango = int(a2) if a2 else 9999  # el general tiene prioridad
        if wmo not in por_est or rango > por_est[wmo][0]:
            por_est[wmo] = (rango, l, edo, nombre, f"{a1}-{a2}" if a1 else "TMYx")
    return por_est


def leer_epw(texto):
    lineas = texto.splitlines()
    loc = lineas[0].split(",")
    t, v, d = [], [], []
    for ln in lineas[8:]:
        f = ln.split(",")
        if len(f) < 22:
            continue
        t.append(round(float(f[6]) * 10))
        v.append(round(float(f[21]) * 10))
        d.append(int(float(f[20])))
    return loc, t, v, d


def main():
    import requests
    html = requests.get(BASE + "index.html", headers=UA, timeout=120).text
    est = elegir_archivos(html)
    print("Estaciones encontradas:", len(est))
    SAL.mkdir(parents=True, exist_ok=True)
    indice, fallas = [], []
    for wmo, (_, link, edo, nombre, periodo) in sorted(est.items()):
        url = link if link.startswith("http") else BASE + link.lstrip("./")
        try:
            z = zipfile.ZipFile(io.BytesIO(requests.get(url, headers=UA, timeout=120).content))
            epw = next(n for n in z.namelist() if n.lower().endswith(".epw"))
            loc, t, v, d = leer_epw(z.read(epw).decode("latin-1"))
            if len(t) < 8760:
                raise ValueError(f"solo {len(t)} horas")
            t, v, d = t[:8760], v[:8760], d[:8760]
            (SAL / f"{wmo}.json").write_text(json.dumps({"id": wmo, "t": t, "v": v, "d": d}, separators=(",", ":")),
                                             encoding="utf-8")
            indice.append({"id": wmo, "nombre": nombre.replace(".", " ").replace("AP", "Aeropuerto").strip(),
                           "estado": loc[2].strip() if len(loc) > 2 else edo, "clave_edo": edo,
                           "lat": float(loc[6]), "lon": float(loc[7]), "periodo": periodo,
                           "tmed": round(sum(t) / len(t) / 10, 1)})
        except Exception as e:
            fallas.append((wmo, nombre, str(e)))
    indice.sort(key=lambda x: (x["clave_edo"], x["nombre"]))
    (SAL / "index.json").write_text(json.dumps({
        "esquema": "clima-vivienda/1", "fuente": "climate.onebuilding.org · TMYx (año meteorológico típico)",
        "url": BASE, "actualizado": dt.date.today().isoformat(),
        "unidades": {"t": "°C x10", "v": "m/s x10 (10 m, campo abierto)", "d": "grados desde el norte"},
        "estaciones": indice}, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"Publicadas {len(indice)} estaciones; fallas {len(fallas)}: {fallas[:5]}")
    if not indice:
        sys.exit("No se publicó ninguna estación.")


if __name__ == "__main__":
    main()
