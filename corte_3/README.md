# Laboratorio: Sistema que aprende a fallar
## Circuit Breaker — PetShop

---

## FASE 1 – OBSERVAR (sin modificar código)

**¿Qué hicimos?**
Apagamos el servicio de mascotas con `docker stop petshop-backend-1` y hacemos varias peticiones al gateway desde el navegador en `http://localhost:5000/mascotas`. Luego revisamos los logs con `docker logs petshop-gateway-1`.

**¿Qué hace el sistema actualmente?**
El sistema sigue intentando conectarse al backend en cada petición sin importar que ya haya fallado antes. En los logs se puede ver que el mensaje `[ERROR] Servicio backend caído` aparece repetido cada vez que se hace una petición, a las 04:07:25, 04:07:31, 04:07:33, 04:07:39 y 04:07:44. Cada una espera el timeout completo antes de responder el error 503. No hay ninguna diferencia entre la primera petición y la quinta, el sistema no aprende ni recuerda que el servicio está caído.

**¿Se protege o insiste?**
Insiste. El gateway no tiene ninguna memoria de fallos anteriores. Cada vez que se recarga la página vuelve a intentar la conexión desde cero, hace esperar al usuario varios segundos y devuelve el mismo error. No hay ningún mecanismo que detenga o controle ese comportamiento.

![Fase 1](evidencias/Fase-1.png)

---

## FASE 2 – APLICAR (Extensión del Circuit Breaker)

**¿Qué hicimos?**
A partir del Circuit Breaker implementado en clase para `/mascotas`, aplicamos la misma lógica en los demás endpoints del gateway: `/usuarios`, `/mascotas/<id>` y `/resumen`. En los logs de esta fase se ve cómo el sistema empieza a contar los fallos: Fallo #1 a las 04:20:40, Fallo #2 a las 04:21:37, Fallo #3 a las 04:21:44, y en ese momento aparece el mensaje ` Circuito ABIERTO después de 3 fallos`. A partir de ahí las siguientes peticiones ya no esperan el timeout sino que son bloqueadas de inmediato con el mensaje `Circuito ABIERTO → bloqueando llamada. Reintento en 28s`, luego 26s, luego 24s.

**¿Cada servicio debe tener su propio contador de fallos?**
Sí. Decidimos crear una instancia del Circuit Breaker independiente por cada servicio:
```python
cb_mascotas = CircuitBreaker(nombre="backend-mascotas", max_fallos=3, tiempo_espera=30)
cb_usuarios = CircuitBreaker(nombre="servicio-usuarios", max_fallos=3, tiempo_espera=30)
```
Si usáramos un solo contador compartido, los fallos de mascotas afectarían el contador de usuarios y se abriría el circuito de un servicio que está funcionando bien.

**¿El circuito debe abrirse de forma independiente por servicio?**
Sí. Cada instancia maneja su propio estado. Si el backend de mascotas acumula 3 fallos y su circuito se abre, el servicio de usuarios sigue recibiendo y respondiendo peticiones con normalidad.

**¿Qué pasa si falla un servicio pero el otro sigue funcionando?**
En `/resumen` llamamos a los dos servicios de forma independiente. Si uno falla, devolvemos los datos del que sí respondió y en el campo `estado` explicamos qué pasó con cada uno:
```json
{
  "usuarios": [...],
  "mascotas": [],
  "estado": {
    "usuarios": "OK",
    "mascotas": "NO DISPONIBLE (circuito abierto)"
  }
}
```

![Fase 2](evidencias/Fase-2.png)

---

## FASE 3 – INVESTIGAR (Half-Open)

**¿Qué significa "half-open"?**
Es el estado intermedio del Circuit Breaker, entre abierto y cerrado. Cuando el circuito lleva un tiempo bloqueando las llamadas, pasa a "medio abierto" para verificar si el servicio ya se recuperó. No vuelve a confiar completamente de una vez, primero deja pasar una sola petición de prueba para ver qué pasa. En el navegador se puede ver que mientras el circuito está abierto, el gateway responde inmediatamente con `"error": "Servicio de mascotas no disponible temporalmente"` y `"estado_circuito": "ABIERTO"` sin intentar contactar al backend.

**¿Cuándo se vuelve a intentar una llamada?**
Cuando pasan los 30 segundos definidos desde el último fallo registrado. En ese momento el estado cambia de `OPEN` a `HALF_OPEN` y se deja pasar una petición de prueba al servicio.

**¿Qué pasa si el servicio vuelve a fallar?**
El circuito vuelve a abrirse de inmediato y reinicia el tiempo de espera de 30 segundos. No acumula más fallos, simplemente regresa al estado `OPEN` y empieza a contar el tiempo de nuevo.

![Fase 3](evidencias/Fase-3.png)

---

## FASE 4 – IMPLEMENTAR (Recuperación)

**¿Qué hicimos?**
Aplicamos en el sistema la lógica completa de recuperación dentro del método `llamar()` de la clase `CircuitBreaker`:

- **Espera controlada**: definimos 30 segundos como tiempo de espera antes de intentar de nuevo.
- **Un nuevo intento de conexión**: cuando pasan los 30 segundos el circuito pasa a `HALF_OPEN` y permite una petición de prueba.
- **Cerrar circuito si funciona**: en los logs se ve a las 04:25:24 el mensaje `Circuito HALF-OPEN → probando reconexión...`, luego `Servicio recuperado → cerrando circuito ✅`, y de inmediato `GET /mascotas OK` con respuesta `200`.
- **Volver a abrir si falla**: si la petición de prueba falla, el circuito regresa a `OPEN` y reinicia el tiempo de espera.

