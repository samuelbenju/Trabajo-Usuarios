import socket
import threading
from tkinter import Tk, Label, Entry, Button, StringVar

class ClienteTCP:
    def __init__(self):
        self.nombre = "Cliente"  # temporal, el servidor lo asigna
        self.sock = None
        self.conectado = False
        self.historial = []

        self.ventana = Tk()
        self.ventana.title(self.nombre)
        self.ventana.geometry("420x260")

        self.cajaMensaje = StringVar()
        self.crearInterfaz()

        self.conectar()

        self.ventana.protocol("WM_DELETE_WINDOW", self.cerrar)
        self.ventana.mainloop()

    def crearInterfaz(self):
        self.tituloLbl = Label(self.ventana, text=self.nombre)
        self.tituloLbl.pack(pady=(10, 0))

        Label(self.ventana, text="Mensaje: ").pack()
        Entry(self.ventana, textvariable=self.cajaMensaje, width=45).pack(pady=5)

        Button(self.ventana, text="Enviar", command=self.enviar).pack(pady=10)

        self.resultadoTxt = Label(self.ventana, text="Conectando...", wraplength=390, justify="left", anchor="w")
        self.resultadoTxt.pack(pady=10, fill="x")

    def actualizar_historial(self):
        self.resultadoTxt.config(text="\n".join(self.historial[-20:]))

    def agregar_linea(self, linea):
        self.historial.append(linea)
        self.ventana.after(0, self.actualizar_historial)

    def set_nombre(self, nuevo):
        self.nombre = nuevo
        self.ventana.title(self.nombre)
        self.tituloLbl.config(text=self.nombre)

    def conectar(self):
        try:
            self.sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            self.sock.connect(('localhost', 5005))
            self.conectado = True

            # Se presenta (el servidor ignora el nombre y asigna uno propio)
            self.sock.sendall("HELLO|X\n".encode("utf-8"))

            self.agregar_linea(" Conectado. Esperando nombre del servidor...")

            threading.Thread(target=self.escuchar, daemon=True).start()

        except Exception as e:
            self.agregar_linea(f" No se pudo conectar: {e}")
            self.conectado = False

    def escuchar(self):
        buffer = ""
        try:
            while self.conectado:
                data = self.sock.recv(1024)
                if not data:
                    break

                buffer += data.decode("utf-8", errors="replace")
                while "\n" in buffer:
                    linea, buffer = buffer.split("\n", 1)
                    linea = linea.strip()
                    if not linea:
                        continue

                    # El servidor asigna el nombre con SETNAME|Cliente N
                    if linea.startswith("SETNAME|"):
                        nuevo = linea.split("|", 1)[1].strip()
                        self.ventana.after(0, lambda n=nuevo: self.set_nombre(n))
                        self.agregar_linea(f" Tu nombre es: {nuevo}")
                        continue

                    # Mensajes del chat
                    self.agregar_linea(f" {linea}")

        finally:
            self.conectado = False
            self.agregar_linea(" Desconectado del servidor.")

    def enviar(self):
        if not self.conectado:
            self.agregar_linea(" No estás conectado.")
            return

        mensaje = self.cajaMensaje.get().strip()
        if not mensaje:
            self.agregar_linea("Mensaje vacío.")
            return

        try:
            self.sock.sendall(f"MSG|{mensaje}\n".encode("utf-8"))
            self.agregar_linea(f" Yo: {mensaje}")
            self.cajaMensaje.set("")
        except Exception as e:
            self.agregar_linea(f" Error enviando: {e}")

    def cerrar(self):
        self.conectado = False
        try:
            if self.sock:
                self.sock.close()
        except:
            pass
        self.ventana.destroy()

if __name__ == "__main__":
    ClienteTCP()
