import os
import asyncio
import pandas as pd
import polars as pl
from datetime import datetime
from contextlib import asynccontextmanager
from fastapi import FastAPI, HTTPException, status
from pydantic import BaseModel
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from fastapi.staticfiles import StaticFiles

os.makedirs("imagenes", exist_ok=True)
app.mount("/imagenes", StaticFiles(directory="imagenes"), name="imagenes")

app = FastAPI(title="API Cafetería Gourmet")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"]
)

ARCHIVO_PRODUCTOS = "productos.csv"
ARCHIVO_VENTAS_CSV = "ventas.csv"
ARCHIVO_VENTAS_PARQUET = "ventas.parquet"

COLUMNAS_VENTAS = ["id_venta", "fecha", "producto", "precio", "cantidad", "monto_total"]
ESQUEMA_VENTAS = {
    "id_venta": pl.Int64,
    "fecha": pl.Utf8,
    "producto": pl.Utf8,
    "precio": pl.Float64,
    "cantidad": pl.Int64,
    "monto_total": pl.Float64,
}

lock = asyncio.Lock()

class Producto(BaseModel):
    nombre: str
    precio: float
    cantidad: int = 10
    imagen: str = ""

def inicializar_archivos():
    if not os.path.exists(ARCHIVO_PRODUCTOS):
        df_prod = pl.DataFrame({
            "id": [1],
            "nombre": ["Espresso de Origen"],
            "precio": [45.0],
            "cantidad": [50]
        })
        df_prod.write_csv(ARCHIVO_PRODUCTOS)

    crear_csv_limpio = not os.path.exists(ARCHIVO_VENTAS_CSV)
    if not crear_csv_limpio:
        try:
            cols_actuales = pl.read_csv(ARCHIVO_VENTAS_CSV, n_rows=0).columns
            if cols_actuales != COLUMNAS_VENTAS:
                crear_csv_limpio = True
        except Exception:
            crear_csv_limpio = True

    if crear_csv_limpio:
        pl.DataFrame(schema=ESQUEMA_VENTAS).write_csv(ARCHIVO_VENTAS_CSV)

    if not os.path.exists(ARCHIVO_VENTAS_PARQUET):
        pl.DataFrame(schema=ESQUEMA_VENTAS).write_parquet(ARCHIVO_VENTAS_PARQUET)

def obtener_lazy_ventas_combinadas() -> pl.LazyFrame:
    lf_parquet = pl.scan_parquet(ARCHIVO_VENTAS_PARQUET).select(COLUMNAS_VENTAS)
    lf_csv = pl.scan_csv(ARCHIVO_VENTAS_CSV, schema_overrides=ESQUEMA_VENTAS).select(COLUMNAS_VENTAS)
    return pl.concat([lf_parquet, lf_csv])

async def ejecutar_corte_de_caja():
    async with lock:
        if not os.path.exists(ARCHIVO_VENTAS_CSV):
            return

        df_csv = pl.read_csv(ARCHIVO_VENTAS_CSV, schema_overrides=ESQUEMA_VENTAS)
        if df_csv.is_empty():
            print(f"[{datetime.now().strftime('%H:%M:%S')}] Corte de caja: Sin ventas nuevas en turno.")
            return

        print(f"[{datetime.now().strftime('%H:%M:%S')}] Ejecutando Corte de Caja ({len(df_csv)} ventas nuevas)...")
        df_parquet = pl.read_parquet(ARCHIVO_VENTAS_PARQUET)
        
        df_actualizado = pl.concat([df_parquet, df_csv])
        df_actualizado.write_parquet(ARCHIVO_VENTAS_PARQUET)

        pl.DataFrame(schema=ESQUEMA_VENTAS).write_csv(ARCHIVO_VENTAS_CSV)
        print(f"[{datetime.now().strftime('%H:%M:%S')}] Corte de Caja completado. Parquet actualizado y CSV limpio.")

@asynccontextmanager
async def lifespan(app: FastAPI):
    inicializar_archivos()
    scheduler = AsyncIOScheduler()
    scheduler.add_job(ejecutar_corte_de_caja, "interval", minutes=5)
    scheduler.start()
    print("Scheduler 24/7 iniciado (Corte de caja automático cada 5 minutos).")
    yield
    scheduler.shutdown()

app = FastAPI(title="API Cafetería Gourmet 24/7", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"]
)

###    Endpoints de la API

# Página principal de bienvenida (Portada)
@app.get("/")
def pagina_principal():
    return FileResponse("index.html")

@app.get("/app.js")
def archivo_javascript_dashboard():
    return FileResponse("app.js")

@app.get("/kiosco.js")
def archivo_javascript_cliente():
    return FileResponse("kiosco.js")

@app.get("/dashboard")
def pagina_dashboard_admin():
    return FileResponse("dashboard-cafe.html")
# Endpoints CRUD interactuando con CSV
@app.get("/productos")
def obtener_productos():
    df = pd.read_csv(ARCHIVO_PRODUCTOS)
    return df.to_dict(orient="records")

@app.post("/productos", status_code=status.HTTP_201_CREATED)
def crear_producto(producto: Producto):
    df = pd.read_csv(ARCHIVO_PRODUCTOS)
    
    nuevo_id = int(df["id"].max() + 1) if not df.empty else 1
    nuevo_registro = {
        "id": nuevo_id,
        "nombre": producto.nombre,
        "precio": producto.precio,
        "cantidad": producto.cantidad
    }
    
    # Agregamos la fila y sobreescribimos el archivo
    df.loc[len(df)] = nuevo_registro
    df.to_csv(ARCHIVO_PRODUCTOS, index=False)
    
    return nuevo_registro

