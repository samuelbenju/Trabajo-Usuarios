import os
import socket
import threading
from tkinter import Tk, Label, Button

MAX_FILE_BYTES = 5 * 1024 * 1024   # 5 MB
MIN_FILE_BYTES = 1024             # 1 KB
BLOCK_EXTS = {".exe", ".wat", ".bat", ".bar"}

def _safe_filename(name: str) -> str:
    name = os.path.basename((name or "").strip())
    name = name.replace("\n", "").replace("\r", "")
    return name or "archivo"

def _ext(name: str) -> str:
    return os.path.splitext(name)[1].lower()

class InClientesServidor:
    def __init__(self):
        self.ventana = Tk()
        self.ventana.title("INCLIENTES - Servidor")
        self.ventana.geometry("540x260")

        self.lock = threading.Lock()
        self.clientes = {}            # conn -> nombre
        self.contador_clientes = 1

        self.crearInterfaz()
        self.ventana.mainloop()

    def crearInterfaz(self):
        self.botonIniciar = Button(self.ventana, text="Iniciar Servidor", command=self.iniciarServidor)
        self.botonIniciar.pack(pady=15)

        self.resultadoTxt = Label(self.ventana, text="Servidor detenido", wraplength=520, justify="left")
        self.resultadoTxt.pack(pady=10)

    def set_texto(self, texto: str):
        self.ventana.after(0, lambda: self.resultadoTxt.config(text=texto))

    # ---------- utilidades de envío ----------
    def enviar_linea(self, conn, linea: str) -> bool:
        try:
            conn.sendall((linea + "\n").encode("utf-8"))
            return True
        except:
            return False

    def enviar_paquete_archivo(self, conn, remitente: str, filename: str, data: bytes, sha256hex: str) -> bool:
        try:
            header = f"FILEFROM|{remitente}|{filename}|{len(data)}|{sha256hex}\n".encode("utf-8")
            conn.sendall(header)
            conn.sendall(data)
            return True
        except:
            return False

    def broadcast_linea(self, linea: str, excluir_conn=None):
        with self.lock:
            for conn in list(self.clientes.keys()):
                if conn is excluir_conn:
                    continue
                if not self.enviar_linea(conn, linea):
                    try:
                        conn.close()
                    except:
                        pass
                    self.clientes.pop(conn, None)

    def broadcast_archivo(self, remitente: str, filename: str, data: bytes, sha256hex: str, excluir_conn=None):
        with self.lock:
            for conn in list(self.clientes.keys()):
                if conn is excluir_conn:
                    continue
                if not self.enviar_paquete_archivo(conn, remitente, filename, data, sha256hex):
                    try:
                        conn.close()
                    except:
                        pass
                    self.clientes.pop(conn, None)

    def buscar_conn_por_cliente_num(self, numero: int):
        objetivo = f"Cliente {numero}"
        with self.lock:
            for conn, nombre in self.clientes.items():
                if nombre == objetivo:
                    return conn
        return None

    def listar_clientes(self) -> str:
        with self.lock:
            nombres = list(self.clientes.values())
        return "CLIENTS|" + ",".join(nombres) if nombres else "CLIENTS|"

    # ---------- recepción robusta (líneas + binario) ----------
    def _recv_exact(self, conn, buf: bytearray, n: int) -> bytes:
        out = bytearray()
        if buf:
            take = min(len(buf), n)
            out += buf[:take]
            del buf[:take]
        while len(out) < n:
            chunk = conn.recv(min(4096, n - len(out)))
            if not chunk:
                raise ConnectionError("Conexión cerrada durante recepción")
            out += chunk
        return bytes(out)

    def _recv_line(self, conn, buf: bytearray) -> str:
        while True:
            i = buf.find(b"\n")
            if i != -1:
                line = bytes(buf[:i])
                del buf[:i+1]
                return line.decode("utf-8", errors="replace").strip()
            chunk = conn.recv(4096)
            if not chunk:
                raise ConnectionError("Conexión cerrada")
            buf += chunk

    def manejar_cliente(self, conn, addr):
        nombre_asignado = None
        buf = bytearray()
        try:
            while True:
                linea = self._recv_line(conn, buf)
                if not linea:
                    continue

                if linea.startswith("HELLO|"):
                    with self.lock:
                        nombre_asignado = f"Cliente {self.contador_clientes}"
                        self.contador_clientes += 1
                        self.clientes[conn] = nombre_asignado
                    self.enviar_linea(conn, f"SETNAME|{nombre_asignado}")
                    print(f"[REGISTRO] {nombre_asignado} conectado desde {addr}")
                    self.set_texto(f"Conectado: {nombre_asignado} desde {addr}")
                    self.broadcast_linea(f" {nombre_asignado} se conectó.", excluir_conn=conn)
                    continue

                if linea == "LIST":
                    self.enviar_linea(conn, self.listar_clientes())
                    continue

                if linea.startswith("MSG|"):
                    texto = linea.split("|", 1)[1].strip()
                    remitente = nombre_asignado or str(addr)

                    if texto.lower().startswith("susurrar "):
                        partes = texto.split()
                        destino_num = None
                        msg_priv = None
                        if len(partes) >= 3 and partes[1].isdigit():
                            destino_num = int(partes[1]); msg_priv = " ".join(partes[2:])
                        elif len(partes) >= 4 and partes[1].lower() == "cliente" and partes[2].isdigit():
                            destino_num = int(partes[2]); msg_priv = " ".join(partes[3:])
                        if destino_num is None or not msg_priv:
                            self.enviar_linea(conn, "⚠ Uso: susurrar <numero> <mensaje>  |  Ej: susurrar 2 hola")
                            continue
                        conn_obj = self.buscar_conn_por_cliente_num(destino_num)
                        if conn_obj is None:
                            self.enviar_linea(conn, f" No existe Cliente {destino_num} (o no está conectado).")
                            continue
                        if self.enviar_linea(conn_obj, f"(susurro de {remitente}) {msg_priv}"):
                            self.enviar_linea(conn, f" Susurro enviado a Cliente {destino_num}: {msg_priv}")
                            self.set_texto(f"[SUSURRO] {remitente} -> Cliente {destino_num}: {msg_priv}")
                        else:
                            self.enviar_linea(conn, f" No se pudo enviar a Cliente {destino_num}.")
                        continue

                    print(f"[MENSAJE] {remitente}: {texto}")
                    self.set_texto(f"Mensaje de {remitente}: {texto}")
                    self.broadcast_linea(f"{remitente}: {texto}", excluir_conn=conn)
                    continue

                if linea.startswith("SEND|"):
                    # SEND|ALL|name|size|sha
                    # SEND|CLIENT|N|name|size|sha
                    parts = linea.split("|")
                    remitente = nombre_asignado or str(addr)

                    if len(parts) < 5:
                        self.enviar_linea(conn, " Formato SEND inválido.")
                        continue

                    modo = parts[1].upper().strip()
                    destino_conn = None
                    destino_num = None

                    if modo == "ALL":
                        if len(parts) != 5:
                            self.enviar_linea(conn, " Formato: SEND|ALL|<name>|<size>|<sha256>")
                            continue
                        filename = _safe_filename(parts[2])
                        try:
                            size = int(parts[3])
                        except:
                            self.enviar_linea(conn, " size inválido.")
                            continue
                        sha = (parts[4] or "").strip().lower()

                    elif modo == "CLIENT":
                        if len(parts) != 6:
                            self.enviar_linea(conn, " Formato: SEND|CLIENT|<N>|<name>|<size>|<sha256>")
                            continue
                        try:
                            destino_num = int(parts[2])
                        except:
                            self.enviar_linea(conn, " número inválido.")
                            continue
                        filename = _safe_filename(parts[3])
                        try:
                            size = int(parts[4])
                        except:
                            self.enviar_linea(conn, " size inválido.")
                            continue
                        sha = (parts[5] or "").strip().lower()
                        destino_conn = self.buscar_conn_por_cliente_num(destino_num)
                        if destino_conn is None:
                            self.enviar_linea(conn, f" No existe Cliente {destino_num} (o no está conectado).")
                            continue
                    else:
                        self.enviar_linea(conn, " Modo inválido. Use ALL o CLIENT.")
                        continue

                    # validaciones
                    ext = _ext(filename)
                    if ext in BLOCK_EXTS:
                        self.enviar_linea(conn, f" Extensión bloqueada: {ext}")
                        continue
                    if size < MIN_FILE_BYTES:
                        self.enviar_linea(conn, " Archivo muy pequeño (mínimo 1KB).")
                        continue
                    if size > MAX_FILE_BYTES:
                        self.enviar_linea(conn, " Archivo demasiado grande (máximo 5MB).")
                        continue

                    # listo para recibir bytes
                    self.enviar_linea(conn, "READYFILE")

                    try:
                        data = self._recv_exact(conn, buf, size)
                    except Exception as e:
                        self.enviar_linea(conn, f" Error recibiendo archivo: {e}")
                        continue

                    # hash
                    import hashlib
                    calc = hashlib.sha256(data).hexdigest()
                    if len(sha) == 64 and sha != calc:
                        self.enviar_linea(conn, " Hash SHA256 no coincide. Transferencia rechazada.")
                        continue
                    sha = calc  # usamos el calculado (confiable)

                    if modo == "ALL":
                        self.broadcast_archivo(remitente, filename, data, sha, excluir_conn=None)
                        self.enviar_linea(conn, f" Archivo enviado a TODOS: {filename} ({size} bytes)")
                        self.set_texto(f"[ARCHIVO] {remitente} -> TODOS: {filename} ({size} bytes)")
                    else:
                        ok = self.enviar_paquete_archivo(destino_conn, remitente, filename, data, sha)
                        if ok:
                            self.enviar_linea(conn, f" Archivo enviado a Cliente {destino_num}: {filename} ({size} bytes)")
                            self.set_texto(f"[ARCHIVO] {remitente} -> Cliente {destino_num}: {filename} ({size} bytes)")
                        else:
                            self.enviar_linea(conn, f" No se pudo enviar a Cliente {destino_num}.")
                    continue

                self.enviar_linea(conn, "⚠️ Comando no reconocido.")

        except:
            pass
        finally:
            with self.lock:
                if conn in self.clientes:
                    n = self.clientes.pop(conn)
                    print(f"[DESCONEXIÓN] {n} ({addr})")
                    self.set_texto(f"Desconectado: {n}")
                    self.broadcast_linea(f" {n} se desconectó.", excluir_conn=None)
            try:
                conn.close()
            except:
                pass

    def iniciarServidor(self):
        self.botonIniciar.config(state="disabled")

        def server_thread():
            servidor = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            servidor.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            servidor.bind(("localhost", 5005))
            servidor.listen(10)

            print("[INCLIENTES] Escuchando en localhost:5005 ...")
            self.set_texto("INCLIENTES escuchando en localhost:5005...")

            while True:
                conn, addr = servidor.accept()
                threading.Thread(target=self.manejar_cliente, args=(conn, addr), daemon=True).start()

        threading.Thread(target=server_thread, daemon=True).start()

if __name__ == "__main__":
    InClientesServidor()
