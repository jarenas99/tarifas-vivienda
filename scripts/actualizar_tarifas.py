#!/usr/bin/env python3
"""
Servicio de tarifas · Programa Vivienda Sustentable (SENER-DGESE)

Genera docs/tarifas.json con:
  - Precios máximos de gas LP por región (CNE, publicación semanal).
  - Tarifas domésticas de electricidad por bloque (CFE, publicación mensual).
  - Catálogo municipio -> tarifa CFE y municipio -> región de gas LP.

Uso:
  python scripts/actualizar_tarifas.py                 # descarga de las fuentes oficiales
  python scripts/actualizar_tarifas.py --muestra-gas muestras/cne.xlsx --muestra-cfe muestras/cfe_1.html
                                                       # prueba con archivos guardados a mano

Reglas de seguridad del servicio:
  - Si una fuente falla, se conserva el último dato publicado de esa fuente (no se borra nada).
  - Si un precio sale fuera de rango razonable, el script se detiene sin publicar.
"""
import argparse, csv, datetime as dt, io, json, re, sys, unicodedata
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
SALIDA = RAIZ / "docs" / "tarifas.json"
CAT_CFE = RAIZ / "catalogos" / "municipios_tarifa_cfe.csv"

URL_CNE = "https://www.gob.mx/cne/articulos/precios-maximos-de-gas-lp-399035"
URL_CFE = "https://app.cfe.mx/Aplicaciones/CCFE/Tarifas/TarifasCRECasa/Casa.aspx"
TARIFAS = ["1", "1A", "1B", "1C", "1D", "1E", "1F"]
RANGO_GAS = (10.0, 40.0)    # $/kg con IVA
RANGO_ELEC = (0.3, 8.0)     # $/kWh sin IVA
UA = {"User-Agent": "Mozilla/5.0 (Programa Vivienda Sustentable SENER; servicio de tarifas)"}


def norm(t):
    """Texto en minúsculas, sin acentos ni espacios dobles (para comparar nombres)."""
    t = unicodedata.normalize("NFKD", str(t or "")).encode("ascii", "ignore").decode()
    return re.sub(r"\s+", " ", t).strip().lower()


def num(x):
    try:
        return float(str(x).replace("$", "").replace(",", "").strip())
    except ValueError:
        return None


# ---------------------------------------------------------------- Gas LP (CNE)
def descargar_cne():
    """Devuelve (bytes, nombre) del archivo vigente enlazado en la página de la CNE."""
    import requests
    from bs4 import BeautifulSoup
    html = requests.get(URL_CNE, headers=UA, timeout=60).text
    sopa = BeautifulSoup(html, "html.parser")
    enlaces = [a["href"] for a in sopa.find_all("a", href=True)
               if re.search(r"\.(xlsx?|pdf|csv)(\?|$)", a["href"], re.I)]
    if not enlaces:
        raise RuntimeError("No se encontró el archivo de precios en la página de la CNE")
    url = enlaces[0] if enlaces[0].startswith("http") else "https://www.gob.mx" + enlaces[0]
    r = requests.get(url, headers=UA, timeout=120)
    r.raise_for_status()
    return r.content, url.split("?")[0].rsplit("/", 1)[-1]


def filas_de_archivo(contenido, nombre):
    """Convierte el archivo de la CNE (Excel, CSV o PDF) en una lista de filas de texto."""
    ext = nombre.lower().rsplit(".", 1)[-1]
    if ext in ("xlsx", "xls"):
        import pandas as pd
        hojas = pd.read_excel(io.BytesIO(contenido), sheet_name=None, header=None, dtype=str)
        return [[("" if str(c) == "nan" else str(c)) for c in fila]
                for df in hojas.values() for fila in df.itertuples(index=False)]
    if ext == "csv":
        texto = contenido.decode("utf-8-sig", errors="replace")
        return list(csv.reader(io.StringIO(texto)))
    if ext == "pdf":
        import pdfplumber
        filas = []
        with pdfplumber.open(io.BytesIO(contenido)) as pdf:
            for pag in pdf.pages:
                for tabla in pag.extract_tables() or []:
                    filas += [[c or "" for c in f] for f in tabla]
        return filas
    raise RuntimeError(f"Formato no reconocido: {nombre}")


