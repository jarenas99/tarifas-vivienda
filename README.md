# Servicio de tarifas · Programa Vivienda Sustentable

Servicio ligero de SENER-DGESE que publica, en un solo archivo `tarifas.json`, las tarifas que usa la herramienta de estimación de ahorros de vivienda:

- **Gas LP:** precios máximos por región y medio de venta que publica la **Comisión Nacional de Energía** cada semana.
- **Electricidad:** tarifas domésticas (1, 1A–1F) por bloque de consumo que publica **CFE** cada mes.
- **Ubicación:** relación municipio → región de gas LP (tomada de la propia lista de la CNE) y municipio → tarifa CFE (catálogo fijo).

En la herramienta, al elegir el estado y el municipio del proyecto, la tarifa eléctrica y el precio del gas se llenan solos.

## Cómo funciona

```
GitHub Actions (domingos y miércoles; día 2 de cada mes)
   └─ scripts/actualizar_tarifas.py
        ├─ descarga la lista vigente de la CNE ──► regiones y precios de gas LP
        ├─ consulta el portal de CFE ──────────► precios por bloque de cada tarifa
        └─ cruza con catalogos/municipios_tarifa_cfe.csv
   └─ guarda docs/tarifas.json  ──►  GitHub Pages  ──►  la herramienta HTML lo lee
```

Reglas del servicio:

- Si una fuente falla, se conserva el último dato publicado de esa fuente. Nunca se publica un archivo vacío.
- Si un precio sale fuera de rango (gas fuera de 10 a 40 $/kg, luz fuera de 0.30 a 8 $/kWh), no se publica nada y la ejecución queda marcada en rojo.
- El campo `fuentes` de `tarifas.json` dice si cada fuente se actualizó bien o si se conservó el dato anterior.

## Puesta en marcha (una sola vez)

1. En GitHub crea un repositorio **público** llamado `tarifas-vivienda` en la cuenta `jarenas99`. Debe ser público para que GitHub Pages sea gratuito; solo contiene tarifas oficiales que ya son públicas.
2. Sube el contenido de esta carpeta, incluida la carpeta oculta `.github`.
3. (Opcional) En **Settings → Pages**, elige *Deploy from a branch*, rama `main`, carpeta `/docs`.
4. En **Settings → Actions → General**, en *Workflow permissions*, elige *Read and write permissions*.
5. En **Actions → Actualizar tarifas**, pulsa *Run workflow* para la primera ejecución.

La herramienta lee el archivo directamente del repositorio en `https://raw.githubusercontent.com/jarenas99/tarifas-vivienda/main/docs/tarifas.json` (GitHub lo sirve con permiso para leerse desde cualquier página, con hasta 5 minutos de caché). No hace falta activar GitHub Pages; si se activa, también puede usarse `https://jarenas99.github.io/tarifas-vivienda/tarifas.json`. La dirección se cambia en *Datos de la vivienda → Dirección del servicio de tarifas*.

Mientras no corra la primera actualización, `docs/tarifas.json` trae **datos de ejemplo** y la herramienta los marca como tales.

## Formato de `tarifas.json` (esquema `tarifas-vivienda/1`)

```json
{
  "esquema": "tarifas-vivienda/1",
  "ejemplo": false,
  "actualizado": "2026-12-06T08:17:00-06:00",
  "fuentes": {"gas": "ok", "electricidad": "ok", "municipios_sin_tarifa_cfe": 0},
  "electricidad": {
    "fuente": "CFE · Tarifas domésticas de suministro básico",
    "vigencia": "2026-12-01",
    "iva": 0.16,
    "tarifas": {"1": {"basico": 1.125, "intermedio": 1.369, "excedente": 4.004}}
  },
  "gas": {
    "fuente": "CNE · Precios máximos de gas LP por región y medio de venta",
    "vigencia": {"desde": "2026-11-29", "hasta": "2026-12-05"},
    "regiones": {"Región 97": {"nombre": "Región 97", "kg": 20.20, "litro": 10.91}}
  },
  "municipios": [
    {"clave": "09015", "estado": "Ciudad de México", "municipio": "Cuauhtémoc", "tarifa": "1", "region_gas": "Región 97"}
  ]
}
```

- Precios de electricidad **sin IVA**; la herramienta aplica `iva`.
- Precios de gas LP **con IVA**, como los publica la CNE.

## Estado actual (3 de diciembre de 2026)

- **Gas LP (CNE): funcionando.** Se lee la lista oficial semanal: 220 regiones de precio y 2,468 municipios de los 32 estados. En la herramienta, el usuario elige estado y municipio y se carga el precio máximo vigente.
- **Electricidad (CFE): funcionando.** Se leen las páginas de cada tarifa del portal de CFE (`Tarifas/Tarifa1.aspx` … `Tarifa1F.aspx`) para los meses más recientes publicados: el último mes de verano y el mes más reciente fuera de verano. Por bloque se publica el promedio anual (6 meses de cada temporada) y los precios de cada temporada (`verano`, `fuera_verano`, con su mes, e `intermedio_alto` en 1C a 1F). CFE a veces publica precios con dos decimales (4.08 = 4.080); el lector acepta ambos.
- **La tarifa CFE la elige el usuario** (aparece en su recibo de luz). CFE asigna la tarifa por localidad según su temperatura media mensual en verano, no por municipio, así que la herramienta no la deduce de la ubicación; solo toma el precio vigente de la tarifa elegida. El campo `tarifa` de `municipios` y el catálogo `catalogos/municipios_tarifa_cfe.csv` quedan como referencia opcional.
- El servidor de CFE no envía completa su cadena de certificados; el script descarga el certificado intermedio desde la dirección que trae el propio certificado (como hace un navegador) y mantiene la verificación TLS.
- `muestras/` guarda en cada ejecución una copia de las páginas de CFE de las tarifas 1 y 1F, para diagnóstico.

## Mantenimiento

- **Catálogo CFE:** revisarlo una vez al año o cuando CFE reclasifique localidades.
- **Avisos de falla:** GitHub envía un correo al dueño del repositorio cuando una ejecución falla.
- **Migración a SENER:** el mismo script y el mismo `tarifas.json` pueden correr en un servidor institucional; basta con cambiar la dirección del servicio en la herramienta.
