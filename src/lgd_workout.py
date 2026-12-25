"""Calcula la LGD realizada por el método de recuperos (workout LGD).

Pasos:
1. Trae a valor presente, a la fecha del default, cada recupero y cada costo
   con la tasa de interés efectiva del crédito.
2. LGD de cada crédito = 1 - (recuperos - costos) / EAD, acotada entre 0 y 1.
3. Usa solo los workouts cerrados de cohortes maduras para promediar.
4. Resume por segmento, por camino (cura o no), por tramo de LTV y por año
   de default, y calcula una LGD de crisis (downturn).
"""
import numpy as np
import pandas as pd
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

from config import (  # noqa: E402
    ANIO_CRISIS, DATA, ETIQUETAS_LTV, IMG, REPORTS, SEGMENTOS, TRAMOS_LTV,
)

UMBRAL_MADUREZ = 0.90  # una cohorte es madura si cerró al menos el 90% de sus casos
ORDEN = list(SEGMENTOS)
COLORES = {"Hipotecario": "#1f77b4", "Vehicular": "#ff7f0e", "Pyme": "#2ca02c", "Consumo": "#d62728"}


def factor_descuento(meses, tasa_anual):
    """Factor para traer un flujo de dentro de `meses` meses a la fecha del default."""
    return 1 / (1 + np.asarray(tasa_anual)) ** (np.asarray(meses) / 12)


def lgd_por_credito(creditos, flujos):
    """Agrega los flujos de cada crédito y calcula su LGD descontada y sin descontar."""
    f = flujos.merge(creditos[["id_credito", "tasa_efectiva_anual"]], on="id_credito")
    f["vp"] = f["monto"] * factor_descuento(f["meses_desde_default"], f["tasa_efectiva_anual"])
    signo = np.where(f["tipo"] == "recupero", 1, -1)
    f["neto_nominal"] = signo * f["monto"]
    f["neto_vp"] = signo * f["vp"]
    agg = f.groupby("id_credito").agg(
        recupero_neto_nominal=("neto_nominal", "sum"),
        recupero_neto_vp=("neto_vp", "sum"),
    )
    df = creditos.merge(agg, left_on="id_credito", right_index=True, how="left").fillna(
        {"recupero_neto_nominal": 0.0, "recupero_neto_vp": 0.0}
    )
    df["lgd_sin_descontar_bruta"] = 1 - df["recupero_neto_nominal"] / df["ead"]
    df["lgd_bruta"] = 1 - df["recupero_neto_vp"] / df["ead"]
    df["lgd_sin_descontar"] = df["lgd_sin_descontar_bruta"].clip(0, 1)
    df["lgd"] = df["lgd_bruta"].clip(0, 1)
    df["anio_default"] = df["mes_default"].str[:4].astype(int)
    df["cura"] = df["camino"] == "cura"
    df["tramo_ltv"] = pd.cut(df["ltv"], TRAMOS_LTV, labels=ETIQUETAS_LTV, right=False)
    return df


def promedio_ponderado(valores, pesos):
    return float(np.average(valores, weights=pesos)) if len(valores) else np.nan


def madurez_por_cohorte(df):
    """Proporción de casos con workout cerrado por año de default."""
    t = df.groupby("anio_default").agg(
        defaults=("id_credito", "size"),
        cerrados=("estado_workout", lambda s: (s == "cerrado").sum()),
    )
    t["pct_cerrados"] = t["cerrados"] / t["defaults"]
    t["madura"] = t["pct_cerrados"] >= UMBRAL_MADUREZ
    return t


def resumen_por_segmento(base):
    filas = []
    for seg in ORDEN:
        d = base[base["segmento"] == seg]
        cura, no_cura = d[d["cura"]], d[~d["cura"]]
        filas.append(dict(
            segmento=seg,
            casos=len(d),
            tasa_cura=d["cura"].mean(),
            lgd_cura=promedio_ponderado(cura["lgd"], cura["ead"]),
            lgd_no_cura=promedio_ponderado(no_cura["lgd"], no_cura["ead"]),
            lgd_promedio_simple=d["lgd"].mean(),
            lgd_ponderada_ead=promedio_ponderado(d["lgd"], d["ead"]),
            lgd_sin_descontar=promedio_ponderado(d["lgd_sin_descontar"], d["ead"]),
        ))
    return pd.DataFrame(filas)


def lgd_por_anio(base):
    t = (
        base.groupby(["segmento", "anio_default"])
        .apply(lambda d: pd.Series({"casos": len(d), "lgd": promedio_ponderado(d["lgd"], d["ead"])}),
               include_groups=False)
        .reset_index()
    )
    t["casos"] = t["casos"].astype(int)
    return t