def interpretar_cne(filas, texto_vigencia=""):
    """
    Busca la fila de encabezados (Entidad/Estado, Municipio, Región, $/kg, $/litro)
    y arma las regiones y el catálogo municipio -> región.
    AJUSTAR con un archivo de muestra real si cambian los nombres de las columnas.
    """
    enc = None
    for i, f in enumerate(filas):
        n = [norm(c) for c in f]
        if any("municipio" in c for c in n) and any("kg" in c or "kilo" in c for c in n):
            enc = (i, n)
            break
    if not enc:
        raise RuntimeError("No se encontraron los encabezados esperados en la lista de la CNE")
    i0, n = enc
    col = lambda *claves: next((j for j, c in enumerate(n) if any(k in c for k in claves)), None)
    c_edo, c_mun = col("entidad", "estado"), col("municipio")
    c_reg, c_kg, c_lt = col("region"), col("kg", "kilo"), col("litro")
    regiones, muni = {}, {}
    edo_actual = ""
    for f in filas[i0 + 1:]:
        if c_mun is None or c_mun >= len(f):
            continue
        edo = (f[c_edo].strip() if c_edo is not None and c_edo < len(f) else "") or edo_actual
        edo_actual = edo
        mun = f[c_mun].strip()
        kg = num(f[c_kg]) if c_kg is not None and c_kg < len(f) else None
        lt = num(f[c_lt]) if c_lt is not None and c_lt < len(f) else None
        if not mun or kg is None:
            continue
        reg = (f[c_reg].strip() if c_reg is not None and c_reg < len(f) else "") or f"{edo} · {mun}"
        regiones.setdefault(reg, {"nombre": reg, "kg": kg, "litro": lt})
        muni[(norm(edo), norm(mun))] = {"estado": edo, "municipio": mun, "region_gas": reg}
    if not regiones:
        raise RuntimeError("La lista de la CNE no trajo precios")
    return regiones, muni, vigencia_de(texto_vigencia)


MESES = {m: i + 1 for i, m in enumerate("enero febrero marzo abril mayo junio julio agosto septiembre octubre noviembre diciembre".split())}


def vigencia_de(texto):
    """Lee 'del 29 de noviembre al 5 de diciembre de 2026' o 'del 15 al 21 de noviembre de 2026'."""
    hoy = dt.date.today()
    t = norm(texto)
    m = re.search(r"del? (\d{1,2})(?: de (\w+))?(?: de (\d{4}))? al (\d{1,2}) de (\w+)(?: de(?:l)? (\d{4}))?", t)
    if m:
        d1, mes1, a1, d2, mes2, a2 = m.groups()
        mes1 = mes1 or mes2
        if mes1 in MESES and mes2 in MESES:
            a2 = int(a2 or hoy.year)
            a1 = int(a1 or (a2 - 1 if MESES[mes1] > MESES[mes2] else a2))
            return {"desde": dt.date(a1, MESES[mes1], int(d1)).isoformat(),
                    "hasta": dt.date(a2, MESES[mes2], int(d2)).isoformat()}
    # Sin fechas en el título: la CNE publica de domingo a sábado, se toma la semana en curso.
    domingo = hoy - dt.timedelta(days=(hoy.weekday() + 1) % 7)
    return {"desde": domingo.isoformat(), "hasta": (domingo + dt.timedelta(days=6)).isoformat()}


# ---------------------------------------------------------- Electricidad (CFE)
def leer_certificado(datos, origen=""):
    """Acepta el certificado en DER, PEM o PKCS#7 (.p7c/.p7b), que es como lo publican algunas autoridades."""
    from cryptography import x509
    from cryptography.hazmat.primitives.serialization import pkcs7
    for f in (x509.load_der_x509_certificate, x509.load_pem_x509_certificate,
              lambda d: pkcs7.load_der_pkcs7_certificates(d)[0], lambda d: pkcs7.load_pem_pkcs7_certificates(d)[0]):
        try:
            return f(datos)
        except Exception:
            pass
    raise RuntimeError(f"No se pudo leer el certificado intermedio de {origen} ({datos[:40]!r})")


