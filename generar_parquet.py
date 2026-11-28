import os
import numpy as np
import polars as pl
from datetime import datetime, timedelta

ARCHIVO_PRODUCTOS = "productos.csv"
ARCHIVO_PARQUET = "ventas.parquet"
NUM_REGISTROS = 5_500_000  # Entre 1,000,000 y 2,000,000 según rúbrica

def generar_datos_masivos():
    if not os.path.exists(ARCHIVO_PRODUCTOS):
        print(f"Error: No se encontró '{ARCHIVO_PRODUCTOS}'. Ejecuta primero main.py o asegúrate de tener tu catálogo.")
        return

    print(f"Leyendo catálogo real desde {ARCHIVO_PRODUCTOS}...")
    df_prod = pl.read_csv(ARCHIVO_PRODUCTOS)
    
    nombres = df_prod["nombre"].to_numpy()
    precios = df_prod["precio"].to_numpy()
    num_productos = len(nombres)

    print(f"Generando {NUM_REGISTROS:,} registros simulados con NumPy...")
    rng = np.random.default_rng(seed=42)

    # 1. IDs secuenciales
    ids_venta = np.arange(1, NUM_REGISTROS + 1, dtype=np.int64)

    # 2. Fechas aleatorias en los últimos 365 días
    segundos_anio = 365 * 24 * 3600
    offsets = rng.integers(0, segundos_anio, size=NUM_REGISTROS)
    fecha_base = np.datetime64(datetime.now() - timedelta(days=365), 's')
    fechas_dt = fecha_base + offsets.astype('timedelta64[s]')
    fechas_str = np.datetime_as_string(fechas_dt, unit='s')
    fechas_str = np.char.replace(fechas_str, 'T', ' ')

    # 3. Selección aleatoria de productos, precios y cantidades
    indices_prod = rng.integers(0, num_productos, size=NUM_REGISTROS)
    productos_sim = nombres[indices_prod]
    precios_sim = precios[indices_prod].astype(np.float64)
    cantidades_sim = rng.integers(1, 5, size=NUM_REGISTROS, dtype=np.int64)
    montos_totales = np.round(precios_sim * cantidades_sim, 2)

    # 4. Construcción del DataFrame en Polars con el esquema exacto
    df_ventas = pl.DataFrame({
        "id_venta": ids_venta,
        "fecha": fechas_str,
        "producto": productos_sim,
        "precio": precios_sim,
        "cantidad": cantidades_sim,
        "monto_total": montos_totales
    })

    print(f"Exportando a {ARCHIVO_PARQUET}...")
    df_ventas.write_parquet(ARCHIVO_PARQUET)
    print(f"¡Listo! Archivo '{ARCHIVO_PARQUET}' generado con {NUM_REGISTROS:,} filas.")

if __name__ == "__main__":
    generar_datos_masivos()