def lgd_crisis(base, por_anio):
    """LGD de largo plazo vs. LGD del año de crisis, por segmento."""
    filas = []
    for seg in ORDEN:
        largo = promedio_ponderado(base.loc[base["segmento"] == seg, "lgd"], base.loc[base["segmento"] == seg, "ead"])
        anios = por_anio[por_anio["segmento"] == seg]
        crisis = anios.loc[anios["anio_default"] == ANIO_CRISIS, "lgd"].iloc[0]
        peor = anios.loc[anios["lgd"].idxmax()]
        filas.append(dict(
            segmento=seg, lgd_largo_plazo=largo, lgd_crisis=crisis,
            ajuste_crisis=crisis - largo, peor_anio=int(peor["anio_default"]),
        ))
    return pd.DataFrame(filas)


def curva_recupero(base, flujos, meses_max=72):
    """Recupero neto acumulado (en valor presente) como % del EAD, por segmento."""
    f = flujos[flujos["id_credito"].isin(base["id_credito"])].merge(
        base[["id_credito", "segmento", "tasa_efectiva_anual"]], on="id_credito"
    )
    signo = np.where(f["tipo"] == "recupero", 1, -1)
    f["neto_vp"] = signo * f["monto"] * factor_descuento(f["meses_desde_default"], f["tasa_efectiva_anual"])
    curvas = {}
    for seg in ORDEN:
        ead_total = base.loc[base["segmento"] == seg, "ead"].sum()
        por_mes = f[f["segmento"] == seg].groupby("meses_desde_default")["neto_vp"].sum()
        por_mes = por_mes.reindex(range(0, meses_max + 1), fill_value=0.0)
        curvas[seg] = por_mes.cumsum() / ead_total
    return pd.DataFrame(curvas)


def graficos(base, por_anio, curvas, madurez):
    IMG.mkdir(parents=True, exist_ok=True)
    plt.rcParams.update({"figure.dpi": 110, "axes.spines.top": False, "axes.spines.right": False})

    # 1. Distribución de la LGD: suele tener dos jorobas (curas cerca de 0 y pérdidas altas).
    fig, axes = plt.subplots(2, 2, figsize=(10, 6.5), sharex=True)
    for ax, seg in zip(axes.flat, ORDEN):
        d = base[base["segmento"] == seg]
        ax.hist([d.loc[d["cura"], "lgd"], d.loc[~d["cura"], "lgd"]], bins=np.linspace(0, 1, 26),
                stacked=True, color=["#9ecae1", COLORES[seg]], label=["Cura", "No cura"])
        ax.set_title(f"{seg} (n = {len(d):,})")
        ax.set_ylabel("Créditos")
        ax.legend(frameon=False)
    for ax in axes[1]:
        ax.set_xlabel("LGD realizada")
    fig.suptitle("Distribución de la LGD realizada por segmento")
    fig.tight_layout()
    fig.savefig(IMG / "distribucion_lgd.png")
    plt.close(fig)

    # 2. Curva de recupero acumulado.
    fig, ax = plt.subplots(figsize=(9, 5))
    for seg in ORDEN:
        ax.plot(curvas.index, curvas[seg] * 100, label=seg, color=COLORES[seg], lw=2)
    ax.set_xlabel("Meses desde el default")
    ax.set_ylabel("Recupero neto acumulado (% del EAD, valor presente)")
    ax.set_title("Curva de recupero por segmento")
    ax.set_ylim(0, 100)
    ax.grid(alpha=0.3)
    ax.legend(frameon=False)
    fig.tight_layout()
    fig.savefig(IMG / "curva_recupero.png")
    plt.close(fig)

    # 3. LGD por tramo de LTV (solo créditos con garantía).
    con_garantia = base[base["ltv"].notna()]
    fig, ax = plt.subplots(figsize=(9, 5))
    ancho = 0.27
    x = np.arange(len(ETIQUETAS_LTV))
    for k, seg in enumerate([s for s in ORDEN if SEGMENTOS[s]["ltv"] is not None]):
        d = con_garantia[con_garantia["segmento"] == seg]
        valores = [promedio_ponderado(g["lgd"], g["ead"]) if len(g) >= 20 else np.nan
                   for _, g in d.groupby("tramo_ltv", observed=False)]
        ax.bar(x + (k - 1) * ancho, np.array(valores) * 100, ancho, label=seg, color=COLORES[seg])
    ax.set_xticks(x, ETIQUETAS_LTV)
    ax.set_xlabel("LTV al momento del default (préstamo / valor de la garantía)")
    ax.set_ylabel("LGD ponderada por EAD (%)")
    ax.set_title("A mayor LTV, mayor LGD")
    ax.legend(frameon=False)
    ax.grid(axis="y", alpha=0.3)
    fig.tight_layout()
    fig.savefig(IMG / "lgd_por_ltv.png")
    plt.close(fig)

    # 4. LGD por año de default y madurez de las cohortes.
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(12, 4.8))
    for seg in ORDEN:
        d = por_anio[por_anio["segmento"] == seg]
        ax1.plot(d["anio_default"], d["lgd"] * 100, marker="o", label=seg, color=COLORES[seg])
    ax1.axvspan(ANIO_CRISIS - 0.4, ANIO_CRISIS + 0.4, color="grey", alpha=0.15)
    ax1.text(ANIO_CRISIS, 2, "crisis", ha="center", color="grey")
    ax1.set_ylim(0, 100)
    ax1.set_xticks(sorted(por_anio["anio_default"].unique()))
    ax1.set_title("LGD por año de default (cohortes maduras)")
    ax1.set_xlabel("Año de default")
    ax1.set_ylabel("LGD ponderada por EAD (%)")
    ax1.legend(frameon=False, fontsize=9)
    ax1.grid(alpha=0.3)

    colores = ["#2ca02c" if m else "#bbbbbb" for m in madurez["madura"]]
    ax2.bar(madurez.index, madurez["pct_cerrados"] * 100, color=colores)
    ax2.axhline(UMBRAL_MADUREZ * 100, ls="--", color="black", lw=1)
    ax2.text(madurez.index.max() + 0.4, UMBRAL_MADUREZ * 100 + 2, f"umbral {UMBRAL_MADUREZ:.0%}",
             fontsize=9, ha="right")
    ax2.set_xticks(madurez.index)
    ax2.set_ylim(0, 110)
    ax2.set_title("Casos con workout cerrado por año de default")
    ax2.set_xlabel("Año de default")
    ax2.set_ylabel("Cerrados (%)")
    ax2.grid(axis="y", alpha=0.3)
    fig.tight_layout()
    fig.savefig(IMG / "lgd_por_anio.png")
    plt.close(fig)