def bundle_con_intermedio(host):
    """
    Algunos servidores (como app.cfe.mx) no envían el certificado intermedio. Los navegadores
    lo descargan solos desde la dirección que trae el propio certificado (AIA); aquí se hace lo
    mismo y se arma un paquete de autoridades = certifi + intermedio. La verificación TLS se
    mantiene completa.
    """
    import ssl, tempfile, certifi, requests
    from cryptography import x509
    from cryptography.x509.oid import ExtensionOID, AuthorityInformationAccessOID
    from cryptography.hazmat.primitives.serialization import Encoding
    pem = ssl.get_server_certificate((host, 443))
    cert = x509.load_pem_x509_certificate(pem.encode())
    pems, actual = [], cert
    for _ in range(3):
        try:
            aia = actual.extensions.get_extension_for_oid(ExtensionOID.AUTHORITY_INFORMATION_ACCESS).value
        except x509.ExtensionNotFound:
            break
        urls = [d.access_location.value for d in aia if d.access_method == AuthorityInformationAccessOID.CA_ISSUERS]
        if not urls:
            break
        datos = requests.get(urls[0], timeout=30).content
        actual = leer_certificado(datos, urls[0])
        pems.append(actual.public_bytes(Encoding.PEM).decode())
        if actual.issuer == actual.subject:
            break
    f = tempfile.NamedTemporaryFile("w", suffix=".pem", delete=False)
    f.write(open(certifi.where()).read() + "\n" + "".join(pems))
    f.close()
    return f.name


def _postback(s, url, html, objetivo, valores):
    """Simula el cambio de un selector en una página ASP.NET (WebForms)."""
    from bs4 import BeautifulSoup
    sopa = BeautifulSoup(html, "html.parser")
    datos = {i["name"]: i.get("value", "") for i in sopa.select("input[type=hidden][name]")}
    for sel in sopa.find_all("select"):
        op = sel.find("option", selected=True) or sel.find("option")
        if sel.get("name") and op is not None:
            datos[sel["name"]] = op.get("value", "")
    datos.update(valores)
    datos["__EVENTTARGET"], datos["__EVENTARGUMENT"] = objetivo, ""
    r = s.post(url, data=datos, timeout=60)
    r.raise_for_status()
    return r.text


def _selector(html, fragmento):
    from bs4 import BeautifulSoup
    return next((x["name"] for x in BeautifulSoup(html, "html.parser").find_all("select")
                 if fragmento in x.get("name", "")), None)


def consultar_cfe(s, url, anio, mes, inicio_verano=4):
    """Página de una tarifa para un año y mes. inicio_verano: mes en que inicia el verano (2 a 5) en 1A-1F."""
    html = s.get(url, timeout=60).text
    extra = {}
    sel_anio = _selector(html, "ddAnio")
    if sel_anio and str(anio) != str(dt.date.today().year):
        html = _postback(s, url, html, sel_anio, {sel_anio: str(anio)})
        extra[sel_anio] = str(anio)
    ver = _selector(html, "ddMesVerano")
    if ver:
        html = _postback(s, url, html, ver, {**extra, ver: str(inicio_verano)})
        extra[ver] = str(inicio_verano)
    con = _selector(html, "ddMesConsulta")
    if not con:
        raise RuntimeError("No se encontró el selector de mes en " + url)
    return _postback(s, url, html, con, {**extra, con: str(mes)})


def meses_recientes(hoy=None):
    """
    Meses más recientes con precio publicado para cada temporada.
    El verano son 6 meses consecutivos que inician entre febrero y mayo, así que:
      - verano: el mes en curso si cae entre febrero y octubre; si no, el último octubre.
      - fuera de verano: el mes en curso si no es mayo, junio ni julio (que siempre son verano); si no, abril.
    Devuelve ((anio, mes, inicio_verano) verano, (anio, mes, inicio_verano) fuera).
    """
    hoy = hoy or dt.date.today()
    a, m = hoy.year, hoy.month
    if 2 <= m <= 10:
        ver = (a, m, max(2, min(5, m)))
    else:
        ver = (a if m >= 11 else a - 1, 10, 5)
    if m in (5, 6, 7):
        fue = (a, 4, 5)
    else:
        fue = (a, m, 2 if m in (8, 9, 10) else 5)   # fuera del verano elegido
    return ver, fue


