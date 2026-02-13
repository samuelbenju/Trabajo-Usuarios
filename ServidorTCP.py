import socket
import threading
from tkinter import Tk, Label, Button

class ServidorTCP:
    def __init__(self):
        self.ventana = Tk()
        self.ventana.title("Servidor TCP")
        self.ventana.geometry("420x220")

        self.lock = threading.Lock()
        self.clientes = {}            # conn -> nombre (ej: "Cliente 1")
        self.contador_clientes = 1    # consecutivo

        self.crearInterfaz()
        self.ventana.mainloop()

    def crearInterfaz(self):
        self.botonIniciar = Button(self.ventana, text="Iniciar Servidor", command=self.iniciarServidor)
        self.botonIniciar.pack(pady=15)

        self.resultadoTxt = Label(self.ventana, text="Servidor detenido", wraplength=400, justify="left")
        self.resultadoTxt.pack(pady=10)

    def set_texto(self, texto):
        self.ventana.after(0, lambda: self.resultadoTxt.config(text=texto))

    def broadcast(self, mensaje, excluir_conn=None):
        with self.lock:
            for conn in list(self.clientes.keys()):
                if conn is excluir_conn:
                    continue
                try:
                    conn.sendall((mensaje + "\n").encode("utf-8"))
                except:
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

    def enviar_a(self, conn, mensaje):
        try:
            conn.sendall((mensaje + "\n").encode("utf-8"))
            return True
        except:
            return False

    def manejar_cliente(self, conn, addr):
        nombre_asignado = None
        try:
            buffer = ""
            while True:
                data = conn.recv(1024)
                if not data:
                    break

                buffer += data.decode("utf-8", errors="replace")

                while "\n" in buffer:
                    linea, buffer = buffer.split("\n", 1)
                    linea = linea.strip()
                    if not linea:
                        continue

                    # Registro
                    if linea.startswith("HELLO|"):
                        with self.lock:
                            nombre_asignado = f"Cliente {self.contador_clientes}"
                            self.contador_clientes += 1
                            self.clientes[conn] = nombre_asignado

                        conn.sendall(f"SETNAME|{nombre_asignado}\n".encode("utf-8"))
                        print(f"[REGISTRO] {nombre_asignado} conectado desde {addr}")
                        self.set_texto(f"Conectado: {nombre_asignado} desde {addr}")
                        self.broadcast(f"📢 {nombre_asignado} se conectó.", excluir_conn=conn)
                        continue

                    # Mensaje normal
                    if linea.startswith("MSG|"):
                        texto = linea.split("|", 1)[1].strip()
                        remitente = nombre_asignado or str(addr)

                        # ---------- COMANDO SUSURRAR ----------
                        # Formatos soportados:
                        # 1) susurrar 2 hola
                        # 2) susurrar Cliente 2 hola
                        if texto.lower().startswith("susurrar "):
                            partes = texto.split()
                            # partes[0] = "susurrar"

                            destino_num = None
                            mensaje_priv = None

                            # Caso: susurrar 2 hola...
                            if len(partes) >= 3 and partes[1].isdigit():
                                destino_num = int(partes[1])
                                mensaje_priv = " ".join(partes[2:])

                            # Caso: susurrar Cliente 2 hola...
                            elif len(partes) >= 4 and partes[1].lower() == "cliente" and partes[2].isdigit():
                                destino_num = int(partes[2])
                                mensaje_priv = " ".join(partes[3:])

                            if destino_num is None or not mensaje_priv:
                                # Error de formato: avisar solo al emisor
                                self.enviar_a(conn, "⚠️ Uso: susurrar <numero> <mensaje>  |  Ej: susurrar 2 hola")
                                continue

                            conn_obj = self.buscar_conn_por_cliente_num(destino_num)
                            if conn_obj is None:
                                self.enviar_a(conn, f"❌ No existe Cliente {destino_num} (o no está conectado).")
                                continue

                            # Enviar al destinatario
                            enviado = self.enviar_a(conn_obj, f"🤫 (susurro de {remitente}) {mensaje_priv}")
                            if not enviado:
                                self.enviar_a(conn, f"❌ No se pudo enviar a Cliente {destino_num}.")
                                continue

                            # Confirmación al que susurra
                            self.enviar_a(conn, f"✅ Susurro enviado a Cliente {destino_num}: {mensaje_priv}")

                            # Mostrar en terminal + label del servidor (opcional)
                            print(f"[SUSURRO] {remitente} -> Cliente {destino_num}: {mensaje_priv}")
                            self.set_texto(f"[SUSURRO] {remitente} -> Cliente {destino_num}: {mensaje_priv}")
                            continue
                        # ---------- FIN SUSURRAR ----------

                        # Chat normal a todos los demás
                        print(f"[MENSAJE] {remitente}: {texto}")
                        self.set_texto(f"Mensaje de {remitente}: {texto}")
                        self.broadcast(f"{remitente}: {texto}", excluir_conn=conn)
                        continue

        finally:
            with self.lock:
                if conn in self.clientes:
                    n = self.clientes.pop(conn)
                    print(f"[DESCONEXIÓN] {n} ({addr})")
                    self.set_texto(f"Desconectado: {n}")
                    self.broadcast(f"📢 {n} se desconectó.", excluir_conn=None)
            try:
                conn.close()
            except:
                pass

    def iniciarServidor(self):
        self.botonIniciar.config(state="disabled")

        def server_thread():
            servidor = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            servidor.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            servidor.bind(('localhost', 5005))
            servidor.listen(10)

            print("[SERVIDOR] Escuchando en localhost:5005 ...")
            self.set_texto("Servidor escuchando en localhost:5005...")

            while True:
                conn, addr = servidor.accept()
                threading.Thread(target=self.manejar_cliente, args=(conn, addr), daemon=True).start()

        threading.Thread(target=server_thread, daemon=True).start()


if __name__ == "__main__":
    ServidorTCP()
