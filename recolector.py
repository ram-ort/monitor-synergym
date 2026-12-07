import os
import csv
import time
import re
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
from playwright.sync_api import sync_playwright
import pandas as pd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.dates as mdates

# --- CONFIGURACIÓN ---
URL_AFORO = "https://synergym.provis.es/Ocupacion/Prevision"
USUARIO = os.environ.get("SYNERGYM_USER", "")
PASSWORD = os.environ.get("SYNERGYM_PASS", "")
NOMBRE_GIMNASIO = os.environ.get("SYNERGYM_GYM", "").strip()

if NOMBRE_GIMNASIO == "-":
    NOMBRE_GIMNASIO = ""

ARCHIVO_CSV = "historial_aforo.csv"
ARCHIVO_GRAFICO_7D_LV = "grafico_7d_lv.png"
ARCHIVO_GRAFICO_7D_FS = "grafico_7d_fs.png"
ARCHIVO_GRAFICO_MEDIAS_LV = "grafico_medias_lv.png"
ARCHIVO_GRAFICO_MEDIAS_FS = "grafico_medias_fs.png"

SELECTOR_AFORO = "h2.ocupacionActual"
ZONA_HORARIA = ZoneInfo("Europe/Madrid")
DIAS_SEMANA = ["Lunes", "Martes", "Miércoles", "Jueves", "Viernes", "Sábado", "Domingo"]
DIAS_LABORABLES = ["Lunes", "Martes", "Miércoles", "Jueves", "Viernes"]
DIAS_FINDE = ["Sábado", "Domingo"]

# Mapa fijo de colores por día de la semana (idéntico en todos los gráficos)
COLORES_DIAS = {
    "Lunes": "#1f77b4",      # Azul
    "Martes": "#ff7f0e",     # Naranja
    "Miércoles": "#2ca02c",  # Verde
    "Jueves": "#d62728",     # Rojo
    "Viernes": "#9467bd",    # Morado
    "Sábado": "#8c564b",     # Marrón
    "Domingo": "#e377c2"     # Rosa
}

def gimnasio_abierto():
    ahora = datetime.now(ZONA_HORARIA)
    dia = ahora.weekday()
    hora = ahora.hour

    if 0 <= dia <= 4:
        return 6 <= hora < 23
    elif dia == 5:
        return 9 <= hora < 18
    elif dia == 6:
        return 9 <= hora < 14
    return False

def guardar_en_csv(aforo_actual, aforo_maximo):
    ahora = datetime.now(ZONA_HORARIA)
    fecha = ahora.strftime("%Y-%m-%d")
    dia_semana = DIAS_SEMANA[ahora.weekday()]
    hora = ahora.strftime("%H:%M:%S")
    porcentaje = round((aforo_actual / aforo_maximo) * 100, 1) if aforo_maximo > 0 else 0

    archivo_existe = os.path.exists(ARCHIVO_CSV)
    
    with open(ARCHIVO_CSV, mode="a", newline="", encoding="utf-8-sig") as f:
        writer = csv.writer(f, delimiter=";")
        if not archivo_existe:
            writer.writerow(["Fecha", "Día", "Hora", "Aforo Actual", "Aforo Máximo", "Ocupación (%)"])
        writer.writerow([fecha, dia_semana, hora, aforo_actual, aforo_maximo, porcentaje])