def pct(x):
    return f"{x * 100:.1f}"


def tabla_md(df, columnas, formatos):
    encabezado = "| " + " | ".join(columnas.values()) + " |"
    separador = "|" + "|".join("---" if i == 0 else "---:" for i in range(len(columnas))) + "|"
    filas = []
    for _, r in df.iterrows():
        filas.append("| " + " | ".join(formatos.get(c, str)(r[c]) for c in columnas) + " |")
    return "\n".join([encabezado, separador] + filas)


def main():
    creditos = pd.read_csv(DATA / "creditos_default.csv")
    flujos = pd.read_csv(DATA / "flujos_recupero.csv")
    REPORTS.mkdir(exist_ok=True)

    df = lgd_por_credito(creditos, flujos)
    madurez = madurez_por_cohorte(df)
    anios_maduros = madurez.index[madurez["madura"]].tolist()
    cerrados = df[df["estado_workout"] == "cerrado"]
    base = cerrados[cerrados["anio_default"].isin(anios_maduros)]

    por_segmento = resumen_por_segmento(base)
    por_segmento_todos_cerrados = resumen_por_segmento(cerrados)
    por_anio = lgd_por_anio(base)
    crisis = lgd_crisis(base, por_anio)
    curvas = curva_recupero(base, flujos)
    acotados = int((base["lgd_bruta"] != base["lgd"]).sum())

    df.drop(columns=["tramo_ltv"]).to_csv(REPORTS / "lgd_por_credito.csv", index=False, float_format="%.6f")
    por_segmento.to_csv(REPORTS / "lgd_por_segmento.csv", index=False, float_format="%.6f")
    por_anio.to_csv(REPORTS / "lgd_por_anio.csv", index=False, float_format="%.6f")
    crisis.to_csv(REPORTS / "lgd_crisis.csv", index=False, float_format="%.6f")
    curvas.to_csv(REPORTS / "curva_recupero.csv", index_label="meses_desde_default", float_format="%.6f")
    graficos(base, por_anio, curvas, madurez)

    f_pct = {c: pct for c in ["tasa_cura", "lgd_cura", "lgd_no_cura", "lgd_promedio_simple",
                              "lgd_ponderada_ead", "lgd_sin_descontar", "lgd_largo_plazo",
                              "lgd_crisis", "ajuste_crisis", "pct_cerrados"]}
    f_pct["casos"] = lambda v: f"{int(v):,}"
    sesgo = por_segmento[["segmento", "lgd_ponderada_ead"]].merge(
        por_segmento_todos_cerrados[["segmento", "lgd_ponderada_ead"]], on="segmento",
        suffixes=("_maduras", "_todos_cerrados"))
    m = madurez.reset_index()

    lineas = [
        "# Resumen de la LGD por recuperos",
        "",
        f"- Créditos en default: {len(df):,}",
        f"- Workouts cerrados: {len(cerrados):,}; abiertos al corte: {len(df) - len(cerrados):,}",
        f"- Cohortes maduras (al menos {UMBRAL_MADUREZ:.0%} cerrado): {anios_maduros[0]} a {anios_maduros[-1]}",
        f"- Créditos usados para promediar: {len(base):,}",
        f"- Créditos con LGD acotada a [0, 1]: {acotados:,}",
        "",
        "## Madurez de las cohortes",
        "",
        tabla_md(m, {"anio_default": "Año de default", "defaults": "Defaults", "cerrados": "Cerrados",
                     "pct_cerrados": "Cerrados (%)", "madura": "Madura"},
                 {**f_pct, "anio_default": str, "defaults": lambda v: f"{v:,}", "cerrados": lambda v: f"{v:,}",
                  "madura": lambda v: "sí" if v else "no"}),
        "",
        "## LGD por segmento (cohortes maduras)",
        "",
        tabla_md(por_segmento, {"segmento": "Segmento", "casos": "Casos", "tasa_cura": "Tasa de cura (%)",
                                "lgd_cura": "LGD cura (%)", "lgd_no_cura": "LGD no cura (%)",
                                "lgd_promedio_simple": "LGD simple (%)", "lgd_ponderada_ead": "LGD ponderada EAD (%)",
                                "lgd_sin_descontar": "LGD sin descontar (%)"}, f_pct),
        "",
        "## Sesgo de usar todos los cerrados (incluye cohortes inmaduras)",
        "",
        tabla_md(sesgo, {"segmento": "Segmento", "lgd_ponderada_ead_maduras": "Cohortes maduras (%)",
                         "lgd_ponderada_ead_todos_cerrados": "Todos los cerrados (%)"},
                 {"lgd_ponderada_ead_maduras": pct, "lgd_ponderada_ead_todos_cerrados": pct}),
        "",
        "## LGD de crisis",
        "",
        tabla_md(crisis, {"segmento": "Segmento", "lgd_largo_plazo": "LGD largo plazo (%)",
                          "lgd_crisis": f"LGD {ANIO_CRISIS} (%)", "ajuste_crisis": "Ajuste (p.p.)",
                          "peor_anio": "Peor año"}, {**f_pct, "peor_anio": str}),
        "",
        "## LGD por tramo de LTV (créditos con garantía)",
        "",
    ]
    con_garantia = base[base["ltv"].notna()]
    ltv = (
        con_garantia.groupby(["segmento", "tramo_ltv"], observed=False)
        .apply(lambda d: pd.Series({"casos": len(d), "lgd": promedio_ponderado(d["lgd"], d["ead"])}),
               include_groups=False)
        .reset_index()
    )
    ltv["casos"] = ltv["casos"].astype(int)
    ltv.to_csv(REPORTS / "lgd_por_ltv.csv", index=False, float_format="%.6f")
    # Con menos de 20 casos el promedio no es confiable y no se muestra.
    ltv.loc[ltv["casos"] < 20, "lgd"] = np.nan
    pivote = ltv.pivot(index="tramo_ltv", columns="segmento", values="lgd").reindex(ETIQUETAS_LTV)
    segs_g = [s for s in ORDEN if s in pivote.columns]
    lineas.append("| Tramo LTV | " + " | ".join(f"{s} (%)" for s in segs_g) + " |")
    lineas.append("|---|" + "|".join("---:" for _ in segs_g) + "|")
    for tramo, r in pivote.iterrows():
        lineas.append(f"| {tramo} | " + " | ".join("-" if pd.isna(r[s]) else pct(r[s]) for s in segs_g) + " |")
    lineas.append("")
    (REPORTS / "resumen.md").write_text("\n".join(lineas), encoding="utf-8")

    print("\n".join(lineas))
    print("\nSalidas guardadas en reports/")


if __name__ == "__main__":
    main()
