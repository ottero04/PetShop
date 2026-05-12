from flask import Flask, request, jsonify
import mysql.connector
import os
import requests

app = Flask(__name__)

def get_connection():
    return mysql.connector.connect(
        host=os.getenv('DB_HOST'),
        user=os.getenv('DB_USER'),
        password=os.getenv('DB_PASSWORD'),
        database=os.getenv('DB_NAME')
    )

@app.route("/")
def home():
    return "API FUNCIONANDO"

@app.route("/mascotas", methods=["POST"])
def crear_mascota():
    data = request.json
    connection = get_connection()
    cursor = connection.cursor()
    cursor.execute(
        "INSERT INTO mascotas (nombre, tipo, usuario_id) VALUES (%s, %s, %s)",
        (data['nombre'], data['tipo'], data.get('usuario_id'))
    )
    connection.commit()
    cursor.close()
    return {"mensaje": "Mascota creada"}

@app.route("/mascotas", methods=["GET"])
def listar_mascotas():
    connection = get_connection()
    cursor = connection.cursor(dictionary=True)
    cursor.execute("SELECT * FROM mascotas")
    mascotas = cursor.fetchall()
    cursor.close()
    return jsonify(mascotas)

@app.route("/mascotas/<int:id>", methods=["GET"])
def obtener_mascota(id):
    connection = get_connection()
    cursor = connection.cursor(dictionary=True)
    cursor.execute("SELECT * FROM mascotas WHERE id = %s", (id,))
    mascota = cursor.fetchone()
    cursor.close()

    if mascota is None:
        return jsonify({"error": "No encontrada"}), 404

    usuario = None
    if mascota.get("usuario_id"):
        try:
            resp = requests.get(
                f"http://usuarios:5000/usuarios/{mascota['usuario_id']}",
                timeout=5
            )
            if resp.status_code == 200:
                usuario = resp.json()
        except requests.exceptions.ConnectionError:
            usuario = {"error": "Servicio usuarios no disponible"}

    return jsonify({
        "mascota": mascota,
        "dueno": usuario
    })

@app.route("/relacion")
def relacion():
    usuarios = requests.get("http://usuarios:5000/usuarios").json()
    connection = get_connection()
    cursor = connection.cursor()
    cursor.execute("SELECT nombre FROM mascotas")
    mascotas = cursor.fetchall()
    connection.close()
    nombre_usuario = usuarios[0]["nombre"] if usuarios else "Desconocido"
    nombre_mascota = mascotas[0][0] if mascotas else "Sin mascotas"
    return jsonify({"usuario": nombre_usuario, "mascota": nombre_mascota})

if __name__ == "__main__":
    app.run(host='0.0.0.0', port=5000)