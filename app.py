from flask import Flask, render_template, request, session, redirect, url_for, jsonify
from openpyxl import load_workbook
from dotenv import load_dotenv
import pyrebase
import os

load_dotenv()

app = Flask(__name__)
app.config['SEND_FILE_MAX_AGE_DEFAULT'] = 0
app.secret_key = "tewste_secret_key"

# ── Firebase config ──
firebase_config = {
    "apiKey":            os.getenv("FIREBASE_API_KEY"),
    "authDomain":        os.getenv("FIREBASE_AUTH_DOMAIN"),
    "databaseURL":       os.getenv("FIREBASE_DATABASE_URL"),
    "projectId":         os.getenv("FIREBASE_PROJECT_ID"),
    "storageBucket":     os.getenv("FIREBASE_STORAGE_BUCKET"),
    "messagingSenderId": os.getenv("FIREBASE_MESSAGING_SENDER_ID"),
    "appId":             os.getenv("FIREBASE_APP_ID"),
}

firebase = pyrebase.initialize_app(firebase_config)
auth     = firebase.auth()
db       = firebase.database()

# ── Helpers ──
def usuario_logado():
    return session.get("usuario_token") is not None

def formatar_moeda(valor):
    texto = f"R$ {valor:.2f}"
    texto = texto.replace(",", "X")
    texto = texto.replace(".", ",")
    texto = texto.replace("X", ".")
    return texto

# ── Rotas ──

@app.route("/")
def inicio():
    if usuario_logado():
        return redirect(url_for("clientes"))
    return redirect(url_for("login"))


# ── Login ──

@app.route("/login", methods=["GET", "POST"])
def login():
    erro = None
    if request.method == "POST":
        email = request.form.get("email")
        senha = request.form.get("senha")
        try:
            usuario = auth.sign_in_with_email_and_password(email, senha)
            session["usuario_token"]  = usuario["idToken"]
            session["usuario_email"]  = usuario["email"]
            session["usuario_uid"]    = usuario["localId"]
            return redirect(url_for("clientes"))
        except Exception:
            erro = "Email ou senha incorretos."
    return render_template("login.html", erro=erro)


@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("login"))


# ── Clientes ──

@app.route("/clientes", methods=["GET", "POST"])
def clientes():
    if not usuario_logado():
        return redirect(url_for("login"))

    if request.method == "POST":

        # Botão limpar
        if "limpar" in request.form:
            session.pop("tabelas", None)
            return render_template("clientes.html", tabelas=[], soma_valor_total="R$ 0,00", soma_valor_total_numero=0)

        arquivo = request.files.get("arquivo")
        if arquivo is None or arquivo.filename == "":
            return "Selecione um arquivo Excel antes de enviar"

        planilha = load_workbook(arquivo, data_only=True)
        aba = planilha.active

        dados = []
        soma_nova = 0
        for numero_linha, linha in enumerate(aba.iter_rows(values_only=True)):
            nova_linha = []
            for indice, valor in enumerate(linha):
                if numero_linha > 0 and indice == 4 and isinstance(valor, (int, float)):
                    soma_nova += valor
                if numero_linha > 0 and indice in [3, 4] and isinstance(valor, (int, float)):
                    valor = formatar_moeda(valor)
                nova_linha.append(valor)
            dados.append(nova_linha)

        nova_tabela = {
            "nome": arquivo.filename,
            "dados": dados,
            "soma": soma_nova,
            "soma_formatada": formatar_moeda(soma_nova)
        }

        tabelas = session.get("tabelas", [])
        tabelas.append(nova_tabela)
        session["tabelas"] = tabelas

        soma_total = sum(t["soma"] for t in tabelas)
        return render_template("clientes.html", tabelas=tabelas, soma_valor_total=formatar_moeda(soma_total), soma_valor_total_numero=soma_total)

    tabelas = session.get("tabelas", [])
    soma_total = sum(t["soma"] for t in tabelas)
    soma_fmt = formatar_moeda(soma_total) if tabelas else "R$ 0,00"
    return render_template("clientes.html", tabelas=tabelas, soma_valor_total=soma_fmt, soma_valor_total_numero=soma_total)


# ── Salvar sessão no Firebase ──

@app.route("/salvar", methods=["POST"])
def salvar():
    if not usuario_logado():
        return jsonify({"erro": "Não autenticado"}), 401

    dados_json = request.get_json()
    uid   = session["usuario_uid"]
    email = session["usuario_email"]

    # Monta o objeto para salvar
    registro = {
        "usuario":           email,
        "data":              dados_json.get("data"),
        "valor_total":       dados_json.get("valor_total"),
        "multiplicador":     dados_json.get("multiplicador"),
        "valor_target":      dados_json.get("valor_target"),
        "tabelas":           dados_json.get("tabelas"),   # lista com linhas + ticado
    }

    db.child("sessoes").child(uid).push(registro)
    return jsonify({"ok": True})


# ── Histórico ──

@app.route("/historico")
def historico():
    if not usuario_logado():
        return redirect(url_for("login"))

    uid = session["usuario_uid"]
    dados_fb = db.child("sessoes").child(uid).get()

    registros = []
    if dados_fb.each():
        for item in dados_fb.each():
            r = item.val()
            r["id"] = item.key()
            registros.append(r)
        registros.sort(key=lambda x: x.get("data", ""), reverse=True)

    return render_template("historico.html", registros=registros)


# ── Carregar sessão salva ──

@app.route("/historico/<registro_id>")
def ver_registro(registro_id):
    if not usuario_logado():
        return redirect(url_for("login"))

    uid = session["usuario_uid"]
    registro = db.child("sessoes").child(uid).child(registro_id).get().val()

    if not registro:
        return "Registro não encontrado", 404

    return render_template("ver_registro.html", registro=registro)


if __name__ == "__main__":
    app.run(debug=True)