def descargar_cfe():
    """
    El portal de CFE tiene una página por tarifa doméstica (Tarifa1.aspx ... Tarifa1F.aspx) con
    selectores de año, mes de inicio del verano (1A-1F) y mes de consulta.
    Devuelve {tarifa: {"verano": html, "fuera": html, "meses": {...}}} con los meses más recientes.
    """
    import requests
    s = requests.Session()
    s.headers.update(UA)
    try:
        s.get(URL_CFE, timeout=60)
    except requests.exceptions.SSLError:
        s.verify = bundle_con_intermedio("app.cfe.mx")
    base = URL_CFE.rsplit("/", 1)[0] + "/Tarifas/Tarifa{}.aspx"
    ver, fue = meses_recientes()
    salida = {}
    (RAIZ / "muestras").mkdir(exist_ok=True)
    for t in TARIFAS:
        url = base.format(t)
        salida[t] = {"verano": consultar_cfe(s, url, *ver), "fuera": consultar_cfe(s, url, *fue),
                     "meses": {"verano": f"{ver[0]}-{ver[1]:02d}", "fuera_verano": f"{fue[0]}-{fue[1]:02d}"}}
        if t in ("1", "1F"):
            for k in ("verano", "fuera"):
                (RAIZ / "muestras" / f"cfe_{t}_{k}.html").write_text(salida[t][k], encoding="utf-8")
    return salida


def interpretar_cfe(html):
    """
    Extrae $/kWh de los bloques de una página de CFE. La tabla de cuotas tiene una fila por bloque:
    ['Consumo básico', '1.110', 'por cada uno de los primeros 75 ...'].
    Solo se leen filas sin tablas anidadas; el precio es la primera celda con dos o tres decimales
    (CFE a veces omite el cero final: 4.08 = 4.080).
    """
    from bs4 import BeautifulSoup
    r = {}
    for tr in BeautifulSoup(html, "html.parser").find_all("tr"):
        if tr.find("table"):
            continue
        celdas = [c.get_text(" ", strip=True) for c in tr.find_all(["td", "th"])]
        if len(celdas) < 2:
            continue
        etiqueta = norm(celdas[0])
        precio = next((float(c) for c in celdas[1:] if re.fullmatch(r"[0-9]+\.[0-9]{2,3}", c.strip())), None)
        if precio is None or "consumo" not in etiqueta:
            continue
        if "intermedio alto" in etiqueta:
            clave = "intermedio_alto"
        elif "intermedio" in etiqueta:
            clave = "intermedio"
        elif "basico" in etiqueta:
            clave = "basico"
        elif "excedente" in etiqueta:
            clave = "excedente"
        else:
            continue
        r.setdefault(clave, precio)
    return r


# ------------------------------------------------------------------- Catálogos
def leer_catalogo_cfe():
    """clave INEGI, estado, municipio, tarifa CFE (catálogo fijo, se revisa cada año)."""
    cat = {}
    if CAT_CFE.exists():
        with open(CAT_CFE, encoding="utf-8") as f:
            for r in csv.DictReader(f):
                cat[(norm(r["estado"]), norm(r["municipio"]))] = r
    return cat


