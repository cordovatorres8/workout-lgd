"""Parámetros compartidos del proyecto."""
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
DATA = RAIZ / "data"
REPORTS = RAIZ / "reports"
IMG = REPORTS / "img"

SEMILLA = 7
N_DEFAULTS = 4000

# Los defaults ocurren entre enero de 2018 y diciembre de 2024.
# La fecha de corte es el último día con información de recuperos:
# lo que pase después todavía no se conoce.
INICIO_DEFAULTS = "2018-01"
FIN_DEFAULTS = "2024-12"
FECHA_CORTE = "2025-12"

# Año de crisis simulado: las garantías se venden más baratas y se cobra menos.
ANIO_CRISIS = 2020

# Parámetros de cada segmento con los que se simulan los recuperos.
# - peso: participación en el número de defaults
# - ead_mediana: saldo típico en soles al momento del default
# - tasa: rango de la tasa de interés efectiva anual del crédito
# - ltv: rango del ratio préstamo / valor de la garantía (None si no tiene)
# - p_cura: probabilidad de que el cliente se ponga al día
# - meses_venta: rango de meses hasta vender la garantía
# - descuento_venta: media y desviación del castigo al vender la garantía
# - recupero_sin_garantia: media de lo que se cobra sin garantía
SEGMENTOS = {
    "Hipotecario": dict(
        peso=0.25, ead_mediana=220_000, tasa=(0.08, 0.11), ltv=(0.50, 1.10),
        p_cura=0.40, meses_venta=(18, 48), descuento_venta=(0.22, 0.07),
        recupero_sin_garantia=0.10,
    ),
    "Vehicular": dict(
        peso=0.20, ead_mediana=45_000, tasa=(0.12, 0.17), ltv=(0.60, 1.20),
        p_cura=0.25, meses_venta=(6, 18), descuento_venta=(0.38, 0.10),
        recupero_sin_garantia=0.08,
    ),
    "Pyme": dict(
        peso=0.15, ead_mediana=120_000, tasa=(0.15, 0.21), ltv=(0.40, 1.30),
        p_cura=0.20, meses_venta=(12, 36), descuento_venta=(0.35, 0.10),
        recupero_sin_garantia=0.12,
    ),
    "Consumo": dict(
        peso=0.40, ead_mediana=12_000, tasa=(0.30, 0.50), ltv=None,
        p_cura=0.15, meses_venta=None, descuento_venta=None,
        recupero_sin_garantia=0.30,
    ),
}

# Castigo extra en el año de crisis.
CASTIGO_CRISIS_GARANTIA = 0.15   # se suma al descuento de venta
FACTOR_CRISIS_COBRANZA = 0.65    # multiplica lo que se cobra sin garantía

# Tramos de LTV para el análisis de los créditos con garantía.
TRAMOS_LTV = [0, 0.6, 0.8, 1.0, 1.2, 10]
ETIQUETAS_LTV = ["< 60%", "60-80%", "80-100%", "100-120%", ">= 120%"]