```python
# Cerrar circuito si funciona
if self.estado == "HALF_OPEN":
    logger.info(f"[{self.nombre}] Servicio recuperado → cerrando circuito ✅")
self.fallos = 0
self.estado = "CLOSED"

# Volver a abrir si falla
elif self.estado == "HALF_OPEN":
    self.estado = "OPEN"
    self.ultimo_fallo = time.time()
    logger.error(f"[{self.nombre}] ❌ Falló en HALF-OPEN → volviendo a OPEN")
```

![Fase 4](evidencias/Fase-4.png)

---

## FASE 5 – VALIDAR

**1. Servicio funcionando**
Con todos los contenedores activos el gateway responde correctamente. El navegador muestra los datos reales: Firulais (Perro, usuario 1), Luna (Gato, usuario 2), Rex (Perro, usuario 1) y Nemo (Pez, usuario 2). El circuito está en estado `CLOSED` con 0 fallos acumulados.

**2. Servicio caído**
Al apagar el backend con `docker stop petshop-backend-1` el circuito empieza a contar fallos. Después del tercer fallo aparece en los logs `⚡ Circuito ABIERTO después de 3 fallos` y el sistema deja de intentar la conexión.

**3. Circuito abierto**
Con el circuito abierto el navegador recibe respuesta inmediata sin esperar el timeout. El gateway devuelve `"estado_circuito": "ABIERTO"` y en los logs aparece el tiempo restante para el siguiente intento bajando de 28s a 26s a 24s.

**4. Recuperación del servicio**
Al levantar el backend con `docker start petshop-backend-1` y esperar 30 segundos, el circuito pasa a `HALF-OPEN` automáticamente, hace una petición de prueba, el servicio responde bien y el circuito vuelve a `CLOSED`. El sistema se recupera solo sin necesidad de reiniciar el gateway.

![Fase 5](evidencias/Fase-5.png)

---

## Código implementado

### Circuit Breaker en todos los endpoints

```python
class CircuitBreaker:
    def __init__(self, nombre, max_fallos=3, tiempo_espera=30):
        self.nombre = nombre
        self.max_fallos = max_fallos
        self.tiempo_espera = tiempo_espera
        self.fallos = 0
        self.estado = "CLOSED"
        self.ultimo_fallo = None

    def llamar(self, url, timeout=5):
        if self.estado == "OPEN":
            tiempo_pasado = time.time() - self.ultimo_fallo
            if tiempo_pasado >= self.tiempo_espera:
                logger.info(f"[{self.nombre}] Circuito HALF-OPEN → probando reconexión...")
                self.estado = "HALF_OPEN"
            else:
                restante = int(self.tiempo_espera - tiempo_pasado)
                logger.warning(f"[{self.nombre}] Circuito ABIERTO → bloqueando llamada. Reintento en {restante}s")
                return None, "circuito_abierto"

        try:
            response = requests.get(url, timeout=timeout)
            if self.estado == "HALF_OPEN":
                logger.info(f"[{self.nombre}] Servicio recuperado → cerrando circuito ✅")
            self.fallos = 0
            self.estado = "CLOSED"
            return response, None

        except (requests.exceptions.ConnectionError, requests.exceptions.Timeout) as e:
            self.fallos += 1
            self.ultimo_fallo = time.time()
            tipo_error = "timeout" if isinstance(e, requests.exceptions.Timeout) else "conexion"
            logger.error(f"[{self.nombre}] Fallo #{self.fallos} ({tipo_error})")

            if self.fallos >= self.max_fallos:
                self.estado = "OPEN"
                logger.error(f"[{self.nombre}] ⚡ Circuito ABIERTO después de {self.fallos} fallos")
            elif self.estado == "HALF_OPEN":
                self.estado = "OPEN"
                self.ultimo_fallo = time.time()
                logger.error(f"[{self.nombre}] ❌ Falló en HALF-OPEN → volviendo a OPEN")

            return None, tipo_error


cb_mascotas = CircuitBreaker(nombre="backend-mascotas", max_fallos=3, tiempo_espera=30)
cb_usuarios = CircuitBreaker(nombre="servicio-usuarios", max_fallos=3, tiempo_espera=30)
```

### Lógica de recuperación (half-open)
El método `llamar()` revisa el tiempo transcurrido desde el último fallo. Si ya pasaron 30 segundos cambia el estado a `HALF_OPEN` y deja pasar una petición. Si esa petición tiene éxito cierra el circuito, si falla lo vuelve a abrir.

---

## Análisis final

**¿Qué cambió en el comportamiento del sistema?**
Antes el sistema esperaba 5 segundos en cada petición aunque el backend llevara varios minutos caído, acumulando tiempos de espera innecesarios. Ahora después de 3 fallos el circuito se abre y las respuestas son inmediatas, sin hacer ninguna llamada al servicio caído. Cuando el servicio vuelve, el sistema lo detecta solo a través del estado HALF-OPEN y retoma el funcionamiento normal sin intervención manual.

**¿Qué decisiones tomaron en la implementación?**
Decidimos usar circuitos independientes por servicio para que un fallo en mascotas no afecte a usuarios. Definimos 3 fallos como umbral antes de abrir porque es suficiente para detectar una caída real sin ser demasiado sensible a fallos puntuales. Elegimos 30 segundos de espera porque es un tiempo razonable para que un contenedor Docker se recupere. En `/resumen` decidimos devolver respuesta parcial en lugar de fallar completamente, para que el sistema siga siendo útil aunque uno de los servicios no esté disponible.

**¿Qué dificultades encontraron?**
La principal dificultad fue entender que el estado del circuito debe estar en un objeto que viva fuera del endpoint. Si el estado estuviera dentro de la función se reiniciaría en cada petición y el circuito nunca se abriría. También costó decidir cómo manejar `/resumen` cuando uno de los dos servicios falla, porque había que elegir entre devolver error completo o respuesta parcial.