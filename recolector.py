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
import plotly.graph_objects as go
import holidays

# --- CONFIGURACIÓN ---
URL_AFORO = "https://synergym.provis.es/Ocupacion/Prevision"
USUARIO = os.environ.get("SYNERGYM_USER", "")
PASSWORD = os.environ.get("SYNERGYM_PASS", "")
NOMBRE_GIMNASIO = os.environ.get("SYNERGYM_GYM", "").strip()

if NOMBRE_GIMNASIO == "-":
    NOMBRE_GIMNASIO = ""

ARCHIVO_CSV = "historial_aforo.csv"
ARCHIVO_HTML = "index.html"
ARCHIVO_GRAFICO_7D_LV = "grafico_7d_lv.png"
ARCHIVO_GRAFICO_7D_FS = "grafico_7d_fs.png"
ARCHIVO_GRAFICO_MEDIAS_LV = "grafico_medias_lv.png"
ARCHIVO_GRAFICO_MEDIAS_FS = "grafico_medias_fs.png"

SELECTOR_AFORO = "h2.ocupacionActual"
ZONA_HORARIA = ZoneInfo("Europe/Madrid")

# Festivos nacionales + Castilla-La Mancha ("CM") + tus festivos locales a mano
FESTIVOS_AUTO = holidays.Spain(subdiv="CM")
FESTIVOS_LOCALES = [
    # "2027-01-23",  # Añade aquí tus festivos locales en formato YYYY-MM-DD
    "2027-03-19", #San José, día del Padre
    "2027-03-29" #Lunes de Pascua
]

DIAS_SEMANA = ["Lunes", "Martes", "Miércoles", "Jueves", "Viernes", "Sábado", "Domingos y festivos"]
DIAS_LABORABLES = ["Lunes", "Martes", "Miércoles", "Jueves", "Viernes"]
DIAS_FINDE = ["Sábado", "Domingos y festivos"]

COLORES_DIAS = {
    "Lunes": "#1f77b4",
    "Martes": "#ff7f0e",
    "Miércoles": "#2ca02c",
    "Jueves": "#d62728",
    "Viernes": "#9467bd",
    "Sábado": "#8c564b",
    "Domingos y festivos": "#e377c2",
    "Festivo": "#17becf"  # Turquesa exclusivo para festivos en los últimos 7 días
}

ESTILOS_DIAS = {
    "Lunes":               {"linestyle": "-",  "marker": "o"},
    "Martes":              {"linestyle": "--", "marker": "s"},
    "Miércoles":           {"linestyle": "-.", "marker": "^"},
    "Jueves":              {"linestyle": ":",  "marker": "D"},
    "Viernes":             {"linestyle": "-",  "marker": "v"},
    "Sábado":              {"linestyle": "-",  "marker": "o"},
    "Domingos y festivos": {"linestyle": "--", "marker": "s"},
    "Festivo":             {"linestyle": "-.", "marker": "^"}
}

def es_domingo_o_festivo(ahora):
    fecha_str = ahora.strftime("%Y-%m-%d")
    return (ahora.weekday() == 6) or (ahora.date() in FESTIVOS_AUTO) or (fecha_str in FESTIVOS_LOCALES)

def gimnasio_abierto():
    ahora = datetime.now(ZONA_HORARIA)
    dia = ahora.weekday()
    hora = ahora.hour

    if es_domingo_o_festivo(ahora):
        return 9 <= hora < 14
    elif 0 <= dia <= 4:
        return 6 <= hora < 23
    elif dia == 5:
        return 9 <= hora < 18
    return False