def generar_graficos():
    if not os.path.exists(ARCHIVO_CSV):
        return

    df_completo = pd.read_csv(ARCHIVO_CSV, sep=";")
    if df_completo.empty:
        return

    # Filtrar ventana de los últimos 7 días
    hace_7_dias = (datetime.now(ZONA_HORARIA) - timedelta(days=6)).strftime("%Y-%m-%d")
    df_7d = df_completo[df_completo["Fecha"] >= hace_7_dias].copy()

    if not df_7d.empty:
        df_7d["Hora_dt"] = pd.to_datetime("2000-01-01 " + df_7d["Hora"])

        # --- GRÁFICO 1: ÚLTIMOS 7 DÍAS (LUNES A VIERNES, LEYENDA ORDENADA L-V) ---
        plt.figure(figsize=(12, 6))
        for dia_nombre in DIAS_LABORABLES:
            sub_df = df_7d[df_7d["Día"] == dia_nombre]
            for fecha, datos_dia in sub_df.groupby("Fecha"):
                datos_dia = datos_dia.sort_values("Hora_dt")
                etiqueta = f"{dia_nombre} ({fecha})"
                color_linea = COLORES_DIAS.get(dia_nombre, "#333333")
                plt.plot(datos_dia["Hora_dt"], datos_dia["Aforo Actual"], marker="o", markersize=4, linewidth=2, color=color_linea, label=etiqueta)

        ax = plt.gca()
        ax.xaxis.set_major_formatter(mdates.DateFormatter("%H:%M"))
        ax.xaxis.set_major_locator(mdates.HourLocator(interval=1))

        plt.title("Evolución del Aforo - Últimos 7 días (Lunes a Viernes)", fontsize=14, fontweight="bold")
        plt.xlabel("Hora del día", fontsize=11)
        plt.ylabel("Personas en el gimnasio", fontsize=11)
        plt.grid(True, linestyle="--", alpha=0.4)
        plt.legend(title="Días laborables", bbox_to_anchor=(1.02, 1), loc="upper left")
        plt.tight_layout()

        plt.savefig(ARCHIVO_GRAFICO_7D_LV, dpi=150)
        plt.close()

        # --- GRÁFICO 2: ÚLTIMOS 7 DÍAS (SÁBADO Y DOMINGO, LEYENDA ORDENADA S-D) ---
        plt.figure(figsize=(12, 6))
        for dia_nombre in DIAS_FINDE:
            sub_df = df_7d[df_7d["Día"] == dia_nombre]
            for fecha, datos_dia in sub_df.groupby("Fecha"):
                datos_dia = datos_dia.sort_values("Hora_dt")
                etiqueta = f"{dia_nombre} ({fecha})"
                color_linea = COLORES_DIAS.get(dia_nombre, "#333333")
                plt.plot(datos_dia["Hora_dt"], datos_dia["Aforo Actual"], marker="o", markersize=4, linewidth=2, color=color_linea, label=etiqueta)

        ax = plt.gca()
        ax.xaxis.set_major_formatter(mdates.DateFormatter("%H:%M"))
        ax.xaxis.set_major_locator(mdates.HourLocator(interval=1))

        plt.title("Evolución del Aforo - Últimos 7 días (Sábado y Domingo)", fontsize=14, fontweight="bold")
        plt.xlabel("Hora del día", fontsize=11)
        plt.ylabel("Personas en el gimnasio", fontsize=11)
        plt.grid(True, linestyle="--", alpha=0.4)
        plt.legend(title="Fin de semana", bbox_to_anchor=(1.02, 1), loc="upper left")
        plt.tight_layout()

        plt.savefig(ARCHIVO_GRAFICO_7D_FS, dpi=150)
        plt.close()

    # Preparar datos de medias redondeadas a :05, :20, :35 y :50
    df_medias = df_completo.copy()
    hora_base = pd.to_datetime("2000-01-01 " + df_medias["Hora"])
    df_medias["Hora_dt"] = (hora_base - pd.Timedelta(minutes=5)).dt.round("15min") + pd.Timedelta(minutes=5)
    medias = df_medias.groupby(["Día", "Hora_dt"])["Aforo Actual"].mean().reset_index()

    # --- GRÁFICO 3: MEDIAS HISTÓRICAS (LUNES A VIERNES) ---
    plt.figure(figsize=(12, 6))
    for dia_semana in DIAS_LABORABLES:
        datos_dia = medias[medias["Día"] == dia_semana].sort_values("Hora_dt")
        if not datos_dia.empty:
            color_linea = COLORES_DIAS.get(dia_semana, "#333333")
            plt.plot(datos_dia["Hora_dt"], datos_dia["Aforo Actual"], marker="o", markersize=4, linewidth=2, color=color_linea, label=dia_semana)

    ax = plt.gca()
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%H:%M"))
    ax.xaxis.set_major_locator(mdates.HourLocator(interval=1))

    plt.title("Aforo Medio Histórico (Lunes a Viernes)", fontsize=14, fontweight="bold")
    plt.xlabel("Hora del día", fontsize=11)
    plt.ylabel("Media de personas", fontsize=11)
    plt.grid(True, linestyle="--", alpha=0.4)
    plt.legend(title="Días laborables", bbox_to_anchor=(1.02, 1), loc="upper left")
    plt.tight_layout()

    plt.savefig(ARCHIVO_GRAFICO_MEDIAS_LV, dpi=150)
    plt.close()

    # --- GRÁFICO 4: MEDIAS HISTÓRICAS (SÁBADO Y DOMINGO) ---
    plt.figure(figsize=(12, 6))
    for dia_semana in DIAS_FINDE:
        datos_dia = medias[medias["Día"] == dia_semana].sort_values("Hora_dt")
        if not datos_dia.empty:
            color_linea = COLORES_DIAS.get(dia_semana, "#333333")
            plt.plot(datos_dia["Hora_dt"], datos_dia["Aforo Actual"], marker="o", markersize=4, linewidth=2, color=color_linea, label=dia_semana)

    ax = plt.gca()
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%H:%M"))
    ax.xaxis.set_major_locator(mdates.HourLocator(interval=1))

    plt.title("Aforo Medio Histórico (Sábado y Domingo)", fontsize=14, fontweight="bold")
    plt.xlabel("Hora del día", fontsize=11)
    plt.ylabel("Media de personas", fontsize=11)
    plt.grid(True, linestyle="--", alpha=0.4)
    plt.legend(title="Fin de semana", bbox_to_anchor=(1.02, 1), loc="upper left")
    plt.tight_layout()

    plt.savefig(ARCHIVO_GRAFICO_MEDIAS_FS, dpi=150)
    plt.close()

    print("Los 4 gráficos (L-V y S-D) se han actualizado correctamente.")

