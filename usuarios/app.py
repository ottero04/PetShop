from flask import Flask, jsonify

app = Flask(__name__)

usuarios_data = [
    {"id": 1, "nombre": "Juan"},
    {"id": 2, "nombre": "María"}
]

@app.route("/usuarios")
def usuarios():
    return jsonify(usuarios_data)

@app.route("/usuarios/<int:id>")
def usuario_por_id(id):
    usuario = next((u for u in usuarios_data if u["id"] == id), None)
    if usuario is None:
        return jsonify({"error": "Usuario no encontrado"}), 404
    return jsonify(usuario)

if __name__ == "__main__":
    app.run(host='0.0.0.0', port=5000)