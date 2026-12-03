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
3. En **Settings → Pages**, elige *Deploy from a branch*, rama `main`, carpeta `/docs`.
4. En **Settings → Actions → General**, en *Workflow permissions*, elige *Read and write permissions*.
5. En **Actions → Actualizar tarifas**, pulsa *Run workflow* para la primera ejecución.

El archivo queda publicado en `https://jarenas99.github.io/tarifas-vivienda/tarifas.json`, que es la dirección que trae configurada la herramienta (se puede cambiar en *Datos de la vivienda → Dirección del servicio de tarifas*).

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

## Pendientes antes de la primera ejecución real

1. **Archivos de muestra.** Guarda en `muestras/` una lista semanal de la CNE tal como se descarga, y la página de resultados de CFE para una tarifa (en el navegador, *Guardar como → Página web, solo HTML*). Con ellas se ajustan y prueban los lectores:
   ```
   python scripts/actualizar_tarifas.py --muestra-gas muestras/cne.xlsx --muestra-cfe 1=muestras/cfe_1.html 1C=muestras/cfe_1C.html
   ```
2. **Catálogo municipio → tarifa CFE** (`catalogos/municipios_tarifa_cfe.csv`). Hoy solo trae 5 municipios de ejemplo. Debe completarse con la tarifa que CFE asigna a cada municipio, de preferencia con información oficial de CFE. Los municipios que no estén en el catálogo aparecen en la herramienta con el precio del gas, y la tarifa eléctrica se captura a mano.
3. **Primera ejecución.** Revisa en *Actions* que termine en verde y que `fuentes` diga `ok` en ambas fuentes.

## Mantenimiento

- **Catálogo CFE:** revisarlo una vez al año o cuando CFE reclasifique localidades.
- **Avisos de falla:** GitHub envía un correo al dueño del repositorio cuando una ejecución falla.
- **Migración a SENER:** el mismo script y el mismo `tarifas.json` pueden correr en un servidor institucional; basta con cambiar la dirección del servicio en la herramienta.
