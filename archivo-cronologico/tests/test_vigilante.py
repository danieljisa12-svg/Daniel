import threading
import time

from hj_archivo.watcher import FolderWatcher, is_stable


def test_archivo_estable_y_en_copia(tmp_path):
    p = tmp_path / "a.pdf"
    p.write_bytes(b"%PDF" + b"x" * 100)
    assert is_stable(p, wait=0.2)

    def grow():
        with open(p, "ab") as f:
            for _ in range(5):
                f.write(b"y" * 10)
                f.flush()
                time.sleep(0.05)
    t = threading.Thread(target=grow)
    t.start()
    assert not is_stable(p, wait=0.2)        # todavía se está escribiendo
    t.join()
    (tmp_path / "vacio.pdf").write_bytes(b"")
    assert not is_stable(tmp_path / "vacio.pdf", wait=0.1)


def test_vigilante_avisa_de_nuevos(tmp_path):
    got = []
    w = FolderWatcher(tmp_path, got.append, poll_seconds=0.3, stable_wait=0.2)
    (tmp_path / "antes.pdf").write_bytes(b"%PDF 1")
    w.start()
    try:
        (tmp_path / "nuevo.PDF").write_bytes(b"%PDF 2")
        (tmp_path / "nota.txt").write_text("no")
        (tmp_path / "~temp.pdf").write_bytes(b"x")
        sub = tmp_path / "PROCESADOS"
        sub.mkdir()
        (sub / "viejo.pdf").write_bytes(b"%PDF 3")   # no mira subcarpetas
        deadline = time.time() + 8
        while len(got) < 2 and time.time() < deadline:
            time.sleep(0.1)
    finally:
        w.stop()
    assert sorted(p.name for p in got) == ["antes.pdf", "nuevo.PDF"]


def test_no_repite_avisos_de_archivos_ya_entregados(tmp_path):
    got = []
    w = FolderWatcher(tmp_path, got.append, poll_seconds=0.2, stable_wait=0.1)
    p = tmp_path / "a.pdf"
    p.write_bytes(b"%PDF 1")
    w._scan_folder()
    w.check_pending()
    w._scan_folder()          # revisión periódica: mismo archivo sin cambios
    w.check_pending()
    assert got == [p]
    p.write_bytes(b"%PDF 1 cambiado")   # si se sustituye, sí se avisa otra vez
    w._scan_folder()
    w.check_pending()
    assert got == [p, p]
