"""Copiloto de Jarvis: UN solo chat permanente de Claude Code en esta PC (con la suscripción de Leon).
Recoge lo que Leon dice por las gafas (y la foto de lo que ven) desde el servidor de Jarvis, se lo pasa a Claude
SIEMPRE en el mismo chat (--resume) y devuelve la respuesta para que Jarvis se la lea.
La PC se conecta hacia el servidor: no abre puertos. Solo biblioteca estándar de Python.
Ver el chat completo en la PC:  claude --resume  (sesión guardada en copiloto\\sesion.txt)."""
import base64, json, os, shutil, subprocess, sys, time, urllib.request, urllib.error
from pathlib import Path

AQUI = Path(__file__).resolve().parent
DIR = AQUI / "copiloto"
FOTOS = DIR / "fotos"
SESION = DIR / "sesion.txt"
LOG = DIR / "copiloto.log"
INSTRUCCIONES = (
    "Eres el copiloto personal de Leon. Te habla por voz desde sus gafas Ray-Ban Meta; Jarvis transcribe y te pasa "
    "a veces una foto de lo que él ve (léela con Read). Tu respuesta se la lee Jarvis en voz alta: responde en español, "
    "de usted, en frases habladas, sin markdown, tablas ni listas, y breve (menos de 120 palabras) salvo que pida detalle. "
    "Este es un chat continuo: recuerda todo lo anterior. Puedes buscar en internet. No modifiques archivos de la PC."
)


def log(*a):
    DIR.mkdir(parents=True, exist_ok=True)
    linea = time.strftime("%Y-%m-%d %H:%M:%S ") + " ".join(str(x) for x in a)
    print(linea, flush=True)
    with open(LOG, "a", encoding="utf-8") as f:
        f.write(linea + "\n")


def cfg():
    c = {}
    for l in (AQUI / "config.txt").read_text(encoding="utf-8").splitlines():
        if "=" in l:
            k, v = l.split("=", 1)
            c[k.strip()] = v.strip()
    return c["JARVIS_URL"].rstrip("/"), c["JARVIS_TOKEN"]


def claude_exe():
    p = Path(os.environ.get("USERPROFILE", "")) / ".local" / "bin" / "claude.exe"
    return str(p) if p.exists() else (shutil.which("claude") or "")


