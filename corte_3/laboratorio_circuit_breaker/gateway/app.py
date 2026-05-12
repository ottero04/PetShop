from flask import Flask, jsonify
import requests
import logging
import time

app = Flask(__name__)

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s [%(levelname)s] %(message)s'
)
logger = logging.getLogger(__name__)

# ============================================================
# CIRCUIT BREAKER - Clase que maneja el estado del circuito
# ============================================================
class CircuitBreaker:
    def __init__(self, nombre, max_fallos=3, tiempo_espera=30):
        self.nombre = nombre          # Nombre del servicio (para logs)
        self.max_fallos = max_fallos  # Cuántos fallos antes de abrir
        self.tiempo_espera = tiempo_espera  # Segundos antes de intentar de nuevo
        self.fallos = 0               # Contador de fallos actuales
        self.estado = "CLOSED"        # CLOSED, OPEN, HALF_OPEN
        self.ultimo_fallo = None      # Momento del último fallo

    def llamar(self, url, timeout=5):
        # --- CIRCUITO ABIERTO: no hacemos la llamada ---
        if self.estado == "OPEN":
            tiempo_pasado = time.time() - self.ultimo_fallo
            if tiempo_pasado >= self.tiempo_espera:
                # Ya pasó suficiente tiempo → intentamos una vez (HALF-OPEN)
                logger.info(f"[{self.nombre}] Circuito HALF-OPEN → probando reconexión...")
                self.estado = "HALF_OPEN"
            else:
                restante = int(self.tiempo_espera - tiempo_pasado)
                logger.warning(f"[{self.nombre}] Circuito ABIERTO → bloqueando llamada. Reintento en {restante}s")
                return None, "circuito_abierto"

        # --- INTENTAMOS LA LLAMADA (CLOSED o HALF_OPEN) ---
        try:
            response = requests.get(url, timeout=timeout)

            # ✅ Llamada exitosa → cerramos el circuito
            if self.estado == "HALF_OPEN":
                logger.info(f"[{self.nombre}] Servicio recuperado → cerrando circuito ✅")
            self.fallos = 0
            self.estado = "CLOSED"
            return response, None

        except (requests.exceptions.ConnectionError, requests.exceptions.Timeout) as e:
            # ❌ Llamada fallida → contamos el fallo
            self.fallos += 1
            self.ultimo_fallo = time.time()
            tipo_error = "timeout" if isinstance(e, requests.exceptions.Timeout) else "conexion"
            logger.error(f"[{self.nombre}] Fallo #{self.fallos} ({tipo_error})")

            if self.fallos >= self.max_fallos:
                self.estado = "OPEN"
                logger.error(f"[{self.nombre}] ⚡ Circuito ABIERTO después de {self.fallos} fallos")
            elif self.estado == "HALF_OPEN":
                # Falló en el intento de prueba → volvemos a abrir
                self.estado = "OPEN"
                self.ultimo_fallo = time.time()
                logger.error(f"[{self.nombre}] ❌ Falló en HALF-OPEN → volviendo a OPEN")

            return None, tipo_error


# ============================================================
# INSTANCIAS INDEPENDIENTES por servicio
# Cada servicio tiene su propio contador de fallos y estado
# ============================================================
cb_mascotas = CircuitBreaker(nombre="backend-mascotas", max_fallos=3, tiempo_espera=30)
cb_usuarios = CircuitBreaker(nombre="servicio-usuarios", max_fallos=3, tiempo_espera=30)


# ============================================================
# ENDPOINTS
# ============================================================

@app.route("/mascotas")
def mascotas():
    response, error = cb_mascotas.llamar("http://backend:5000/mascotas")

    if error == "circuito_abierto":
        return jsonify({
            "error": "Servicio de mascotas no disponible temporalmente",
            "estado_circuito": "ABIERTO"
        }), 503

    if response is None:
        return jsonify({"error": "No se pudo conectar al servicio de mascotas"}), 503

    data = response.json()
    if not data:
        logger.warning("[backend-mascotas] Respondió vacío")
        return jsonify({"mensaje": "Sin datos"}), 204

    logger.info("GET /mascotas OK")
    return jsonify(data)


