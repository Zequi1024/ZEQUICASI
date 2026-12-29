"""
Servidor local para la mesa de Blackjack Zequicasi.

Uso:
    pip install flask
    python server.py

Sirve index.html en http://<tu-ip-local>:5000 y guarda el estado de
cada mesa (por código de sesión) en sessions.json, reemplazando la
API window.storage que solo existe dentro de Claude.

CONTROL DE VERSIONES (evita que dos celulares se pisen)
---------------------------------------------------------
Cada mesa guardada tiene un número de "version". Cuando un cliente
(dealer o jugador) quiere guardar, manda la version que tenía cuando
leyó el estado por última vez (expectedVersion). Si alguien más ya
guardó una version más nueva mientras tanto, el servidor RECHAZA el
guardado con 409 Conflict en vez de sobreescribir silenciosamente lo
que el otro dispositivo acababa de escribir (por ejemplo, dos
jugadores apostando en el mismo segundo). El cliente entonces vuelve
a leer el estado más reciente y, si hace falta, reintenta su acción.

JUGAR A LA DISTANCIA CON NGROK
-------------------------------
Sí se puede. Este servidor es un Flask normal por HTTP, así que ngrok
lo expone sin ningún cambio de código:

    1. Corre este servidor:      python server.py
    2. En otra terminal:         ngrok http 5000
    3. Ngrok te da una URL pública tipo https://xxxx.ngrok-free.app
    4. Comparte esa URL con tus jugadores (ellos eligen "Soy Jugador"),
       tú (el dealer, o nadie si usas la mesa automática) la abren
       también.
    5. Todos deben estar conectados mientras la sesión de ngrok esté
       activa; si la reinicias, la URL cambia y hay que compartirla
       de nuevo (con un plan gratuito de ngrok, la URL es distinta
       cada vez que la corres).
"""
from flask import Flask, jsonify, request, send_from_directory
import os, json, threading, time

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DATA_FILE = os.path.join(BASE_DIR, 'sessions.json')
lock = threading.Lock()

# Mesas sin actividad por más de esto se purgan al arrancar el servidor,
# para que sessions.json no crezca para siempre.
MAX_SESSION_AGE_SECONDS = 24 * 60 * 60  # 24 horas

# Solo se publica la carpeta assets: server.py y sessions.json quedan privados.
app = Flask(__name__, static_folder=os.path.join(BASE_DIR, 'assets'), static_url_path='/assets')


def load_all():
    if not os.path.exists(DATA_FILE):
        return {}
    try:
        with open(DATA_FILE, 'r', encoding='utf-8') as f:
            return json.load(f)
    except (json.JSONDecodeError, OSError):
        return {}


def save_all(data):
    tmp_path = DATA_FILE + '.tmp'
    with open(tmp_path, 'w', encoding='utf-8') as f:
        json.dump(data, f, ensure_ascii=False)
    os.replace(tmp_path, DATA_FILE)  # escritura atómica: nunca deja el archivo a medias


def purge_stale_sessions(data):
    cutoff = time.time() - MAX_SESSION_AGE_SECONDS
    stale = [code for code, entry in data.items()
             if isinstance(entry, dict) and entry.get('updatedAt', time.time()) < cutoff]
    for code in stale:
        del data[code]
    return len(stale)


# Limpieza al arrancar (también cuando arranca con gunicorn)
with lock:
    _data = load_all()
    removed = purge_stale_sessions(_data)
    if removed:
        save_all(_data)


@app.route('/')
def index():
    return send_from_directory(BASE_DIR, 'index.html')


@app.route('/api/state/<code>', methods=['GET'])
def get_state(code):
    with lock:
        data = load_all()
    entry = data.get(code)
    if entry is None:
        return jsonify(None), 404
    return jsonify({'version': entry.get('version', 1), 'state': entry.get('state')})


@app.route('/api/state/<code>', methods=['POST'])
def set_state(code):
    payload = request.get_json(force=True, silent=True)
    if payload is None or 'state' not in payload:
        return jsonify({'error': 'JSON inválido'}), 400
    expected_version = payload.get('expectedVersion')
    new_state = payload['state']

    with lock:
        data = load_all()
        entry = data.get(code)
        current_version = entry.get('version', 1) if entry else 0

        # Si el cliente sabe en qué version estaba, verificamos que nadie
        # más haya guardado una version más nueva mientras tanto.
        if entry is not None and expected_version is not None and expected_version != current_version:
            return jsonify({
                'error': 'conflict',
                'version': current_version,
                'state': entry.get('state'),
            }), 409

        new_version = current_version + 1
        data[code] = {'version': new_version, 'state': new_state, 'updatedAt': time.time()}
        save_all(data)

    return jsonify({'ok': True, 'version': new_version})


if __name__ == '__main__':
    print('\n== Zequicasi · Blackjack: servidor local ==')
    if removed:
        print(f'Se limpiaron {removed} mesa(s) sin actividad por más de 24h.')
    print('Abre http://localhost:5000 en esta laptop para probar.')
    print('Para jugar en la misma red usa la IP local de esta laptop.')
    print('Para jugar a la distancia: corre "ngrok http 5000" en otra')
    print('terminal y comparte la URL https que te dé ngrok.\n')
    app.run(host='0.0.0.0', port=int(os.environ.get('PORT', 5000)), debug=False)