def preguntar(texto, foto):
    exe = claude_exe()
    if not exe:
        return "No encuentro Claude Code instalado en la PC."
    prompt = texto if not foto else f"{texto}\n\n[Foto de lo que Leon ve ahora mismo: {foto} — léela con Read]"
    cmd = [exe, "-p", "--output-format", "json", "--allowedTools", "Read WebSearch WebFetch",
           "--add-dir", str(FOTOS), "--append-system-prompt", INSTRUCCIONES]
    sid = SESION.read_text().strip() if SESION.exists() else ""
    if sid:
        cmd += ["--resume", sid]
    else:  # primer mensaje: así el chat aparece en la PC con el nombre "JARVIS Claude"
        prompt = "JARVIS Claude — chat único de Leon por las gafas.\n\n" + prompt
    r = subprocess.run(cmd, input=prompt, capture_output=True, text=True, encoding="utf-8", errors="ignore", timeout=600, cwd=str(DIR),
                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    try:
        d = json.loads(r.stdout.strip().splitlines()[-1])
    except Exception:
        if sid:  # la sesión guardada ya no existe: se empieza una nueva (una sola vez)
            log("sesión no válida, se crea una nueva:", (r.stderr or r.stdout)[-300:])
            SESION.unlink(missing_ok=True)
            return preguntar(texto, foto)
        return "El copiloto tuvo un error: " + (r.stderr or r.stdout or "sin salida")[-200:]
    if d.get("session_id"):
        SESION.write_text(d["session_id"])
    return d.get("result") or "Sin respuesta."


def _captura_ventana():
    """Imagen de la ventana de O-KAM aunque esté tapada por otras (PrintWindow). Devuelve JPEG en base64."""
    import ctypes, io
    from ctypes import wintypes
    from PIL import Image
    u, g = ctypes.windll.user32, ctypes.windll.gdi32
    u.SetProcessDPIAware()
    hwnd = u.FindWindowW(None, "O-KAM")
    if not hwnd:
        enc = []
        CB = ctypes.WINFUNCTYPE(ctypes.c_bool, wintypes.HWND, wintypes.LPARAM)
        def cb(h, _):
            b = ctypes.create_unicode_buffer(256); u.GetWindowTextW(h, b, 256)
            if "O-KAM" in b.value and u.IsWindowVisible(h): enc.append(h)
            return True
        u.EnumWindows(CB(cb), 0)
        hwnd = enc[0] if enc else 0
    if not hwnd:
        raise RuntimeError("La ventana de O-KAM no está abierta en la PC.")
    if u.IsIconic(hwnd):
        u.ShowWindow(hwnd, 4)  # restaurar sin activarla
        time.sleep(1.0)
    r = wintypes.RECT(); u.GetWindowRect(hwnd, ctypes.byref(r))
    w, h = r.right - r.left, r.bottom - r.top
    hdc = u.GetWindowDC(hwnd); mdc = g.CreateCompatibleDC(hdc); bmp = g.CreateCompatibleBitmap(hdc, w, h)
    g.SelectObject(mdc, bmp)
    u.PrintWindow(hwnd, mdc, 2)
    class BIH(ctypes.Structure):
        _fields_ = [("biSize", wintypes.DWORD), ("biWidth", wintypes.LONG), ("biHeight", wintypes.LONG), ("biPlanes", wintypes.WORD),
                    ("biBitCount", wintypes.WORD), ("biCompression", wintypes.DWORD), ("biSizeImage", wintypes.DWORD),
                    ("biXPelsPerMeter", wintypes.LONG), ("biYPelsPerMeter", wintypes.LONG), ("biClrUsed", wintypes.DWORD), ("biClrImportant", wintypes.DWORD)]
    bi = BIH(ctypes.sizeof(BIH), w, -h, 1, 32, 0, 0, 0, 0, 0, 0)
    buf = ctypes.create_string_buffer(w * h * 4)
    g.GetDIBits(mdc, bmp, 0, h, buf, ctypes.byref(bi), 0)
    g.DeleteObject(bmp); g.DeleteDC(mdc); u.ReleaseDC(hwnd, hdc)
    img = Image.frombuffer("RGB", (w, h), buf, "raw", "BGRX", 0, 1)
    img.thumbnail((1600, 1600))
    out = io.BytesIO(); img.save(out, "JPEG", quality=85)
    return base64.b64encode(out.getvalue()).decode()


def _boton_okam(hwnd, texto, frac):
    """Pulsa un botón de O-KAM ("Conectar"/"Desconectar") sin mover el ratón: primero como control de Windows;
    si O-KAM lo dibuja él mismo, con un clic interno en su posición dentro de la ventana."""
    import ctypes
    from ctypes import wintypes
    u = ctypes.windll.user32
    enc = []
    CB = ctypes.WINFUNCTYPE(ctypes.c_bool, wintypes.HWND, wintypes.LPARAM)
    def cb(h, _):
        b = ctypes.create_unicode_buffer(128); u.GetWindowTextW(h, b, 128)
        if b.value.strip().lower() == texto.lower(): enc.append(h)
        return True
    u.EnumChildWindows(hwnd, CB(cb), 0)
    if enc:
        u.PostMessageW(enc[0], 0x00F5, 0, 0)  # BM_CLICK
        return
    r = wintypes.RECT(); u.GetClientRect(hwnd, ctypes.byref(r))
    x, y = int(r.right * frac[0]), int(r.bottom * frac[1])
    lp = (y << 16) | (x & 0xFFFF)
    u.PostMessageW(hwnd, 0x0201, 1, lp); time.sleep(0.05); u.PostMessageW(hwnd, 0x0202, 0, lp)


def _okam():
    import ctypes
    return ctypes.windll.user32.FindWindowW(None, "O-KAM")


def _igual(a, b):
    """True si dos imágenes del video son prácticamente idénticas (imagen congelada: ni el reloj avanza)."""
    from PIL import ImageChops
    w, h = a.size
    caja = (0, int(h * 0.05), int(w * 0.84), int(h * 0.92))  # zona del video (sin el panel de la derecha)
    d = ImageChops.difference(a.crop(caja).convert("L"), b.crop(caja).convert("L"))
    return sum(d.histogram()[12:]) < 50


def captura_camaras():
    """Imagen EN VIVO de las cámaras. Toma dos imágenes con 1.5 s de diferencia: si son iguales, el video de O-KAM
    está congelado → Desconectar y Conectar (como lo hace Leon) y espera a que vuelva el video antes de capturar."""
    import io
    from PIL import Image
    a = Image.open(io.BytesIO(base64.b64decode(_captura_ventana())))
    time.sleep(1.5)
    b64 = _captura_ventana()
    b = Image.open(io.BytesIO(base64.b64decode(b64)))
    if not _igual(a, b):
        return b64
    log("cámaras: imagen congelada, reconectando O-KAM")
    h = _okam()
    _boton_okam(h, "Desconectar", (0.931, 0.866)); time.sleep(1.5)
    _boton_okam(h, "Conectar", (0.880, 0.866))
    previo = b
    for _ in range(12):  # hasta ~12 s esperando a que el video vuelva a moverse
        time.sleep(1.0)
        b64 = _captura_ventana()
        img = Image.open(io.BytesIO(base64.b64decode(b64)))
        if not _igual(previo, img):
            time.sleep(1.0)
            return _captura_ventana()
        previo = img
    raise RuntimeError("El video de O-KAM sigue congelado después de reconectar.")


def vigilante_camaras():
    """Mantiene O-KAM EN VIVO todo el día: cada minuto revisa si el video se congeló y, si es así, lo reconecta
    (Desconectar → Conectar), igual que Leon lo hace a mano."""
    import threading
    def ciclo():
        while True:
            time.sleep(60)
            try:
                if _okam():
                    captura_camaras()
            except Exception as e:
                log("vigilante cámaras:", e)
    threading.Thread(target=ciclo, daemon=True).start()


def main():
    FOTOS.mkdir(parents=True, exist_ok=True)
    vigilante_camaras()
    url, tok = cfg()
    h = {"Authorization": f"Bearer {tok}"}
    log("copiloto activo; esperando mensajes de las gafas")
    while True:
        try:
            req = urllib.request.Request(url + "/copiloto/next", headers=h)
            with urllib.request.urlopen(req, timeout=40) as r:
                if r.status == 204:
                    continue
                m = json.loads(r.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            log("servidor respondió", e.code); time.sleep(10); continue
        except Exception as e:
            log("sin conexión con el servidor:", e); time.sleep(10); continue
        if m.get("tipo") == "camara":
            try:
                img = captura_camaras()
                urllib.request.urlopen(urllib.request.Request(url + "/copiloto/camara", data=json.dumps({"id": m["id"], "imagen": img}).encode(),
                                       method="POST", headers={**h, "Content-Type": "application/json"}), timeout=30)
                log("cámaras: imagen enviada")
            except Exception as e:
                log("cámaras: error", e)
            continue
        foto = None
        if m.get("imagen"):
            foto = FOTOS / f"{time.strftime('%Y%m%d_%H%M%S')}.jpg"
            foto.write_bytes(base64.b64decode(m["imagen"]))
        if not m.get("texto", "").strip():
            continue
        log("Leon:", m.get("texto", "")[:200], "(con foto)" if foto else "")
        t0 = time.time()
        try:
            resp = preguntar(m.get("texto", ""), str(foto) if foto else None)
        except subprocess.TimeoutExpired:
            resp = "El copiloto tardó demasiado en responder."
        log(f"Claude ({time.time() - t0:.0f} s):", resp[:300])
        body = json.dumps({"id": m.get("id"), "texto": resp}).encode("utf-8")
        for _ in range(3):
            try:
                urllib.request.urlopen(urllib.request.Request(url + "/copiloto/reply", data=body, method="POST",
                                                              headers={**h, "Content-Type": "application/json"}), timeout=30)
                break
            except Exception as e:
                log("no pude entregar la respuesta:", e); time.sleep(5)


if __name__ == "__main__":
    main()
