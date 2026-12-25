# LGD por recuperos (workout LGD)

Proyecto en Python que calcula la **pérdida dado el default (LGD)** con el **método de recuperos** (*workout LGD*): se siguen los pagos y los gastos de cada crédito después del default, se traen a valor presente y se mide qué parte de la deuda no se recuperó.

Trabaja con una cartera **sintética** de 4,000 créditos en default (hipotecarios, vehiculares, pyme y de consumo) generada por un script, así que puedes replicarlo de principio a fin sin datos reales.

Está pensado para quien empieza en riesgo de crédito y quiere entender, con código corto, de dónde sale la LGD que se usa en la pérdida esperada de IFRS 9.

## Objetivo

- Entender qué es la LGD y cómo se calcula a partir de los recuperos reales de cada crédito.
- Descontar los recuperos y los costos con la tasa de interés efectiva, como pide IFRS 9.
- Separar los créditos que se curan de los que terminan en venta de garantía o cobranza.
- Tratar bien los procesos de recupero que todavía no terminan (*workouts* abiertos).
- Ver cómo cambia la LGD con el tipo de crédito, el LTV y el año de crisis.

## ¿Qué aprenderás?

| Tema | Dónde está |
|---|---|
| Simular defaults con curas, ventas de garantía y cobranza | `src/generar_datos.py` |
| Traer flujos a valor presente con la tasa efectiva (numpy) | `factor_descuento` en `src/lgd_workout.py` |
| Calcular la LGD de cada crédito y acotarla entre 0 y 1 | `lgd_por_credito` |
| Decidir qué cohortes ya están maduras para promediar | `madurez_por_cohorte` |
| LGD por segmento, simple y ponderada por EAD | `resumen_por_segmento` |
| LGD de crisis (*downturn*) y curva de recupero | `lgd_crisis` y `curva_recupero` |
| Pruebas que validan los cálculos | `tests/test_lgd.py` |

## Cómo funciona

```mermaid
flowchart LR
    A["generar_datos.py<br/>4,000 créditos en default"] --> B["data/creditos_default.csv"]
    A --> C["data/flujos_recupero.csv<br/>recuperos y costos por mes"]
    B --> D["Valor presente a la fecha<br/>del default con la tasa efectiva"]
    C --> D
    D --> E["LGD de cada crédito<br/>acotada entre 0 y 1"]
    E --> F{"¿Workout cerrado y<br/>cohorte madura?"}
    F -- "No" --> G["Se excluye del promedio"]
    F -- "Sí" --> H["LGD por segmento,<br/>LTV y año de default"]
    H --> I["LGD de crisis y<br/>curva de recupero"]
    H --> J["reports/ con CSV,<br/>resumen y gráficos"]
    I --> J
```

### Los datos

`data/creditos_default.csv` tiene una fila por crédito que cayó en default entre enero de 2018 y diciembre de 2024:

| id_credito | segmento | mes_default | ead | tasa_efectiva_anual | ltv | valor_garantia | camino | estado_workout | mes_cierre |
|---|---|---|---:|---:|---:|---:|---|---|---|
| L00002 | Vehicular | 2020-05 | 47,186.08 | 0.1423 | 0.903 | 52,254.80 | venta_garantia | cerrado | 2022-06 |
| L00003 | Pyme | 2022-05 | 60,275.80 | 0.1649 | 0.411 | 146,656.45 | cura | cerrado | 2023-05 |

- **EAD** es el saldo en soles al momento del default.
- **LTV** es el préstamo dividido entre el valor de la garantía. Consumo no tiene garantía.
- **camino** dice cómo terminó el caso: `cura` (el cliente se puso al día), `venta_garantia` (el banco vendió el inmueble, vehículo o bien) o `cobranza` (crédito sin garantía cobrado poco a poco).
- La **fecha de corte** es diciembre de 2025. Un caso que todavía tiene pagos o gastos pendientes a esa fecha queda como `abierto`.

`data/flujos_recupero.csv` tiene una fila por mes con cada pago recibido (`recupero`) o gasto de cobranza (`costo`), como honorarios legales, comisiones de venta o de la agencia de cobranza. Solo incluye lo ocurrido hasta la fecha de corte.

Las reglas con las que se simulan los recuperos están en `src/config.py`: probabilidad de cura, meses hasta vender la garantía, castigo al venderla y cuánto se cobra sin garantía. Para los créditos que caen en default en 2020 se simula una crisis: sus garantías se venden más baratas y se les cobra menos.

### La LGD de un crédito

Cada recupero y cada costo se trae a valor presente a la fecha del default con la **tasa de interés efectiva** del crédito, que es la tasa que IFRS 9 pide para descontar las pérdidas. Un flujo $F_t$ que llega $t$ meses después del default vale hoy:

$$
\mathrm{VP}(F_t) = \frac{F_t}{(1+r)^{t/12}}
$$

donde $r$ es la tasa efectiva anual. La LGD del crédito es lo que no se recuperó, neto de costos, como proporción del EAD:

$$
\mathrm{LGD} = 1 - \frac{\sum_t \mathrm{VP}(\mathrm{Recupero}_t) - \sum_t \mathrm{VP}(\mathrm{Costo}_t)}{\mathrm{EAD}}
$$

Si el resultado sale menor que 0 (se recuperó más que la deuda) o mayor que 1 (los costos superaron a los recuperos), se acota a ese rango.

**El tiempo cuesta.** Recuperar 100 soles en 3 años no es lo mismo que recuperarlos hoy. Por eso la LGD descontada casi siempre es mayor que la que se calcula sin descontar. La excepción son los casos en los que casi no se recupera nada y los gastos llegan al final: al descontar, esos gastos pesan un poco menos.

### Cura y no cura

Una LGD de segmento se puede leer como la mezcla de dos poblaciones:

$$
\mathrm{LGD} = p_{\mathrm{cura}} \cdot \mathrm{LGD}_{\mathrm{cura}} + (1 - p_{\mathrm{cura}}) \cdot \mathrm{LGD}_{\mathrm{no\ cura}}
$$

Los créditos que se curan pierden casi nada, solo gastos. Los demás pierden mucho más. Por eso la distribución de la LGD suele tener dos jorobas y el promedio solo no describe bien a ningún crédito. La fórmula se cumple con el promedio simple; con el promedio ponderado por EAD la tasa de cura también debe ponderarse por EAD.

### Workouts abiertos y cohortes maduras

Si se promedian solo los casos cerrados de todos los años, los defaults recientes aportan sobre todo curas (que terminan rápido), mientras que las ventas de garantía, que tardan años, siguen abiertas. Eso **subestima** la LGD.

Para evitarlo, se usa solo los años de default en los que al menos el 90% de los casos ya cerró (cohortes maduras) y, dentro de ellos, solo los casos cerrados.

### LGD simple y ponderada por EAD

- **Promedio simple:** cada crédito pesa lo mismo. Responde "¿cuánto pierde un crédito típico?".
- **Ponderada por EAD:** los créditos grandes pesan más. Responde "¿qué parte del dinero en default se pierde?". Es la que se usa en este proyecto para los cuadros por segmento.

## Estructura

```text
workout-lgd/
├── src/
│   ├── config.py           # segmentos, parámetros de simulación y fechas
│   ├── generar_datos.py    # crea los dos CSV de data/
│   └── lgd_workout.py      # calcula la LGD, los cuadros y los gráficos
├── data/
│   ├── creditos_default.csv
│   └── flujos_recupero.csv
├── reports/
│   ├── lgd_por_credito.csv
│   ├── lgd_por_segmento.csv
│   ├── lgd_por_anio.csv
│   ├── lgd_por_ltv.csv
│   ├── lgd_crisis.csv
│   ├── curva_recupero.csv
│   ├── resumen.md
│   └── img/                # gráficos PNG
├── tests/
│   └── test_lgd.py
└── requirements.txt
```

## Pasos para replicarlo

1. Clona el repositorio y entra a la carpeta.

   ```bash
   git clone https://github.com/cordovatorres8/workout-lgd.git
   cd workout-lgd
   ```

2. Crea un entorno virtual e instala las librerías. Necesitas Python 3.10 o más reciente.

   ```bash
   python -m venv .venv
   # Windows: .venv\Scripts\activate
   # Mac o Linux: source .venv/bin/activate
   pip install -r requirements.txt
   ```

3. Genera la cartera sintética. La semilla es fija, así que obtendrás los mismos datos.

   ```bash
   python src/generar_datos.py
   ```

4. Calcula la LGD. Las salidas quedan en `reports/`.

   ```bash
   python src/lgd_workout.py
   ```

5. Corre las pruebas.

   ```bash
   python -m pytest -q
   ```

## Resultados

De los 4,000 créditos en default, 3,269 tienen el workout cerrado. Las cohortes de 2018 a 2021 están maduras y aportan 2,304 créditos para promediar. Solo 1 crédito tuvo que acotarse.

| Segmento | Casos | Tasa de cura (%) | LGD cura (%) | LGD no cura (%) | LGD ponderada por EAD (%) | LGD sin descontar (%) |
|---|---:|---:|---:|---:|---:|---:|
| Hipotecario | 568 | 42.4 | 0.8 | 30.0 | 17.9 | 8.1 |
| Vehicular | 457 | 23.4 | 1.0 | 44.5 | 34.6 | 27.8 |
| Pyme | 341 | 20.8 | 1.1 | 44.0 | 35.1 | 19.6 |
| Consumo | 938 | 14.1 | 1.3 | 82.4 | 70.5 | 67.0 |