# ----------------------------------------------------------------- Principal
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--muestra-gas", help="Archivo de la CNE guardado a mano (xlsx, csv o pdf)")
    ap.add_argument("--muestra-cfe", nargs="*", help="Páginas de CFE guardadas: tarifa=archivo.html")
    a = ap.parse_args()

    previo = json.loads(SALIDA.read_text(encoding="utf-8")) if SALIDA.exists() else {}
    if previo.get("ejemplo"):
        previo = {}
    nuevo = {"esquema": "tarifas-vivienda/1", "ejemplo": False,
             "actualizado": dt.datetime.now(dt.timezone(dt.timedelta(hours=-6))).isoformat(timespec="seconds"),
             "fuentes": {}}

    # Gas LP
    try:
        if a.muestra_gas:
            p = Path(a.muestra_gas)
            contenido, nombre = p.read_bytes(), p.name
        else:
            contenido, nombre = descargar_cne()
        filas = filas_de_archivo(contenido, nombre)
        titulo = " ".join(" ".join(map(str, f)) for f in filas[:6]) + " " + nombre
        regiones, muni_gas, vig = interpretar_cne(filas, titulo)
        malos = [r for r in regiones.values() if not (RANGO_GAS[0] <= r["kg"] <= RANGO_GAS[1])]
        if malos:
            raise SystemExit(f"Precios de gas fuera de rango, no se publica: {malos[:3]}")
        nuevo["gas"] = {"fuente": "CNE · Precios máximos de gas LP por región y medio de venta",
                        "url": URL_CNE, "vigencia": vig, "regiones": regiones}
        nuevo["fuentes"]["gas"] = "ok"
    except SystemExit:
        raise
    except Exception as e:
        print("AVISO gas:", e, file=sys.stderr)
        if "gas" not in previo:
            raise SystemExit("Sin datos de gas y sin publicación previa: no se publica.")
        nuevo["gas"], muni_gas = previo["gas"], None
        nuevo["fuentes"]["gas"] = f"error, se conserva lo publicado: {e}"

    # Electricidad
    try:
        if a.muestra_cfe:
            paginas = dict(x.split("=", 1) for x in a.muestra_cfe)
            paginas = {t: Path(f).read_text(encoding="utf-8", errors="replace") for t, f in paginas.items()}
        else:
            paginas = descargar_cfe()
        tarifas = {}
        for t, h in paginas.items():
            if isinstance(h, dict):
                ver, fue = interpretar_cfe(h["verano"]), interpretar_cfe(h["fuera"])
                # Promedio anual: 6 meses de verano y 6 fuera de verano. Si una temporada aún no tiene
                # precios publicados (p. ej. el verano del año en curso), se usa la otra.
                prom = {}
                for b in ("basico", "intermedio", "excedente"):
                    vals = [x[b] for x in (ver, fue) if b in x]
                    if vals:
                        prom[b] = round(sum(vals) / len(vals), 4)
                if prom:
                    meses = h.get("meses", {})
                    if ver: ver["mes"] = meses.get("verano", "")
                    if fue: fue["mes"] = meses.get("fuera_verano", "")
                    tarifas[t] = {**prom, "verano": ver, "fuera_verano": fue}
            else:
                tarifas[t] = interpretar_cfe(h)
        tarifas = {t: v for t, v in tarifas.items() if v}
        if not tarifas:
            raise RuntimeError("No se pudieron leer precios de CFE")
        for t, v in tarifas.items():
            for b, p in ((b, p) for b, p in v.items() if isinstance(p, (int, float))):
                if not (RANGO_ELEC[0] <= p <= RANGO_ELEC[1]):
                    raise SystemExit(f"Tarifa {t} {b} fuera de rango ({p}), no se publica.")
        nuevo["electricidad"] = {"fuente": "CFE · Tarifas domésticas de suministro básico", "url": URL_CFE,
                                 "vigencia": dt.date.today().replace(day=1).isoformat(), "iva": 0.16, "tarifas": tarifas}
        nuevo["fuentes"]["electricidad"] = "ok"
    except SystemExit:
        raise
    except Exception as e:
        print("AVISO electricidad:", e, file=sys.stderr)
        nuevo["electricidad"] = previo.get("electricidad") or {
            "fuente": "CFE · Tarifas domésticas de suministro básico", "url": URL_CFE,
            "vigencia": "", "iva": 0.16, "tarifas": {}}
        nuevo["fuentes"]["electricidad"] = f"error, se conserva lo publicado: {e}"

    # Municipios: región de gas (de la propia lista de la CNE) + tarifa CFE (catálogo fijo)
    cat = leer_catalogo_cfe()
    previos = {(norm(m["estado"]), norm(m["municipio"])): m for m in previo.get("municipios", [])}
    base = muni_gas if muni_gas else {k: {"estado": v["estado"], "municipio": v["municipio"], "region_gas": v["region_gas"]}
                                      for k, v in previos.items()}
    municipios, sin_tarifa = [], 0
    for k, m in base.items():
        c = cat.get(k, {})
        tarifa = c.get("tarifa") or previos.get(k, {}).get("tarifa") or ""
        sin_tarifa += 0 if tarifa else 1
        municipios.append({"clave": c.get("clave") or f"{m['estado']}|{m['municipio']}", "estado": m["estado"], "municipio": m["municipio"],
                           "tarifa": tarifa, "region_gas": m["region_gas"]})
    municipios.sort(key=lambda m: (norm(m["estado"]), norm(m["municipio"])))
    nuevo["municipios"] = municipios
    nuevo["fuentes"]["municipios_sin_tarifa_cfe"] = sin_tarifa

    g = nuevo["gas"]
    print("Gas:", len(g["regiones"]), "regiones · vigencia", g["vigencia"], "· ejemplos:",
          list(g["regiones"].items())[:3])
    print("Electricidad:", nuevo["electricidad"].get("tarifas"))
    print("Fuentes:", nuevo["fuentes"])
    SALIDA.parent.mkdir(parents=True, exist_ok=True)
    SALIDA.write_text(json.dumps(nuevo, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"Publicado {SALIDA.relative_to(RAIZ)}: {len(nuevo['gas']['regiones'])} regiones de gas, "
          f"{len(nuevo['electricidad']['tarifas'])} tarifas CFE, {len(municipios)} municipios "
          f"({sin_tarifa} sin tarifa CFE en el catálogo).")


if __name__ == "__main__":
    main()