def ejecutar():
    if not gimnasio_abierto():
        print("Gimnasio cerrado según horario de España. No se recaban datos.")
        return

    max_intentos = 2

    for intento in range(1, max_intentos + 1):
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            page = browser.new_page()
            
            try:
                page.goto(URL_AFORO, wait_until="domcontentloaded")
                time.sleep(2)

                boton_cookies = page.locator("button:has-text('Permitir todas'), a:has-text('Permitir todas'), button:has-text('Utilizar sólo cookies necesarias')").first
                if boton_cookies.is_visible():
                    boton_cookies.click()
                    time.sleep(1)

                if NOMBRE_GIMNASIO:
                    page.locator("text=Synergym Guindos").first.click()
                    page.locator(f"text={NOMBRE_GIMNASIO}").first.click()
                    time.sleep(1)

                if page.locator("input[type='password']").is_visible():
                    page.locator("input[type='text'], input[type='email']").first.fill(USUARIO)
                    page.locator("input[type='password']").fill(PASSWORD)
                    page.locator("button:has-text('Iniciar sesión'), input[type='submit'], a:has-text('Iniciar sesión')").first.click()
                    time.sleep(4)

                if "Prevision" not in page.url:
                    page.goto(URL_AFORO, wait_until="domcontentloaded")
                    time.sleep(3)

                elemento = page.locator(SELECTOR_AFORO)
                elemento.wait_for(timeout=25000)
                texto = elemento.inner_text()
                
                coincidencia = re.search(r'(\d+)\s*/\s*(\d+)', texto)
                if coincidencia:
                    aforo_actual = int(coincidencia.group(1))
                    aforo_maximo = int(coincidencia.group(2))
                    guardar_en_csv(aforo_actual, aforo_maximo)
                    print(f"Guardado (intento {intento}): {aforo_actual} / {aforo_maximo}")
                    generar_graficos()
                    return  # Éxito: salimos de la función sin hacer más intentos
                else:
                    print(f"Texto inesperado: {texto}")

            except Exception as e:
                print(f"Fallo en el intento {intento} de {max_intentos}: {e}")
                if intento < max_intentos:
                    print("Esperando 10 segundos para reintentar...")
                    time.sleep(10)
            finally:
                browser.close()

if __name__ == "__main__":
    ejecutar()
