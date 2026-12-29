from datetime import date

import pytest

from hj_archivo import settings as st
from hj_archivo.archive import ArchiveError, archive_original
from hj_archivo.reader import sha256_file


@pytest.fixture
def equipo(tmp_path, monkeypatch):
    desk = tmp_path / "Escritorio"
    desk.mkdir()
    monkeypatch.setattr(st, "desktop_dir", lambda: desk)
    monkeypatch.setattr(st, "local_data_dir", lambda: tmp_path / "AppData")
    defaults = tmp_path / "instalacion.yaml"
    defaults.write_text(
        f"carpeta_escaner: '{tmp_path / 'ESCANER'}'\n"
        "archivo_cronologico: {carpeta: '{ESCRITORIO}', nombre: HNOS2026, extensiones: [.ods, .xlsx]}\n"
        f"carpeta_procesados: '{tmp_path / 'ESCANER' / 'PROCESADOS'}'\n"
        "carpeta_datos: '{DATOS_LOCALES}/HJArchivo'\n", encoding="utf-8")
    return tmp_path, desk, defaults


def test_valores_de_la_empresa():
    s = st.load_settings(user_path=st.Path("/no/existe.yaml"))
    assert str(s.carpeta_escaner).replace("\\", "/").endswith("ESCANER/PROCESADOS")
    assert s.usuarios == 1 and s.escritura_real_activada is False and s.ia_externa_activada is False


def test_encuentra_hnos2026_en_el_escritorio(equipo):
    tmp, desk, defaults = equipo
    (desk / "HNOS2026.ods").write_bytes(b"x")
    (desk / ".~lock.HNOS2026.ods#").write_text("bloqueo")        # no se confunde con el archivo
    s = st.load_settings(defaults, tmp / "ajustes.yaml")
    assert s.archivo_cronologico == desk / "HNOS2026.ods" and not s.avisos


def test_avisa_si_falta_o_hay_dos(equipo):
    tmp, desk, defaults = equipo
    s = st.load_settings(defaults, tmp / "ajustes.yaml")
    assert s.archivo_cronologico is None and "No se encuentra HNOS2026" in s.avisos[0]
    (desk / "HNOS2026.ods").write_bytes(b"x")
    (desk / "hnos2026.XLSX").write_bytes(b"y")
    s = st.load_settings(defaults, tmp / "ajustes.yaml")
    assert s.archivo_cronologico is None and "más de un" in s.avisos[0]


def test_comprobacion_crea_carpetas(equipo):
    tmp, desk, defaults = equipo
    (tmp / "ESCANER").mkdir()
    (desk / "HNOS2026.ods").write_bytes(b"x")
    s = st.load_settings(defaults, tmp / "ajustes.yaml")
    problems, info = st.check_installation(s, create=True)
    assert not problems, problems
    assert s.carpeta_procesados.is_dir() and s.carpeta_datos.is_dir()


def test_ajustes_del_usuario_prevalecen(equipo):
    tmp, desk, defaults = equipo
    other = tmp / "otro.ods"
    other.write_bytes(b"x")
    st.save_user_settings({"archivo_cronologico": other}, tmp / "ajustes.yaml")
    s = st.load_settings(defaults, tmp / "ajustes.yaml")
    assert s.archivo_cronologico == other


def test_archivar_original(tmp_path):
    scan = tmp_path / "ESCANER"
    scan.mkdir()
    pdf = scan / "DI.pdf"
    pdf.write_bytes(b"%PDF-1.4 contenido")
    h = sha256_file(pdf)
    dest = archive_original(pdf, scan / "PROCESADOS", date(2026, 10, 19), expected_sha=h)
    assert dest == scan / "PROCESADOS" / "2026" / "10" / "DI.pdf"
    assert sha256_file(dest) == h and not pdf.exists()
    # Otro escaneo distinto con el mismo nombre: no se sobrescribe.
    pdf.write_bytes(b"%PDF-1.4 otro")
    dest2 = archive_original(pdf, scan / "PROCESADOS", date(2026, 10, 19))
    assert dest2.name == "DI_2.pdf" and sha256_file(dest) == h


def test_archivar_no_mueve_si_cambio_o_ya_existe(tmp_path):
    pdf = tmp_path / "DI.pdf"
    pdf.write_bytes(b"a")
    with pytest.raises(ArchiveError, match="cambiado"):
        archive_original(pdf, tmp_path / "P", expected_sha="0" * 64)
    assert pdf.exists()
    archive_original(pdf, tmp_path / "P", date(2026, 1, 1))
    pdf.write_bytes(b"a")                                          # mismo contenido otra vez
    with pytest.raises(ArchiveError, match="idéntica"):
        archive_original(pdf, tmp_path / "P", date(2026, 1, 1))
    assert pdf.exists()


def test_ajustes_parciales_conservan_el_resto(tmp_path):
    from hj_archivo.settings import load_settings
    desk = tmp_path / "Escritorio"
    desk.mkdir()
    (desk / "HNOS2026.xlsx").write_bytes(b"x")
    u = tmp_path / "ajustes.yaml"
    u.write_text(f"archivo_cronologico: {{carpeta: '{desk}'}}\n", encoding="utf-8")
    s = load_settings(user_path=u)
    assert s.archivo_cronologico == desk / "HNOS2026.xlsx" and not s.avisos