@app.route("/mascotas/<int:id>")
def mascota_por_id(id):
    response, error = cb_mascotas.llamar(f"http://backend:5000/mascotas/{id}")

    if error == "circuito_abierto":
        return jsonify({
            "error": "Servicio de mascotas no disponible temporalmente",
            "estado_circuito": "ABIERTO"
        }), 503

    if response is None:
        return jsonify({"error": "No se pudo conectar al servicio de mascotas"}), 503

    if response.status_code == 404:
        logger.warning(f"Mascota {id} no encontrada")
        return jsonify({"error": "Mascota no encontrada"}), 404

    data = response.json()
    logger.info(f"GET /mascotas/{id} OK")
    return jsonify(data)


@app.route("/usuarios")
def usuarios():
    # cb_usuarios es INDEPENDIENTE de cb_mascotas
    # Si mascotas falla, usuarios sigue funcionando y viceversa
    response, error = cb_usuarios.llamar("http://usuarios:5000/usuarios")

    if error == "circuito_abierto":
        return jsonify({
            "error": "Servicio de usuarios no disponible temporalmente",
            "estado_circuito": "ABIERTO"
        }), 503

    if response is None:
        return jsonify({"error": "No se pudo conectar al servicio de usuarios"}), 503

    data = response.json()
    if not data:
        logger.warning("[servicio-usuarios] Respondió vacío")
        return jsonify({"mensaje": "Sin datos"}), 204

    logger.info("GET /usuarios OK")
    return jsonify(data)


@app.route("/resumen")
def resumen():
    # /resumen llama a AMBOS servicios de forma independiente
    # Si uno falla, devuelve lo que pudo obtener del otro
    resultado = {
        "usuarios": [],
        "mascotas": [],
        "estado": {}
    }

    # Intentamos usuarios
    response_u, error_u = cb_usuarios.llamar("http://usuarios:5000/usuarios")
    if response_u is not None:
        resultado["usuarios"] = response_u.json()
        resultado["estado"]["usuarios"] = "OK"
    else:
        motivo = "circuito abierto" if error_u == "circuito_abierto" else "servicio caído"
        resultado["estado"]["usuarios"] = f"NO DISPONIBLE ({motivo})"
        logger.warning(f"[resumen] Usuarios no disponible: {motivo}")

    # Intentamos mascotas (independiente, aunque usuarios haya fallado)
    response_m, error_m = cb_mascotas.llamar("http://backend:5000/mascotas")
    if response_m is not None:
        resultado["mascotas"] = response_m.json()
        resultado["estado"]["mascotas"] = "OK"
    else:
        motivo = "circuito abierto" if error_m == "circuito_abierto" else "servicio caído"
        resultado["estado"]["mascotas"] = f"NO DISPONIBLE ({motivo})"
        logger.warning(f"[resumen] Mascotas no disponible: {motivo}")

    logger.info(f"GET /resumen → estado: {resultado['estado']}")
    return jsonify(resultado)


# ============================================================
# ENDPOINT DE DIAGNÓSTICO (para ver el estado de los circuitos)
# ============================================================
@app.route("/estado")
def estado_circuitos():
    return jsonify({
        "circuitos": {
            "mascotas": {
                "estado": cb_mascotas.estado,
                "fallos_acumulados": cb_mascotas.fallos,
                "max_fallos": cb_mascotas.max_fallos,
                "tiempo_espera_segundos": cb_mascotas.tiempo_espera
            },
            "usuarios": {
                "estado": cb_usuarios.estado,
                "fallos_acumulados": cb_usuarios.fallos,
                "max_fallos": cb_usuarios.max_fallos,
                "tiempo_espera_segundos": cb_usuarios.tiempo_espera
            }
        }
    })


if __name__ == "__main__":
    app.run(host='0.0.0.0', port=5000)