def guardar_en_csv(aforo_actual, aforo_maximo):
    ahora = datetime.now(ZONA_HORARIA)
    fecha = ahora.strftime("%Y-%m-%d")
    dia_semana = "Domingos y festivos" if es_domingo_o_festivo(ahora) else DIAS_SEMANA[ahora.weekday()]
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
    
    df_completo["Día"] = df_completo["Día"].replace("Domingo", "Domingos y festivos")

    idx_max = df_completo["Aforo Actual"].idxmax()
    fila_max = df_completo.loc[idx_max]

    df_calc = df_completo.copy()
    hora_base = pd.to_datetime("2000-01-01 " + df_calc["Hora"])
    df_calc["Hora_num"] = hora_base.dt.hour
    df_calc["Hora_dt"] = (hora_base - pd.Timedelta(minutes=5)).dt.round("15min") + pd.Timedelta(minutes=5)
    df_calc["Franja"] = df_calc["Hora_dt"].dt.strftime("%H:%M")

    cond_lv = df_calc["Día"].isin(DIAS_LABORABLES) & (df_calc["Hora_num"] >= 10) & (df_calc["Hora_num"] < 22)
    cond_sab = (df_calc["Día"] == "Sábado") & (df_calc["Hora_num"] >= 10) & (df_calc["Hora_num"] < 17)
    cond_dom = (df_calc["Día"] == "Domingos y festivos") & (df_calc["Hora_num"] >= 10) & (df_calc["Hora_num"] < 13)
    df_central = df_calc[cond_lv | cond_sab | cond_dom]

    filas_tabla = []
    for dia in DIAS_SEMANA:
        sub_central = df_central[df_central["Día"] == dia]

        sub_manana = sub_central[sub_central["Franja"] < "14:30"]
        if not sub_manana.empty:
            medias_manana = sub_manana.groupby("Franja")["Aforo Actual"].mean()
            mejor_manana = medias_manana.idxmin()
            media_min_m = round(medias_manana.min())
            col_manana = f"**{mejor_manana}** ({media_min_m} pers.)"
        else:
            col_manana = "Pendiente"

        if dia == "Domingos y festivos":
            col_tarde = "—"
        else:
            sub_tarde = sub_central[sub_central["Franja"] >= "14:30"]
            if not sub_tarde.empty:
                medias_tarde = sub_tarde.groupby("Franja")["Aforo Actual"].mean()
                mejor_tarde = medias_tarde.idxmin()
                media_min_t = round(medias_tarde.min())
                col_tarde = f"**{mejor_tarde}** ({media_min_t} pers.)"
            else:
                col_tarde = "Pendiente"

        sub_total = df_calc[df_calc["Día"] == dia]
        if not sub_total.empty:
            medias_punta = sub_total.groupby("Franja")["Aforo Actual"].mean()
            peor_hora = medias_punta.idxmax()
            media_max = round(medias_punta.max())
            col_peor = f"{peor_hora} ({media_max} pers.)"
        else:
            col_peor = "Pendiente"

        filas_tabla.append(f"| {dia} | {col_manana} | {col_tarde} | {col_peor} |")

    tabla_md = "\n".join(filas_tabla)

    contenido_readme = f"""# Monitor de Aforo - Synergym

👉 **[Abrir panel de gráficos interactivos](https://ram-ort.github.io/monitor-synergym/)**

## Media histórica (fines de semana y festivos)
![Media histórica S-D](grafico_medias_fs.png)

## Últimos 7 días (fines de semana y festivos)
![Últimos 7 días S-D](grafico_7d_fs.png)

## Media histórica (lunes a viernes)
![Media histórica L-V](grafico_medias_lv.png)

## Últimos 7 días (lunes a viernes)
![Últimos 7 días L-V](grafico_7d_lv.png)

## Resumen estadístico

* **Récord máximo histórico:** **{int(fila_max['Aforo Actual'])} personas** ({fila_max['Ocupación (%)']}%) — {fila_max['Día']} {fila_max['Fecha']} a las {fila_max['Hora'][:5]}

### Mejores y peores horas por día (según media histórica)
*(Excluyendo primeras y últimas horas)*

| Día | Mejor hora (mañana) | Mejor hora (tarde) | Hora punta (más gente) |
| :--- | :--- | :--- | :--- |
{tabla_md}

"""

    with open("README.md", mode="w", encoding="utf-8") as f:
        f.write(contenido_readme)
    print("README.md actualizado.")