- **Consumo** es el segmento con mayor LGD (70.5%): no tiene garantía y se cura poco.
- **Hipotecario** tiene la LGD más baja (17.9%) por dos razones: el 42.4% de los casos se cura y la garantía suele cubrir buena parte de la deuda.
- **Descontar importa:** en hipotecario la LGD sin descontar es 8.1% y la descontada 17.9%. La venta de un inmueble tarda entre 18 y 48 meses, y ese tiempo es pérdida.
- **Las curas casi no pierden** (alrededor de 1%), mientras que los casos que no se curan pierden entre 30% y 82% según el segmento.

![Distribución de la LGD por segmento](reports/img/distribucion_lgd.png)

Las dos jorobas de cada gráfico son las curas (celeste, cerca de 0) y los casos que no se curan.

![Curva de recupero por segmento](reports/img/curva_recupero.png)

La curva muestra cuánto del EAD se ha recuperado, neto de gastos y en valor presente, según los meses que pasaron desde el default. El valor final de cada curva es 1 menos la LGD ponderada del segmento. Vehicular recupera casi todo en el primer año y medio, cuando se vende el vehículo; consumo se estanca pronto en un nivel bajo; e hipotecario sigue recuperando hasta los 4 años.

### LTV

| Tramo LTV | Hipotecario (%) | Vehicular (%) | Pyme (%) |
|---|---:|---:|---:|
| < 60% | 7.1 | - | 16.2 |
| 60-80% | 13.4 | 26.6 | 30.0 |
| 80-100% | 22.4 | 35.6 | 39.5 |
| 100-120% | 26.6 | 39.5 | 47.0 |
| >= 120% | - | - | 48.4 |

![LGD por tramo de LTV](reports/img/lgd_por_ltv.png)

Cuanto más grande es el préstamo frente a la garantía, más se pierde. Los tramos con menos de 20 casos no se muestran.

### Crisis y madurez de las cohortes

| Segmento | LGD largo plazo (%) | LGD 2020 (%) | Ajuste por crisis (p.p.) |
|---|---:|---:|---:|
| Hipotecario | 17.9 | 21.6 | 3.8 |
| Vehicular | 34.6 | 44.2 | 9.6 |
| Pyme | 35.1 | 43.9 | 8.8 |
| Consumo | 70.5 | 73.3 | 2.9 |

![LGD por año de default y madurez](reports/img/lgd_por_anio.png)

- En 2020 la LGD sube en todos los segmentos; vehicular y pyme son los más sensibles porque dependen más del precio de venta de la garantía.
- El gráfico de la derecha muestra por qué solo se usan 2018 a 2021: en 2022 cerró el 86.1% de los casos y en 2024 solo el 29.4%.
- Si se promediaran todos los casos cerrados, sin mirar la madurez, la LGD de hipotecario saldría 14.4% en vez de 17.9%: subestimada por las curas rápidas de los años recientes.

El detalle completo, incluida la madurez de cada año, está en `reports/resumen.md`.

> Los datos son sintéticos. Los créditos, montos y recuperos no corresponden a personas ni empresas reales.

## Supuestos y límites

- **Curas definitivas:** un crédito curado no vuelve a caer en default. En la práctica una parte recae y su pérdida se suma a la del primer default.
- **Tasa de descuento:** se usa la tasa efectiva del crédito, como en IFRS 9. Para capital regulatorio (Basilea) se suele usar otra tasa que incluye una prima por riesgo.
- **Cohortes inmaduras:** aquí simplemente se excluyen. Otra opción es estimar lo que falta recuperar de los casos abiertos con la curva de recupero de las cohortes maduras.
- **Crisis:** se toma el año 2020 como el año malo. IFRS 9 no pide una LGD de crisis, sino ajustar la LGD con escenarios macroeconómicos (*forward-looking*); el ajuste de crisis muestra cuánto puede moverse la LGD con el ciclo.
- **EAD fijo:** se toma el saldo al momento del default. Desembolsos o intereses posteriores se tratan dentro de los recuperos.

## Ideas para seguir practicando

- Ajustar un modelo de LGD por crédito (por ejemplo, una regresión beta o un árbol) con el LTV, el segmento y la tasa como variables.
- Completar los workouts abiertos con la curva de recupero en lugar de excluirlos y comparar el resultado.
- Calcular la pérdida esperada de un crédito combinando esta LGD con una PD y una EAD.
- Agregar recaídas de los créditos curados y ver cuánto sube la LGD de cura.

## Licencia

MIT.