@app.delete("/productos/{producto_id}")
def eliminar_producto(producto_id: int):
    df = pd.read_csv(ARCHIVO_PRODUCTOS)
    
    if producto_id not in df["id"].values:
        raise HTTPException(status_code=404, detail="Producto no encontrado")
    
    # Filtramos conservando solo los que no coinciden con el ID
    df = df[df["id"] != producto_id]
    df.to_csv(ARCHIVO_PRODUCTOS, index=False)
    
    return {"mensaje": f"Producto {producto_id} eliminado exitosamente"}

@app.get("/productos")
def obtener_productos():
    df = pl.read_csv(ARCHIVO_PRODUCTOS)
    return df.to_dicts()

@app.post("/productos", status_code=status.HTTP_201_CREATED)
async def crear_producto(producto: Producto):
    async with lock:
        df = pl.read_csv(ARCHIVO_PRODUCTOS)
        nuevo_id = int(df["id"].max() + 1) if not df.is_empty() else 1
        
        nuevo_registro = pl.DataFrame({
            "id": [nuevo_id],
            "nombre": [producto.nombre],
            "precio": [float(producto.precio)],
            "cantidad": [int(producto.cantidad)]
        })
        
        df = pl.concat([df, nuevo_registro])
        df.write_csv(ARCHIVO_PRODUCTOS)
        return nuevo_registro.to_dicts()[0]

@app.delete("/productos/{producto_id}")
async def eliminar_producto(producto_id: int):
    async with lock:
        df = pl.read_csv(ARCHIVO_PRODUCTOS)
        if producto_id not in df["id"].to_list():
            raise HTTPException(status_code=404, detail="Producto no encontrado")
        
        df = df.filter(pl.col("id") != producto_id)
        df.write_csv(ARCHIVO_PRODUCTOS)
        return {"mensaje": f"Producto {producto_id} eliminado exitosamente"}

@app.post("/productos/{producto_id}")
async def comprar_producto(producto_id: int):
    async with lock:
        df = pl.read_csv(ARCHIVO_PRODUCTOS)
        producto_df = df.filter(pl.col("id") == producto_id)
        
        if producto_df.is_empty():
            raise HTTPException(status_code=404, detail="Producto no existe")
        
        stock_actual = int(producto_df["cantidad"][0])
        if stock_actual <= 0:
            raise HTTPException(status_code=400, detail="Stock agotado")
        
        df = df.with_columns(
            pl.when(pl.col("id") == producto_id)
            .then(pl.col("cantidad") - 1)
            .otherwise(pl.col("cantidad"))
            .alias("cantidad")
        )
        df.write_csv(ARCHIVO_PRODUCTOS)
        
        lf_total = obtener_lazy_ventas_combinadas()
        max_id = lf_total.select(pl.col("id_venta").max()).collect().item()
        siguiente_id = int(max_id + 1) if max_id is not None else 1

        producto_nombre = str(producto_df["nombre"][0])
        producto_precio = float(producto_df["precio"][0])
        
        df_ventas_csv = pl.read_csv(ARCHIVO_VENTAS_CSV, schema_overrides=ESQUEMA_VENTAS)
        nueva_venta = pl.DataFrame({
            "id_venta": [siguiente_id],
            "fecha": [datetime.now().strftime("%Y-%m-%d %H:%M:%S")],
            "producto": [producto_nombre],
            "precio": [producto_precio],
            "cantidad": [1],
            "monto_total": [producto_precio]
        }, schema=ESQUEMA_VENTAS)
        
        df_ventas_csv = pl.concat([df_ventas_csv, nueva_venta])
        df_ventas_csv.write_csv(ARCHIVO_VENTAS_CSV)
        
        return {"mensaje": "Compra registrada con éxito", "id_venta": siguiente_id}
    
    
# Analitica de ventas 
@app.get("/analiticas/kpis")
@app.get("/api/analisis/kpis")
def obtener_kpis():
    lf = obtener_lazy_ventas_combinadas()
    
    resumen = lf.select([
        pl.col("monto_total").sum().alias("ingresos"),
        pl.len().alias("ordenes")
    ]).collect()
    
    ordenes_totales = int(resumen["ordenes"][0])
    if ordenes_totales == 0:
        return {"favorito": "Sin ventas", "ingresos": 0.0, "ordenes": 0}
    
    ingresos_totales = float(resumen["ingresos"][0])
    
    top_prod = (
        lf.group_by("producto")
        .agg(pl.col("cantidad").sum().alias("total_vendido"))
        .sort("total_vendido", descending=True)
        .limit(1)
        .collect()
    )
    favorito = str(top_prod["producto"][0]) if not top_prod.is_empty() else "Sin ventas"

    return {
        "favorito": favorito,
        "ingresos": round(ingresos_totales, 2),
        "ordenes": ordenes_totales
    }

@app.get("/analiticas/graficas")
@app.get("/api/analisis/mas-vendidos")
def obtener_datos_graficas():
    lf = obtener_lazy_ventas_combinadas()
    
    agrupado = (
        lf.group_by("producto")
        .agg([
            pl.col("monto_total").sum().alias("ingresos"),
            pl.col("cantidad").sum().alias("unidades")
        ])
        .sort("ingresos", descending=True)
        .limit(10)
        .collect()
    )
    
    if agrupado.is_empty():
        return {"barras": {"labels": [], "data": []}, "pastel": {"labels": [], "data": []}}

    return {
        "barras": {
            "labels": agrupado["producto"].to_list(),
            "data": [round(x, 2) for x in agrupado["ingresos"].to_list()]
        },
        "pastel": {
            "labels": agrupado["producto"].to_list(),
            "data": agrupado["unidades"].to_list()
        }
    }