import numpy as np
import pandas as pd
import pytest

from generar_datos import generar
from lgd_workout import factor_descuento, lgd_por_credito, madurez_por_cohorte, promedio_ponderado


def caso(flujos, ead=1000.0, tasa=0.12):
    creditos = pd.DataFrame([dict(
        id_credito="A", segmento="Consumo", mes_default="2020-01", ead=ead,
        tasa_efectiva_anual=tasa, ltv=np.nan, valor_garantia=np.nan, camino="cobranza",
        estado_workout="cerrado", mes_cierre="2021-01",
    )])
    f = pd.DataFrame([dict(id_credito="A", mes="", meses_desde_default=m, tipo=t, monto=x)
                      for m, t, x in flujos])
    return lgd_por_credito(creditos, f).iloc[0]


def test_factor_descuento_un_anio():
    assert factor_descuento(12, 0.10) == pytest.approx(1 / 1.10)
    assert factor_descuento(0, 0.10) == pytest.approx(1.0)


def test_recupero_total_en_el_momento_da_lgd_cero():
    assert caso([(0, "recupero", 1000.0)])["lgd"] == pytest.approx(0.0)


def test_descuento_y_costos_suben_la_lgd():
    r = caso([(12, "recupero", 600.0), (12, "costo", 50.0)], tasa=0.12)
    esperado = 1 - (600 - 50) / 1.12 / 1000
    assert r["lgd"] == pytest.approx(esperado)
    assert r["lgd_sin_descontar"] == pytest.approx(1 - 550 / 1000)
    assert r["lgd"] > r["lgd_sin_descontar"]


def test_lgd_se_acota_entre_cero_y_uno():
    assert caso([(1, "costo", 200.0)])["lgd"] == 1.0          # solo costos
    assert caso([(0, "recupero", 1500.0)])["lgd"] == 0.0      # recupera de más
    assert caso([(1, "costo", 200.0)])["lgd_bruta"] > 1.0


def test_promedio_ponderado():
    assert promedio_ponderado([0.1, 0.5], [3, 1]) == pytest.approx(0.2)


def test_datos_sinteticos_consistentes():
    creditos, flujos = generar(n=300, semilla=1)
    assert creditos["id_credito"].is_unique
    assert (creditos["ead"] > 0).all()
    assert (flujos["monto"] >= 0).all()
    assert set(flujos["tipo"]) <= {"recupero", "costo"}
    # No hay flujos posteriores a la fecha de corte.
    assert pd.PeriodIndex(flujos["mes"], freq="M").max() <= pd.Period("2025-12", freq="M")
    # Solo los créditos sin garantía van a cobranza.
    sin_garantia = creditos["ltv"].isna()
    assert set(creditos.loc[sin_garantia, "camino"]) <= {"cura", "cobranza"}
    assert set(creditos.loc[~sin_garantia, "camino"]) <= {"cura", "venta_garantia"}


def test_madurez_marca_cohortes_viejas():
    creditos, flujos = generar(n=800, semilla=2)
    m = madurez_por_cohorte(lgd_por_credito(creditos, flujos))
    assert m.loc[2018, "madura"]
    assert not m.loc[2024, "madura"]
    assert m.loc[2018, "pct_cerrados"] > m.loc[2024, "pct_cerrados"]