def generar_graficos():
    if not os.path.exists(ARCHIVO_CSV):
        return

    df_completo = pd.read_csv(ARCHIVO_CSV, sep=";")
    df_completo["Día"] = df_completo["Día"].replace("Domingo", "Domingos y festivos")
    if df_completo.empty:
        return

    hace_7_dias = (datetime.now(ZONA_HORARIA) - timedelta(days=6)).strftime("%Y-%m-%d")
    df_7d = df_completo[df_completo["Fecha"] >= hace_7_dias].copy()
    if not df_7d.empty:
        df_7d["Hora_dt"] = pd.to_datetime("2000-01-01 " + df_7d["Hora"])

    df_medias = df_completo.copy()
    hora_base = pd.to_datetime("2000-01-01 " + df_medias["Hora"])
    df_medias["Hora_dt"] = (hora_base - pd.Timedelta(minutes=5)).dt.round("15min") + pd.Timedelta(minutes=5)
    medias = df_medias.groupby(["Día", "Hora_dt"])["Aforo Actual"].mean().reset_index()

    inicio_fs = pd.to_datetime("2000-01-01 09:00:00")
    fin_fs = pd.to_datetime("2000-01-01 18:00:00")

    # --- GRÁFICOS PNG ---
    if not df_7d.empty:
        plt.figure(figsize=(12, 6))
        for dia_nombre in DIAS_LABORABLES:
            sub_df = df_7d[df_7d["Día"] == dia_nombre]
            for fecha, datos_dia in sub_df.groupby("Fecha"):
                datos_dia = datos_dia.sort_values("Hora_dt")
                estilo = ESTILOS_DIAS.get(dia_nombre, {"linestyle": "-", "marker": "o"})
                plt.plot(datos_dia["Hora_dt"], datos_dia["Aforo Actual"], color=COLORES_DIAS[dia_nombre],
                         linestyle=estilo["linestyle"], marker=estilo["marker"], markersize=5, linewidth=2, alpha=0.85,
                         label=f"{dia_nombre} ({fecha})")
        ax = plt.gca()
        ax.xaxis.set_major_formatter(mdates.DateFormatter("%H:%M"))
        ax.xaxis.set_major_locator(mdates.HourLocator(interval=1))
        plt.title("Evolución del Aforo - Últimos 7 días (lunes a viernes)", fontsize=14, fontweight="bold")
        plt.xlabel("Hora del día", fontsize=11)
        plt.ylabel("Personas en el gimnasio", fontsize=11)
        plt.grid(True, linestyle="--", alpha=0.4)
        plt.legend(title="Días laborables", bbox_to_anchor=(1.02, 1), loc="upper left")
        plt.tight_layout()
        plt.savefig(ARCHIVO_GRAFICO_7D_LV, dpi=150)
        plt.close()

        # 2. Últimos 7 días S-D y Festivos (PNG)
        plt.figure(figsize=(12, 6))
        for dia_nombre in DIAS_FINDE:
            sub_df = df_7d[df_7d["Día"] == dia_nombre]
            for fecha, datos_dia in sub_df.groupby("Fecha"):
                datos_dia = datos_dia.sort_values("Hora_dt")
                
                # Comprobamos si la fecha es sábado, domingo real o festivo entre semana
                fecha_dt = pd.to_datetime(fecha)
                if dia_nombre == "Sábado":
                    prefijo = "Sáb"
                elif fecha_dt.weekday() == 6:
                    prefijo = "Dom"
                else:
                    prefijo = "Fest"

                clave_visual = "Festivo" if prefijo == "Fest" else dia_nombre
                estilo = ESTILOS_DIAS.get(clave_visual, {"linestyle": "-", "marker": "o"})
                plt.plot(
                    datos_dia["Hora_dt"],
                    datos_dia["Aforo Actual"],
                    color=COLORES_DIAS[clave_visual],
                    linestyle=estilo["linestyle"],
                    marker=estilo["marker"],
                    markersize=5,
                    linewidth=2,
                    alpha=0.85,
                    label=f"{prefijo} ({fecha})"
                )

        ax = plt.gca()
        ax.set_xlim(inicio_fs, fin_fs)
        ax.xaxis.set_major_formatter(mdates.DateFormatter("%H:%M"))
        ax.xaxis.set_major_locator(mdates.HourLocator(interval=1))
        plt.title("Evolución del Aforo - Últimos 7 días (Sábado, domingo y festivos)", fontsize=14, fontweight="bold")
        plt.xlabel("Hora del día", fontsize=11)
        plt.ylabel("Personas en el gimnasio", fontsize=11)
        plt.grid(True, linestyle="--", alpha=0.4)
        plt.legend(title="Fin de semana y festivos", bbox_to_anchor=(1.02, 1), loc="upper left")
        plt.tight_layout()
        plt.savefig(ARCHIVO_GRAFICO_7D_FS, dpi=150)
        plt.close()


    plt.figure(figsize=(12, 6))
    for dia_semana in DIAS_LABORABLES:
        datos_dia = medias[medias["Día"] == dia_semana].sort_values("Hora_dt")
        if not datos_dia.empty:
            estilo = ESTILOS_DIAS.get(dia_semana, {"linestyle": "-", "marker": "o"})
            plt.plot(datos_dia["Hora_dt"], datos_dia["Aforo Actual"], color=COLORES_DIAS[dia_semana],
                     linestyle=estilo["linestyle"], marker=estilo["marker"], markersize=5, linewidth=2, alpha=0.85,
                     label=dia_semana)
    ax = plt.gca()
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%H:%M"))
    ax.xaxis.set_major_locator(mdates.HourLocator(interval=1))
    plt.title("Aforo Medio Histórico (lunes a viernes)", fontsize=14, fontweight="bold")
    plt.xlabel("Hora del día", fontsize=11)
    plt.ylabel("Media de personas", fontsize=11)
    plt.grid(True, linestyle="--", alpha=0.4)
    plt.legend(title="Días laborables", bbox_to_anchor=(1.02, 1), loc="upper left")
    plt.tight_layout()
    plt.savefig(ARCHIVO_GRAFICO_MEDIAS_LV, dpi=150)
    plt.close()

    plt.figure(figsize=(12, 6))
    for dia_semana in DIAS_FINDE:
        datos_dia = medias[medias["Día"] == dia_semana].sort_values("Hora_dt")
        if not datos_dia.empty:
            estilo = ESTILOS_DIAS.get(dia_semana, {"linestyle": "-", "marker": "o"})
            plt.plot(datos_dia["Hora_dt"], datos_dia["Aforo Actual"], color=COLORES_DIAS[dia_semana],
                     linestyle=estilo["linestyle"], marker=estilo["marker"], markersize=5, linewidth=2, alpha=0.85,
                     label=dia_semana)
    ax = plt.gca()
    ax.set_xlim(inicio_fs, fin_fs)
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%H:%M"))
    ax.xaxis.set_major_locator(mdates.HourLocator(interval=1))
    plt.title("Aforo Medio Histórico (fines de semana y festivos)", fontsize=14, fontweight="bold")
    plt.xlabel("Hora del día", fontsize=11)
    plt.ylabel("Media de personas", fontsize=11)
    plt.grid(True, linestyle="--", alpha=0.4)
    plt.legend(title="Fin de semana", bbox_to_anchor=(1.02, 1), loc="upper left")
    plt.tight_layout()
    plt.savefig(ARCHIVO_GRAFICO_MEDIAS_FS, dpi=150)
    plt.close()

    # --- WEB INTERACTIVA PLOTLY (OPTIMIZADA PARA MÓVIL Y PC) ---
    figuras_html = []

    def crear_html_grafico(fig_obj, titulo, rango_x=None):
        fig_obj.update_xaxes(tickformat="%H:%M", dtick=7200000, range=rango_x)
        fig_obj.update_yaxes(title_text="")
        fig_obj.update_layout(
            title=dict(text=titulo, font=dict(size=15), x=0.02, y=0.96),
            height=420,
            hovermode="x unified",
            template="plotly_white",
            legend=dict(
                orientation="h",
                yanchor="bottom",
                y=1.02,
                xanchor="left",
                x=0,
                font=dict(size=11)
            ),
            margin=dict(l=30, r=10, t=85, b=35)
        )
        incluir_js = "cdn" if len(figuras_html) == 0 else False
        figuras_html.append(fig_obj.to_html(full_html=False, include_plotlyjs=incluir_js, config={"displayModeBar": False, "responsive": True}))

    # 1. Media histórica L-V
    fig1 = go.Figure()
    for dia in DIAS_LABORABLES:
        datos = medias[medias["Día"] == dia].sort_values("Hora_dt")
        if not datos.empty:
            fig1.add_trace(go.Scatter(
                x=datos["Hora_dt"], y=datos["Aforo Actual"].round(1),
                mode="lines+markers", name=dia,
                line=dict(color=COLORES_DIAS[dia], width=2.5),
                marker=dict(size=5),
                hovertemplate="%{x|%H:%M} → <b>%{y}</b><extra>" + dia + "</extra>"
            ))
    crear_html_grafico(fig1, "Media histórica (lunes a viernes)")
    
    # 2. Últimos 7 días L-V
    fig2 = go.Figure()
    if not df_7d.empty:
        for dia in DIAS_LABORABLES:
            sub = df_7d[df_7d["Día"] == dia]
            for fecha, datos in sub.groupby("Fecha"):
                datos = datos.sort_values("Hora_dt")
                # Etiqueta corta para móvil: ej. "Lun 07/12"
                etiqueta_corta = f"{dia[:3]} {fecha[8:10]}/{fecha[5:7]}"
                fig2.add_trace(go.Scatter(
                    x=datos["Hora_dt"], y=datos["Aforo Actual"],
                    mode="lines+markers", name=etiqueta_corta,
                    line=dict(color=COLORES_DIAS[dia], width=2.5),
                    marker=dict(size=5),
                    hovertemplate="%{x|%H:%M} → <b>%{y}</b><extra>" + etiqueta_corta + "</extra>"
                ))
    crear_html_grafico(fig2, "Últimos 7 días (lunes a viernes)")
    
    # 3. Media histórica S-D
    fig3 = go.Figure()
    for dia in DIAS_FINDE:
        datos = medias[medias["Día"] == dia].sort_values("Hora_dt")
        if not datos.empty:
            fig3.add_trace(go.Scatter(
                x=datos["Hora_dt"], y=datos["Aforo Actual"].round(1),
                mode="lines+markers", name=dia,
                line=dict(color=COLORES_DIAS[dia], width=2.5),
                marker=dict(size=5),
                hovertemplate="%{x|%H:%M} → <b>%{y}</b><extra>" + dia + "</extra>"
            ))
    crear_html_grafico(fig3, "Media histórica (fines de semana y festivos)", rango_x=[inicio_fs, fin_fs])

    # 4. Últimos 7 días S-D
    fig4 = go.Figure()
    if not df_7d.empty:
        for dia in DIAS_FINDE:
            sub = df_7d[df_7d["Día"] == dia]
            for fecha, datos in sub.groupby("Fecha"):
                datos = datos.sort_values("Hora_dt")
                # Comprobamos si esa fecha concreta era realmente un domingo (weekday == 6) o un festivo entre semana
                fecha_dt = pd.to_datetime(fecha)
                if dia == "Sábado":
                    prefijo = "Sáb"
                elif fecha_dt.weekday() == 6:
                    prefijo = "Dom"
                else:
                    prefijo = "Fest"

                clave_visual = "Festivo" if prefijo == "Fest" else dia
                etiqueta_corta = f"{prefijo} {fecha[8:10]}/{fecha[5:7]}"
                fig4.add_trace(go.Scatter(
                    x=datos["Hora_dt"], y=datos["Aforo Actual"],
                    mode="lines+markers", name=etiqueta_corta,
                    line=dict(color=COLORES_DIAS[clave_visual], width=2.5),
                    marker=dict(size=5),
                    hovertemplate="%{x|%H:%M} → <b>%{y}</b><extra>" + etiqueta_corta + "</extra>"
                ))
    crear_html_grafico(fig4, "Últimos 7 días (fines de semana y festivos)", rango_x=[inicio_fs, fin_fs])

    html_final = f"""<!DOCTYPE html>
<html lang="es">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0, maximum-scale=1.0, user-scalable=no">
    <title>Aforo Synergym</title>
    <style>
        * {{ box-sizing: border-box; }}
        body {{ font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif; max-width: 1100px; margin: 0 auto; padding: 10px; background: #f4f6f8; }}
        h1 {{ text-align: center; color: #222; font-size: 1.3rem; margin: 10px 0 5px; }}
        p.sub {{ text-align: center; color: #666; font-size: 0.85rem; margin-bottom: 15px; }}
        .caja-grafico {{ background: white; padding: 8px 4px; border-radius: 10px; box-shadow: 0 2px 5px rgba(0,0,0,0.06); margin-bottom: 16px; overflow: hidden; }}
    </style>
</head>
<body>
    <h1>Aforo Synergym</h1>
    <p class="sub">Toca un día en la leyenda para ocultarlo. Doble toque deja sólo ese día.</p>
    {''.join(f'<div class="caja-grafico">{g}</div>' for g in figuras_html)}
</body>
</html>"""

    with open(ARCHIVO_HTML, mode="w", encoding="utf-8") as f:
        f.write(html_final)


    actualizar_readme(df_completo)
    print("Gráficos PNG, panel interactivo index.html y README.md actualizados.")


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
