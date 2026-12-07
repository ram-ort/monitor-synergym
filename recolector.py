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

def actualizar_readme(df_completo):
    if df_completo.empty:
        return

    # 1. Récord máximo histórico
    idx_max = df_completo["Aforo Actual"].idxmax()
    fila_max = df_completo.loc[idx_max]

    # 2. Preparar tramos horarios redondeados para medias
    df_calc = df_completo.copy()
    hora_base = pd.to_datetime("2000-01-01 " + df_calc["Hora"])
    df_calc["Hora_num"] = hora_base.dt.hour
    df_calc["Hora_dt"] = (hora_base - pd.Timedelta(minutes=5)).dt.round("15min") + pd.Timedelta(minutes=5)
    df_calc["Franja"] = df_calc["Hora_dt"].dt.strftime("%H:%M")

    # Filtrar excluyendo la primera y la última hora de apertura de cada día
    cond_lv = df_calc["Día"].isin(DIAS_LABORABLES) & (df_calc["Hora_num"] >= 7) & (df_calc["Hora_num"] < 22)
    cond_sab = (df_calc["Día"] == "Sábado") & (df_calc["Hora_num"] >= 10) & (df_calc["Hora_num"] < 17)
    cond_dom = (df_calc["Día"] == "Domingo") & (df_calc["Hora_num"] >= 10) & (df_calc["Hora_num"] < 13)
    df_central = df_calc[cond_lv | cond_sab | cond_dom]

    # Mínimo histórico en horario central
    texto_min = "Sin datos suficientes aún"
    if not df_central.empty:
        idx_min = df_central["Aforo Actual"].idxmin()
        fila_min = df_central.loc[idx_min]
        texto_min = f"**{int(fila_min['Aforo Actual'])} personas** ({fila_min['Ocupación (%)']}%) — {fila_min['Día']} {fila_min['Fecha']} a las {fila_min['Hora'][:5]}"

    # 3. Tabla resumen por día de la semana
    filas_tabla = []
    for dia in DIAS_SEMANA:
        sub_central = df_central[df_central["Día"] == dia]
        if not sub_central.empty:
            medias_valle = sub_central.groupby("Franja")["Aforo Actual"].mean()
            mejor_hora = medias_valle.idxmin()
            media_min = round(medias_valle.min(), 1)
            col_mejor = f"**{mejor_hora}** ({media_min} pers.)"
        else:
            col_mejor = "Pendiente"

        sub_total = df_calc[df_calc["Día"] == dia]
        if not sub_total.empty:
            medias_punta = sub_total.groupby("Franja")["Aforo Actual"].mean()
            peor_hora = medias_punta.idxmax()
            media_max = round(medias_punta.max(), 1)
            col_peor = f"{peor_hora} ({media_max} pers.)"
        else:
            col_peor = "Pendiente"

        filas_tabla.append(f"| {dia} | {col_mejor} | {col_peor} |")

    tabla_md = "\n".join(filas_tabla)
    ultima_act = datetime.now(ZONA_HORARIA).strftime("%d/%m/%Y %H:%M")

    contenido_readme = f"""# Monitor de Aforo - Synergym
*Última actualización: {ultima_act} | Total de registros: {len(df_completo)}*

## Resumen Estadístico

* **Récord máximo histórico:** **{int(fila_max['Aforo Actual'])} personas** ({fila_max['Ocupación (%)']}%) — {fila_max['Día']} {fila_max['Fecha']} a las {fila_max['Hora'][:5]}
* **Mínimo histórico (horario central):** {texto_min}

### Mejores y peores horas por día (según media histórica)
*(La "Mejor hora" excluye la primera y la última hora de apertura de cada jornada)*

| Día | Mejor hora (menos gente) | Hora punta (más gente) |
| :--- | :--- | :--- |
{tabla_md}

---

## Últimos 7 días (Lunes a Viernes)
![Últimos 7 días L-V](grafico_7d_lv.png)

## Últimos 7 días (Sábado y Domingo)
![Últimos 7 días S-D](grafico_7d_fs.png)

## Media histórica (Lunes a Viernes)
![Media histórica L-V](grafico_medias_lv.png)

## Media histórica (Sábado y Domingo)
![Media histórica S-D](grafico_medias_fs.png)
"""

    with open("README.md", mode="w", encoding="utf-8") as f:
        f.write(contenido_readme)
    print("README.md actualizado con las estadísticas.")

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

        # --- GRÁFICO 1: ÚLTIMOS 7 DÍAS (LUNES A VIERNES) ---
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

        # --- GRÁFICO 2: ÚLTIMOS 7 DÍAS (SÁBADO Y DOMINGO) ---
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

    actualizar_readme(df_completo)
    print("Los 4 gráficos y el README.md se han actualizado correctamente.")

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
                    return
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

