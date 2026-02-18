import os
import socket
import threading
import hashlib
from tkinter import Tk, Label, Entry, Button, StringVar
from tkinter import filedialog, messagebox

MAX_FILE_BYTES = 5 * 1024 * 1024
MIN_FILE_BYTES = 1024
BLOCK_EXTS = {".exe", ".wat", ".bat", ".bar"}

DOWNLOAD_DIR = os.path.join(os.path.dirname(__file__), "INCLIENTES_DESCARGAS")

def _ext(path: str) -> str:
    return os.path.splitext(path)[1].lower()

def _safe_filename(name: str) -> str:
    name = os.path.basename((name or "").strip())
    name = name.replace("\n", "").replace("\r", "")
    return name or "archivo"

class InClientesCliente:
    def __init__(self):
        self.nombre = "Cliente"
        self.sock = None
        self.conectado = False

        # historial simple
        self.historial = []

        # sincronización para READYFILE
        self._ready_event = threading.Event()
        self._ready_ok = False
        self._ready_msg = ""

        # Para evitar dos envíos simultáneos
        self._send_lock = threading.Lock()

        self.ventana = Tk()
        self.ventana.title(self.nombre)
        self.ventana.geometry("600x360")

        self.cajaMensaje = StringVar()
        self.rutaArchivo = StringVar()
        self.destinoCliente = StringVar()

        self.crearInterfaz()
        self.conectar()

        self.ventana.protocol("WM_DELETE_WINDOW", self.cerrar)
        self.ventana.mainloop()

    def crearInterfaz(self):
        self.tituloLbl = Label(self.ventana, text=self.nombre)
        self.tituloLbl.pack(pady=(10, 0))

        Label(self.ventana, text="Mensaje / Comando (ej: list, susurrar 2 hola):").pack()
        Entry(self.ventana, textvariable=self.cajaMensaje, width=78).pack(pady=5)

        Label(self.ventana, text="Ruta de archivo (opcional, puedes pegarla):").pack(pady=(10,0))
        Entry(self.ventana, textvariable=self.rutaArchivo, width=78).pack(pady=4)

        Button(self.ventana, text="Seleccionar archivo...", command=self.seleccionar_archivo).pack(pady=2)

        Label(self.ventana, text="Destino (vacío = TODOS) | número = Cliente N:").pack(pady=(10,0))
        Entry(self.ventana, textvariable=self.destinoCliente, width=10).pack(pady=3)

        # ÚNICO BOTÓN
        Button(self.ventana, text="ENVIAR", command=self.enviar_unico).pack(pady=8)

        self.resultadoTxt = Label(self.ventana, text="Conectando...", wraplength=570, justify="left", anchor="w")
        self.resultadoTxt.pack(pady=10, fill="both")

    def actualizar_historial(self):
        self.resultadoTxt.config(text="\n".join(self.historial[-25:]))

    def agregar_linea(self, linea):
        self.historial.append(linea)
        self.ventana.after(0, self.actualizar_historial)

    def set_nombre(self, nuevo):
        self.nombre = nuevo
        self.ventana.title(self.nombre)
        self.tituloLbl.config(text=self.nombre)

    def seleccionar_archivo(self):
        path = filedialog.askopenfilename()
        if path:
            self.rutaArchivo.set(path)

    def conectar(self):
        try:
            self.sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            self.sock.connect(("localhost", 5005))
            self.conectado = True

            self.sock.sendall(b"HELLO|X\n")
            self.agregar_linea(" Conectado. Esperando nombre del servidor...")

            threading.Thread(target=self.escuchar, daemon=True).start()

        except Exception as e:
            self.agregar_linea(f" No se pudo conectar: {e}")
            self.conectado = False

    # ---- receptor único: líneas + archivos ----
    def _recv_exact(self, buf: bytearray, n: int) -> bytes:
        out = bytearray()
        if buf:
            take = min(len(buf), n)
            out += buf[:take]
            del buf[:take]
        while len(out) < n:
            chunk = self.sock.recv(min(4096, n - len(out)))
            if not chunk:
                raise ConnectionError("Conexión cerrada durante recepción")
            out += chunk
        return bytes(out)

    def _recv_line(self, buf: bytearray) -> str:
        while True:
            i = buf.find(b"\n")
            if i != -1:
                line = bytes(buf[:i])
                del buf[:i+1]
                return line.decode("utf-8", errors="replace").strip()
            chunk = self.sock.recv(4096)
            if not chunk:
                raise ConnectionError("Conexión cerrada")
            buf += chunk

    def escuchar(self):
        buf = bytearray()
        os.makedirs(DOWNLOAD_DIR, exist_ok=True)

        try:
            while self.conectado:
                linea = self._recv_line(buf)
                if not linea:
                    continue

                # ACK para envío de archivo (solo lo usa el emisor)
                if linea == "READYFILE":
                    self._ready_ok = True
                    self._ready_msg = "READYFILE"
                    self._ready_event.set()
                    continue

                # SETNAME
                if linea.startswith("SETNAME|"):
                    nuevo = linea.split("|", 1)[1].strip()
                    self.ventana.after(0, lambda n=nuevo: self.set_nombre(n))
                    self.agregar_linea(f"👤 Tu nombre es: {nuevo}")
                    continue

                # CLIENTS
                if linea.startswith("CLIENTS|"):
                    lista = linea.split("|", 1)[1].strip()
                    self.agregar_linea(" Clientes conectados: " + (lista if lista else "(ninguno)"))
                    continue

                # FILEFROM
                if linea.startswith("FILEFROM|"):
                    parts = linea.split("|")
                    if len(parts) != 5:
                        self.agregar_linea(" FILEFROM malformado.")
                        continue

                    remitente = parts[1].strip()
                    filename = _safe_filename(parts[2])
                    try:
                        size = int(parts[3])
                    except:
                        self.agregar_linea("size inválido en FILEFROM.")
                        continue
                    sha = parts[4].strip().lower()

                    if size < 0 or size > MAX_FILE_BYTES:
                        # descartamos bytes para no desincronizar
                        try:
                            _ = self._recv_exact(buf, size)
                        except:
                            pass
                        self.agregar_linea("️ Archivo rechazado por tamaño.")
                        continue

                    data = self._recv_exact(buf, size)

                    calc = hashlib.sha256(data).hexdigest()
                    if len(sha) == 64 and sha != calc:
                        self.agregar_linea(f" Archivo corrupto (SHA256 no coincide) desde {remitente}.")
                        continue

                    # Guardar sin sobreescribir
                    base_path = os.path.join(DOWNLOAD_DIR, filename)
                    root, ext = os.path.splitext(base_path)
                    final_path = base_path
                    k = 1
                    while os.path.exists(final_path):
                        final_path = f"{root}({k}){ext}"
                        k += 1

                    with open(final_path, "wb") as f:
                        f.write(data)

                    self.agregar_linea(f" Archivo recibido de {remitente}: {os.path.basename(final_path)} ({size} bytes)")
                    self.agregar_linea(f" Guardado en: {final_path}")
                    continue

                # Mensajes/avisos del servidor (incluye confirmaciones)
                self.agregar_linea(linea)

        except:
            pass
        finally:
            self.conectado = False
            self.agregar_linea("🔌 Desconectado del servidor.")

    # ---- validaciones archivo ----
    def _validar_archivo(self, path: str):
        if not path or not os.path.isfile(path):
            return False, "Ruta inválida o archivo no existe."
        ext = _ext(path)
        if ext in BLOCK_EXTS:
            return False, f"Extensión bloqueada: {ext}"
        size = os.path.getsize(path)
        if size < MIN_FILE_BYTES:
            return False, "Archivo muy pequeño (mínimo 1KB)."
        if size > MAX_FILE_BYTES:
            return False, "Archivo demasiado grande (máximo 5MB)."
        return True, ""

    # ---- ÚNICO BOTÓN ----
    def enviar_unico(self):
        if not self.conectado:
            self.agregar_linea(" No estás conectado.")
            return

        # Si hay ruta de archivo -> enviar archivo (en hilo)
        path = self.rutaArchivo.get().strip()
        if path:
            threading.Thread(target=self._enviar_archivo_worker, args=(path,), daemon=True).start()
            return

        # Si no hay archivo -> enviar mensaje/comando
        mensaje = self.cajaMensaje.get().strip()
        if not mensaje:
            self.agregar_linea("️ Nada que enviar (mensaje vacío y sin archivo).")
            return

        try:
            if mensaje.lower() == "list":
                self.sock.sendall(b"LIST\n")
                self.agregar_linea(" (solicitando lista de clientes...)")
            else:
                self.sock.sendall(f"MSG|{mensaje}\n".encode("utf-8"))
                self.agregar_linea(f"Yo: {mensaje}")
            self.cajaMensaje.set("")
        except Exception as e:
            self.agregar_linea(f" Error enviando: {e}")

    def _enviar_archivo_worker(self, path: str):
        # Este worker NO hace recv() -> no bloquea UI y no compite con escuchar()
        with self._send_lock:
            ok, msg = self._validar_archivo(path)
            if not ok:
                self.ventana.after(0, lambda: messagebox.showerror("Archivo inválido", msg))
                return

            filename = _safe_filename(path)
            size = os.path.getsize(path)

            try:
                with open(path, "rb") as f:
                    data = f.read()
            except Exception as e:
                self.ventana.after(0, lambda: messagebox.showerror("Error", f"No se pudo leer el archivo: {e}"))
                return

            sha = hashlib.sha256(data).hexdigest()

            # determinar destino
            dest_raw = self.destinoCliente.get().strip()
            if dest_raw == "":
                header = f"SEND|ALL|{filename}|{size}|{sha}\n".encode("utf-8")
                destino_info = "TODOS"
            else:
                if not dest_raw.isdigit():
                    self.ventana.after(0, lambda: messagebox.showerror("Destino inválido", "Destino debe ser un número o vacío."))
                    return
                n = int(dest_raw)
                header = f"SEND|CLIENT|{n}|{filename}|{size}|{sha}\n".encode("utf-8")
                destino_info = f"Cliente {n}"

            try:
                # preparar espera de READYFILE
                self._ready_event.clear()
                self._ready_ok = False
                self._ready_msg = ""

                # enviar cabecera
                self.sock.sendall(header)

                # esperar READYFILE (lo leerá el hilo escuchar y activará el event)
                if not self._ready_event.wait(timeout=8.0):
                    self.agregar_linea(" El servidor no respondió READYFILE (timeout).")
                    return
                if not self._ready_ok:
                    self.agregar_linea(f" El servidor rechazó el archivo: {self._ready_msg}")
                    return

                # enviar bytes
                self.sock.sendall(data)

                self.agregar_linea(f" Archivo enviado a {destino_info}: {filename} ({size} bytes)")
                # limpiar ruta para que el botón vuelva a enviar mensajes si quieres
                self.ventana.after(0, lambda: self.rutaArchivo.set(""))

            except Exception as e:
                self.agregar_linea(f" Error enviando archivo: {e}")

    def cerrar(self):
        self.conectado = False
        try:
            if self.sock:
                self.sock.close()
        except:
            pass
        self.ventana.destroy()

if __name__ == "__main__":
    InClientesCliente()
