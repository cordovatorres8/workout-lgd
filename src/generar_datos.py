"""Genera una cartera sintética de créditos en default y sus flujos de recupero.

Crea dos archivos en data/:
- creditos_default.csv: una fila por crédito en default.
- flujos_recupero.csv: una fila por cada pago recibido o gasto de cobranza.

Cada crédito sigue uno de tres caminos:
- cura: el cliente se pone al día y el saldo vuelve a estar vigente;
- venta de garantía: el banco vende el inmueble, vehículo o bien y cobra el resto;
- cobranza: créditos sin garantía que se cobran poco a poco.
Lo que pasa después de la fecha de corte no se conoce y no se guarda.
"""
import numpy as np
import pandas as pd

from config import (
    ANIO_CRISIS, CASTIGO_CRISIS_GARANTIA, DATA, FACTOR_CRISIS_COBRANZA,
    FECHA_CORTE, FIN_DEFAULTS, INICIO_DEFAULTS, N_DEFAULTS, SEGMENTOS, SEMILLA,
)


def simular_credito(rng, id_credito, segmento, params, mes_default):
    """Devuelve los datos del crédito y la lista de flujos (mes, tipo, monto)."""
    crisis = mes_default.year == ANIO_CRISIS
    ead = round(params["ead_mediana"] * rng.lognormal(0, 0.45), 2)
    tasa = round(rng.uniform(*params["tasa"]), 4)
    flujos = []

    tiene_garantia = params["ltv"] is not None
    ltv = round(rng.uniform(*params["ltv"]), 3) if tiene_garantia else np.nan
    valor_garantia = round(ead / ltv, 2) if tiene_garantia else np.nan

    if rng.random() < params["p_cura"]:
        # Cura: algunos pagos parciales y luego paga las cuotas vencidas con
        # sus intereses. El saldo que queda vuelve a estar vigente, así que
        # se trata como recupero.
        camino = "cura"
        mes_cura = int(rng.integers(3, 13))
        pagado = 0.0
        for m in range(1, mes_cura):
            pago = ead * rng.uniform(0.005, 0.02)
            flujos.append((m, "recupero", pago))
            pagado += pago
        flujos.append((mes_cura, "recupero", (ead - pagado) * (1 + tasa) ** (mes_cura / 12)))
        flujos.append((mes_cura, "costo", ead * rng.uniform(0.002, 0.01)))
    elif tiene_garantia:
        # Venta de la garantía tras un proceso legal.
        camino = "venta_garantia"
        meses_venta = int(rng.integers(params["meses_venta"][0], params["meses_venta"][1] + 1))
        media, desv = params["descuento_venta"]
        descuento = np.clip(rng.normal(media, desv), 0.05, 0.85)
        if crisis:
            descuento = min(descuento + CASTIGO_CRISIS_GARANTIA, 0.95)
        pagado = 0.0
        for m in range(1, min(6, meses_venta)):
            if rng.random() < 0.5:
                pago = ead * rng.uniform(0.002, 0.01)
                flujos.append((m, "recupero", pago))
                pagado += pago
        precio_venta = valor_garantia * (1 - descuento)
        # La deuda sigue sumando intereses hasta la venta; el banco cobra
        # como máximo la deuda con intereses.
        deuda = (ead - pagado) * (1 + tasa) ** (meses_venta / 12)
        recupero_venta = min(precio_venta, deuda)
        flujos.append((meses_venta, "recupero", recupero_venta))
        flujos.append((meses_venta, "costo", 0.05 * precio_venta))  # comisiones e impuestos
        # Gastos legales repartidos durante el proceso.
        gasto_legal = ead * rng.uniform(0.02, 0.05)
        for m in range(3, meses_venta + 1, 3):
            flujos.append((m, "costo", gasto_legal / (meses_venta // 3)))
        # Si la venta no cubre la deuda, se cobra una parte del saldo que falta.
        faltante = deuda - recupero_venta
        if faltante > 0:
            p = params["recupero_sin_garantia"] * (FACTOR_CRISIS_COBRANZA if crisis else 1)
            cobrado = faltante * rng.beta(2, 2 / p - 2)
            meses_extra = int(rng.integers(6, 19))
            for k in range(1, meses_extra + 1):
                flujos.append((meses_venta + k, "recupero", cobrado / meses_extra))
    else:
        # Cobranza de un crédito sin garantía: pagos mensuales que se apagan.
        camino = "cobranza"
        p = params["recupero_sin_garantia"] * (FACTOR_CRISIS_COBRANZA if crisis else 1)
        fraccion = rng.beta(2, 2 / p - 2)
        duracion = int(rng.integers(18, 43))
        pesos = np.exp(-np.arange(1, duracion + 1) / 10)
        pesos /= pesos.sum()
        for m, w in enumerate(pesos, start=1):
            monto = ead * fraccion * w
            flujos.append((m, "recupero", monto))
            flujos.append((m, "costo", 0.15 * monto))  # comisión de la agencia de cobranza
        flujos.append((duracion, "costo", ead * rng.uniform(0.005, 0.02)))

    credito = dict(
        id_credito=id_credito,
        segmento=segmento,
        mes_default=str(mes_default),
        ead=ead,
        tasa_efectiva_anual=tasa,
        ltv=ltv,
        valor_garantia=valor_garantia,
        camino=camino,
        mes_fin_workout=max(m for m, _, _ in flujos),
    )
    return credito, flujos


def generar(n=N_DEFAULTS, semilla=SEMILLA):
    rng = np.random.default_rng(semilla)
    segmentos = list(SEGMENTOS)
    pesos = [SEGMENTOS[s]["peso"] for s in segmentos]
    meses = pd.period_range(INICIO_DEFAULTS, FIN_DEFAULTS, freq="M")
    corte = pd.Period(FECHA_CORTE, freq="M")

    creditos, filas_flujos = [], []
    for i in range(1, n + 1):
        segmento = segmentos[rng.choice(len(segmentos), p=pesos)]
        mes_default = meses[rng.integers(len(meses))]
        id_credito = f"L{i:05d}"
        credito, flujos = simular_credito(rng, id_credito, segmento, SEGMENTOS[segmento], mes_default)

        fin = mes_default + credito.pop("mes_fin_workout")
        # El workout está cerrado solo si terminó antes del corte.
        credito["estado_workout"] = "cerrado" if fin <= corte else "abierto"
        credito["mes_cierre"] = str(fin) if fin <= corte else ""
        creditos.append(credito)

        for m, tipo, monto in flujos:
            mes = mes_default + m
            if mes <= corte:  # lo posterior al corte todavía no ocurrió
                filas_flujos.append(dict(
                    id_credito=id_credito, mes=str(mes), meses_desde_default=m,
                    tipo=tipo, monto=round(monto, 2),
                ))

    df_creditos = pd.DataFrame(creditos)
    df_flujos = (
        pd.DataFrame(filas_flujos)
        .groupby(["id_credito", "mes", "meses_desde_default", "tipo"], as_index=False)["monto"].sum()
        .sort_values(["id_credito", "meses_desde_default", "tipo"])
    )
    df_flujos["monto"] = df_flujos["monto"].round(2)
    return df_creditos, df_flujos


def main():
    DATA.mkdir(exist_ok=True)
    creditos, flujos = generar()
    creditos.to_csv(DATA / "creditos_default.csv", index=False)
    flujos.to_csv(DATA / "flujos_recupero.csv", index=False)
    abiertos = (creditos["estado_workout"] == "abierto").sum()
    print(f"Créditos en default: {len(creditos):,} ({abiertos:,} con workout abierto)")
    print(f"Flujos de recupero y costo: {len(flujos):,}")
    print("Archivos guardados en data/")


if __name__ == "__main__":
    main()
