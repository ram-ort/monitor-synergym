import os
import time
import re
from datetime import datetime
from playwright.sync_api import sync_playwright
from plyer import notification
import openpyxl

# --- CONFIGURACIÓN ---
URL_AFORO = "https://synergym.provis.es/Ocupacion/Prevision"
USUARIO = "ramsesortiztorrejon@gmail.com"
PASSWORD = "55Ar68Ra"
NOMBRE_GIMNASIO = ""  # Déjalo vacío si ya entra directo al tuyo

UMBRAL_PREAVISO = 55   # Solo imprime aviso en consola
UMBRAL_ALERTA = 45     # Imprime alerta + sonido + notificación emergente (solo 1 vez)
MINUTOS_ESPERA = 15

ARCHIVO_EXCEL = "historial_aforo.xlsx"
SELECTOR_AFORO = "h2.ocupacionActual"
alerta_enviada = False

DIAS_SEMANA = ["Lunes", "Martes", "Miércoles", "Jueves", "Viernes", "Sábado", "Domingo"]

def gimnasio_abierto():
    ahora = datetime.now()
    dia = ahora.weekday()  # 0 = Lunes ... 4 = Viernes, 5 = Sábado, 6 = Domingo
    hora = ahora.hour      # Hora en formato 0 a 23

    if 0 <= dia <= 4:      # Lunes a Viernes: de 06:00 a 22:59 (cierra a las 23:00)
        return 6 <= hora < 23
    elif dia == 5:         # Sábado: de 09:00 a 17:59 (cierra a las 18:00)
        return 9 <= hora < 18
    elif dia == 6:         # Domingo: de 09:00 a 13:59 (cierra a las 14:00)
        return 9 <= hora < 14
    return False

def guardar_en_excel(aforo_actual, aforo_maximo):
    ahora = datetime.now()
    fecha = ahora.strftime("%Y-%m-%d")
    dia_semana = DIAS_SEMANA[ahora.weekday()]
    hora = ahora.strftime("%H:%M:%S")
    porcentaje = round((aforo_actual / aforo_maximo) * 100, 1) if aforo_maximo > 0 else 0

    try:
        if os.path.exists(ARCHIVO_EXCEL):
            wb = openpyxl.load_workbook(ARCHIVO_EXCEL)
            ws = wb.active
        else:
            wb = openpyxl.Workbook()
            ws = wb.active
            ws.title = "Aforo Synergym"
            ws.append(["Fecha", "Día", "Hora", "Aforo Actual", "Aforo Máximo", "Ocupación (%)"])

        ws.append([fecha, dia_semana, hora, aforo_actual, aforo_maximo, porcentaje])
        wb.save(ARCHIVO_EXCEL)
    except PermissionError:
        print(f"[{hora}] ⚠️ No se pudo guardar en Excel porque tienes el archivo abierto. Ciérralo para que siga registrando.")
    except Exception as e:
        print(f"[{hora}] Error al guardar en Excel: {e}")

def comprobar_aforo():
    global alerta_enviada
    
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page()
        
        try:
            page.goto(URL_AFORO, wait_until="domcontentloaded")
            time.sleep(2)

            # 1. Cerrar aviso de cookies si aparece
            boton_cookies = page.locator("button:has-text('Permitir todas'), a:has-text('Permitir todas'), button:has-text('Utilizar sólo cookies necesarias')").first
            if boton_cookies.is_visible():
                boton_cookies.click()
                time.sleep(1)

            # 2. Seleccionar gimnasio si se ha configurado uno
            if NOMBRE_GIMNASIO:
                page.locator("text=Synergym Guindos").first.click()
                page.locator(f"text={NOMBRE_GIMNASIO}").first.click()
                time.sleep(1)

            # 3. Iniciar sesión si aparece el formulario
            if page.locator("input[type='password']").is_visible():
                page.locator("input[type='text'], input[type='email']").first.fill(USUARIO)
                page.locator("input[type='password']").fill(PASSWORD)
                page.locator("button:has-text('Iniciar sesión'), input[type='submit'], a:has-text('Iniciar sesión')").first.click()
                time.sleep(4)

            # 4. Asegurar que estamos en la página de previsión
            if "Prevision" not in page.url:
                page.goto(URL_AFORO, wait_until="domcontentloaded")
                time.sleep(3)

            # 5. Leer el aforo
            elemento = page.locator(SELECTOR_AFORO)
            elemento.wait_for(timeout=15000)
            texto = elemento.inner_text()
            
            coincidencia = re.search(r'(\d+)\s*/\s*(\d+)', texto)
            
            if coincidencia:
                aforo_actual = int(coincidencia.group(1))
                aforo_maximo = int(coincidencia.group(2))
                hora = time.strftime('%H:%M:%S')
                
                guardar_en_excel(aforo_actual, aforo_maximo)
                
                if aforo_actual < UMBRAL_ALERTA:
                    if not alerta_enviada:
                        print(f"[{hora}] 🚨 ¡ALERTA! Aforo muy bajo: {aforo_actual} de {aforo_maximo} (Guardado en Excel)")
                        print("\a")
                        notification.notify(
                            title="¡Aforo Synergym por debajo de 45!",
                            message=f"Ahora mismo hay {aforo_actual} de {aforo_maximo} personas.",
                            app_name="Monitor Synergym",
                            timeout=15
                        )
                        alerta_enviada = True
                    else:
                        print(f"[{hora}] Aforo sigue bajo ({aforo_actual} de {aforo_maximo}) - ya avisado")
                
                elif aforo_actual < UMBRAL_PREAVISO:
                    alerta_enviada = False
                    print(f"[{hora}] ⚠️ Aviso: El aforo ha bajado de {UMBRAL_PREAVISO} (Actual: {aforo_actual} de {aforo_maximo})")
                
                else:
                    alerta_enviada = False
                    print(f"[{hora}] Aforo actual: {aforo_actual} de {aforo_maximo}")
            else:
                print(f"Texto inesperado: {texto}")

        except Exception as e:
            print(f"[{time.strftime('%H:%M:%S')}] Error al comprobar el aforo: {e}")
        finally:
            browser.close()

if __name__ == "__main__":
    print(f"Monitorizando Synergym en horario de apertura y guardando en '{ARCHIVO_EXCEL}'...")
    estaba_cerrado = False
    
    while True:
        if gimnasio_abierto():
            estaba_cerrado = False
            comprobar_aforo()
        else:
            alerta_enviada = False  # Reinicia el aviso para el día siguiente
            if not estaba_cerrado:
                print(f"[{time.strftime('%H:%M:%S')}] 💤 Gimnasio cerrado. En espera hasta la próxima apertura...")
                estaba_cerrado = True
        
        time.sleep(MINUTOS_ESPERA * 60)
