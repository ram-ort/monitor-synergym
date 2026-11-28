import os
import csv
import time
import re
from datetime import datetime
from zoneinfo import ZoneInfo
from playwright.sync_api import sync_playwright

# --- CONFIGURACIÓN ---
URL_AFORO = "https://synergym.provis.es/Ocupacion/Prevision"
USUARIO = os.environ.get("SYNERGYM_USER", "")
PASSWORD = os.environ.get("SYNERGYM_PASS", "")
NOMBRE_GIMNASIO = os.environ.get("SYNERGYM_GYM", "").strip()

# Si pusiste un guion "-" en el secreto porque no necesitas elegir gimnasio, lo ignoramos
if NOMBRE_GIMNASIO == "-":
    NOMBRE_GIMNASIO = ""

ARCHIVO_CSV = "historial_aforo.csv"
SELECTOR_AFORO = "h2.ocupacionActual"
ZONA_HORARIA = ZoneInfo("Europe/Madrid")
DIAS_SEMANA = ["Lunes", "Martes", "Miércoles", "Jueves", "Viernes", "Sábado", "Domingo"]

def gimnasio_abierto():
    ahora = datetime.now(ZONA_HORARIA)
    dia = ahora.weekday()  # 0=Lunes ... 4=Viernes, 5=Sábado, 6=Domingo
    hora = ahora.hour

    if 0 <= dia <= 4:      # Lunes a Viernes: 06:00 a 22:59
        return 6 <= hora < 23
    elif dia == 5:         # Sábado: 09:00 a 17:59
        return 9 <= hora < 18
    elif dia == 6:         # Domingo: 09:00 a 13:59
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

def ejecutar():
    if not gimnasio_abierto():
        print("Gimnasio cerrado según horario de España. No se recaban datos.")
        return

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
            elemento.wait_for(timeout=15000)
            texto = elemento.inner_text()
            
            coincidencia = re.search(r'(\d+)\s*/\s*(\d+)', texto)
            if coincidencia:
                aforo_actual = int(coincidencia.group(1))
                aforo_maximo = int(coincidencia.group(2))
                guardar_en_csv(aforo_actual, aforo_maximo)
                print(f"Guardado: {aforo_actual} / {aforo_maximo}")
            else:
                print(f"Texto inesperado: {texto}")

        except Exception as e:
            print(f"Error al comprobar el aforo: {e}")
        finally:
            browser.close()

if __name__ == "__main__":
    ejecutar()
