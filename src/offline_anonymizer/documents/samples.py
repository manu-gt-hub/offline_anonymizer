"""Generate sample HR documents with fictitious personal data in data/input/.

PDF:
- data/input/acuerdo_laboral.pdf          (employment agreement)
- data/input/contrato_trabajo_indefinido.pdf   (permanent employment contract)
- data/input/nomina_octubre_2026.pdf      (payslip from another employer, table layout)
Excel:
- data/input/plantilla_empleados.xlsx     (employee master data + payroll sheet)
- data/input/registro_incidencias.xlsx    (HR incident log with free-text notes)
- data/input/proveedores.xlsx             (suppliers: company names, contacts, addresses)
CSV / text:
- data/input/fichajes.csv                 (time clock export with unhelpful headers)
- data/input/nota_interna.txt             (free-text internal memo)
- data/input/certificado_empresa.txt      (company certificate: trades, organisations, addresses)

Addresses, company names and professional categories are written in many
different formats on purpose (comma before the number, "s/n", staircase and
floor, legal form with or without dots, lower-case trades...).

The document text is in Spanish because they are Spanish HR documents.

Usage:
    offline-anonymizer generate                    # -> data/input/
    offline-anonymizer generate -o other/
"""
import argparse
import csv
import datetime as dt
from pathlib import Path

from openpyxl import Workbook
from openpyxl.comments import Comment
from openpyxl.styles import Font, PatternFill
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_JUSTIFY
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import cm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

INPUT_DIR = Path.cwd() / "data" / "input"

# ---------------------------------------------------------------------------
# Fictitious data
# ---------------------------------------------------------------------------
COMPANY = {
    "name": "Soluciones Digitales Iberia S.L.",
    "cif": "B87654321",
    "address": "Calle de Alcalá 145, 4º A",
    "postal_code": "28009",
    "city": "Madrid",
    "ccc": "28/1234567/89",
    "representative": "Javier Ortega Ruiz",
    "representative_id": "50123456K",
    "position": "Director de Recursos Humanos",
    "email": "rrhh@example.com",
    "phone": "+34 912 345 678",
    "web": "www.example.com",
}

EMPLOYEE_F = {
    "name": "Laura Martínez Gómez",
    "id": "12345678Z",
    "birth_date": "14/03/1991",
    "nss": "28/12345678/90",
    "address": "Avenida de la Constitución 22, 2º B",
    "postal_code": "41004",
    "city": "Sevilla",
    "phone": "654 321 987",
    "email": "laura.martinez91@example.com",
    "age": "35",
    "marital_status": "soltera",
    "iban": "ES91 2100 0418 4502 0005 1332",
}

EMPLOYEE_M = {
    "name": "Carlos Fernández López",
    "id": "87654321A",
    "birth_date": "02/11/1985",
    "nss": "46/87654321/12",
    "address": "Calle Colón 8, 1º C",
    "postal_code": "46004",
    "city": "Valencia",
    "phone": "678 901 234",
    "email": "cfernandez@example.com",
    "nationality": "española",
    "car_plate": "4821 KLM",
    "iban": "ES76 0049 1500 0512 3456 7892",
}

WORKERS_REP = {
    "name": "Ahmed Benali Haddad",
    "nie": "Y2345678W",
    "phone": "699 12 34 56",
}

# ---------------------------------------------------------------------------
# Styles
# ---------------------------------------------------------------------------
_base = getSampleStyleSheet()
TITLE = ParagraphStyle("Title", parent=_base["Title"], fontName="Helvetica-Bold",
                       fontSize=15, spaceAfter=14)
HEADING = ParagraphStyle("Heading", parent=_base["Heading2"], fontName="Helvetica-Bold",
                         fontSize=11.5, spaceBefore=10, spaceAfter=6)
BODY = ParagraphStyle("Body", parent=_base["BodyText"], fontName="Helvetica",
                      fontSize=10, leading=14, alignment=TA_JUSTIFY, spaceAfter=6)
CENTERED = ParagraphStyle("Centered", parent=BODY, alignment=TA_CENTER)


def _p(text, style=BODY):
    return Paragraph(text, style)


def _signatures(company_signer, employee):
    """Two-column signature block: company on the left, employee on the right.
    `employee` is a tuple (column heading, full name)."""
    table = Table(
        [[_p("<b>Por la empresa</b>", CENTERED), _p(f"<b>{employee[0]}</b>", CENTERED)],
         [Spacer(1, 1.6 * cm), Spacer(1, 1.6 * cm)],
         [_p(f"Fdo.: {company_signer}", CENTERED), _p(f"Fdo.: {employee[1]}", CENTERED)]],
        colWidths=[8 * cm, 8 * cm],
    )
    table.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP")]))
    return table


def _build(path, title, flowables):
    # Metadata deliberately filled with personal data so the anonymizer's
    # metadata removal can be tested.
    doc = SimpleDocTemplate(str(path), pagesize=A4, title=title,
                            author=COMPANY["representative"],
                            subject=f"{title} - {COMPANY['name']}",
                            keywords=f"{EMPLOYEE_F['name']}, {EMPLOYEE_M['name']}",
                            creator="RRHH Soluciones Digitales Iberia",
                            leftMargin=2.5 * cm, rightMargin=2.5 * cm,
                            topMargin=2.2 * cm, bottomMargin=2.2 * cm)
    doc.build(flowables)
    print(f"Generated: {path}")


# ---------------------------------------------------------------------------
# Contract 1: employment agreement (modification of working conditions)
# ---------------------------------------------------------------------------
def employment_agreement():
    c, e, r = COMPANY, EMPLOYEE_F, WORKERS_REP
    f = [
        _p("ACUERDO LABORAL DE MODIFICACIÓN DE CONDICIONES DE TRABAJO", TITLE),
        _p(f"En {c['city']}, a 3 de noviembre de 2026."),
        _p("REUNIDOS", HEADING),
        _p(f"De una parte, D. {c['representative']}, con DNI {c['representative_id']}, en calidad de "
           f"{c['position']} y en nombre y representación de la mercantil {c['name']}, con CIF "
           f"{c['cif']}, domicilio social en {c['address']}, {c['postal_code']} {c['city']}, y Código "
           f"de Cuenta de Cotización {c['ccc']} (en adelante, «la Empresa»)."),
        _p(f"De otra parte, Dña. {e['name']}, de {e['age']} años de edad, estado civil "
           f"{e['marital_status']}, con DNI {e['id']}, fecha de "
           f"nacimiento {e['birth_date']}, número de afiliación a la Seguridad Social {e['nss']}, "
           f"con domicilio en {e['address']}, {e['postal_code']} {e['city']}, teléfono {e['phone']} "
           f"y correo electrónico {e['email']} (en adelante, «la Trabajadora»)."),
        _p(f"Con la asistencia de D. {r['name']}, con NIE {r['nie']} y teléfono {r['phone']}, "
           "en calidad de Delegado de Personal."),
        _p("Ambas partes se reconocen mutuamente la capacidad legal necesaria para suscribir el "
           "presente acuerdo y, a tal efecto,"),
        _p("EXPONEN", HEADING),
        _p("I. Que la Trabajadora presta servicios para la Empresa desde el 1 de febrero de 2022, "
           "con la categoría profesional de Analista de Datos, grupo profesional 2, en virtud de "
           "contrato de trabajo de duración indefinida."),
        _p("II. Que, a solicitud de la Trabajadora y por convenir a ambas partes, se acuerda "
           "modificar determinadas condiciones de la relación laboral, al amparo del artículo 41 "
           "del Estatuto de los Trabajadores y del artículo 34.8 relativo a la adaptación de la "
           "jornada para la conciliación de la vida personal, familiar y laboral."),
        _p("ACUERDAN", HEADING),
        _p("<b>PRIMERA. Jornada.</b> A partir del 1 de diciembre de 2026 la jornada de trabajo será "
           "de 35 horas semanales, distribuidas de lunes a viernes en horario de 8:00 a 15:00 "
           "horas, con una pausa de 20 minutos computable como tiempo de trabajo efectivo."),
        _p("<b>SEGUNDA. Teletrabajo.</b> La Trabajadora podrá prestar servicios a distancia dos "
           "días por semana, conforme a la Ley 10/2021, de 9 de julio, de trabajo a distancia. "
           "La Empresa facilitará los medios informáticos necesarios y abonará una compensación "
           "de 40 euros mensuales en concepto de gastos. Los gastos de conexión corren a cargo "
           "del empleado y la Empresa adaptará su puesto de trabajo a sus necesidades."),
        _p("<b>TERCERA. Retribución.</b> El salario bruto anual pasará a ser de 34.500 euros, "
           "distribuidos en 14 pagas, que se abonarán mediante transferencia bancaria a la cuenta "
           f"con IBAN {e['iban']}, titularidad de la Trabajadora."),
        _p("<b>TERCERA BIS. Comunicaciones.</b> La Sra. Martínez podrá consultar sus nóminas en "
           f"{c['web']}/empleados con sus credenciales personales."),
        _p("<b>TERCERA TER. Supervisión.</b> El seguimiento del teletrabajo lo realizará Marta "
           "Ruiz Navarro, con el apoyo de J. Ortega, y las incidencias se comunicarán a Pedro "
           "Sánchez."),
        _p("<b>CUARTA. Vigencia.</b> El presente acuerdo tendrá una duración de doce meses, "
           "prorrogable tácitamente por periodos anuales salvo denuncia de cualquiera de las "
           "partes con un preaviso mínimo de treinta días."),
        _p("<b>QUINTA. Protección de datos.</b> Los datos personales de la Trabajadora serán "
           "tratados por la Empresa conforme al Reglamento (UE) 2016/679 y la Ley Orgánica "
           "3/2018. Para ejercer sus derechos podrá dirigirse a "
           f"{c['email']} o al teléfono {c['phone']}."),
        _p("<b>SEXTA. Condiciones no modificadas.</b> En lo no previsto en el presente acuerdo se "
           "mantienen íntegramente las condiciones del contrato de trabajo vigente y del Convenio "
           "Colectivo de empresas de consultoría y estudios de mercado."),
        _p("Y en prueba de conformidad, ambas partes firman el presente documento por duplicado "
           "y a un solo efecto en el lugar y fecha indicados en el encabezamiento."),
        Spacer(1, 0.6 * cm),
        _signatures(c["representative"], ("La Trabajadora", e["name"])),
    ]
    _build(INPUT_DIR / "acuerdo_laboral.pdf", "Acuerdo laboral", f)


# ---------------------------------------------------------------------------
# Contract 2: permanent employment contract
# ---------------------------------------------------------------------------
def permanent_contract():
    c, e = COMPANY, EMPLOYEE_M
    f = [
        _p("CONTRATO DE TRABAJO POR TIEMPO INDEFINIDO", TITLE),
        _p(f"En {c['city']}, a 10 de noviembre de 2026."),
        _p("REUNIDOS", HEADING),
        _p(f"De una parte, D. {c['representative']}, con DNI {c['representative_id']}, que actúa "
           f"en nombre y representación de {c['name']}, con CIF {c['cif']}, domicilio social en "
           f"{c['address']}, {c['postal_code']} {c['city']}, inscrita en la Seguridad Social con Código "
           f"de Cuenta de Cotización {c['ccc']}, actividad económica: consultoría informática "
           "(CNAE 6202)."),
        _p(f"De otra parte, D. {e['name']}, con DNI {e['id']}, fecha de nacimiento "
           f"{e['birth_date']}, número de afiliación a la Seguridad Social {e['nss']}, nacionalidad "
           f"{e['nationality']}, con domicilio en {e['address']}, {e['postal_code']} {e['city']}, teléfono "
           f"{e['phone']} y correo electrónico {e['email']}."),
        _p("Ambas partes se reconocen capacidad y legitimación suficientes para formalizar el "
           "presente contrato de trabajo por tiempo indefinido, que se regirá por las siguientes"),
        _p("CLÁUSULAS", HEADING),
        _p("<b>PRIMERA. Objeto y categoría.</b> El Trabajador prestará sus servicios como "
           "Desarrollador de Software Senior, dentro del grupo profesional 1 del Convenio "
           "Colectivo de aplicación, realizando las funciones propias de dicho puesto."),
        _p(f"<b>SEGUNDA. Centro de trabajo.</b> Los servicios se prestarán en el centro de trabajo "
           f"sito en {c['address']}, {c['postal_code']} {c['city']}, sin perjuicio de la movilidad "
           "geográfica prevista en el artículo 40 del Estatuto de los Trabajadores."),
        _p("<b>TERCERA. Duración.</b> El contrato se concierta por tiempo indefinido, con fecha de "
           "inicio el 1 de diciembre de 2026."),
        _p("<b>CUARTA. Periodo de prueba.</b> Se establece un periodo de prueba de seis meses, "
           "durante el cual cualquiera de las partes podrá resolver la relación laboral sin "
           "preaviso ni derecho a indemnización, conforme al artículo 14 del Estatuto de los "
           "Trabajadores."),
        _p("<b>QUINTA. Jornada y horario.</b> La jornada será a tiempo completo, de 40 horas "
           "semanales de lunes a viernes, con horario flexible de entrada entre las 8:00 y las "
           "9:30 horas."),
        _p("<b>SEXTA. Retribución.</b> El Trabajador percibirá un salario bruto anual de 48.000 "
           "euros, distribuido en 14 pagas, más una retribución variable de hasta un 10 % "
           "vinculada a objetivos. El pago se realizará por transferencia a la cuenta con IBAN "
           f"{e['iban']}."),
        _p("<b>SEXTA BIS. Vehículo de empresa.</b> Se asigna al Trabajador el vehículo de empresa "
           f"con matrícula {e['car_plate']}, que podrá utilizar para desplazamientos profesionales."),
        _p("<b>SEXTA TER. Ubicación y redes.</b> El centro de trabajo está geolocalizado en "
           "40.4203, -3.6773. El Trabajador autoriza a mencionar su perfil profesional "
           "@cfernandez_dev en las comunicaciones de la Empresa."),
        _p("<b>SÉPTIMA. Vacaciones.</b> El Trabajador disfrutará de 23 días laborables de "
           "vacaciones retribuidas por año completo de servicio."),
        _p("<b>OCTAVA. Confidencialidad.</b> El Trabajador se obliga a guardar secreto sobre toda "
           "la información confidencial de la Empresa y de sus clientes, obligación que subsistirá "
           "tras la extinción del contrato."),
        _p("<b>NOVENA. Protección de datos.</b> Los datos personales del Trabajador serán "
           "tratados conforme al Reglamento (UE) 2016/679. Contacto del responsable: "
           f"{c['email']}, teléfono {c['phone']}."),
        _p("<b>DÉCIMA. Normativa aplicable.</b> En lo no previsto en este contrato se estará a lo "
           "dispuesto en el Real Decreto Legislativo 2/2015, de 23 de octubre, por el que se "
           "aprueba el texto refundido de la Ley del Estatuto de los Trabajadores, y en el "
           "Convenio Colectivo de aplicación."),
        _p("Y en prueba de conformidad, las partes firman el presente contrato por triplicado en "
           "el lugar y fecha arriba indicados."),
        Spacer(1, 0.6 * cm),
        _signatures(c["representative"], ("El Trabajador", e["name"].upper())),
    ]
    _build(INPUT_DIR / "contrato_trabajo_indefinido.pdf", "Contrato de trabajo indefinido", f)


# ---------------------------------------------------------------------------
# Excel files
# ---------------------------------------------------------------------------
# Extra fictitious employees for the spreadsheets.
EMPLOYEES = [
    # name, surnames, id, birth, nss, address, cp, city, phone, email, iban,
    # job title, department, contract, start date, salary, car plate, notes
    ("Laura", "Martínez Gómez", EMPLOYEE_F["id"], dt.date(1991, 3, 14), EMPLOYEE_F["nss"],
     EMPLOYEE_F["address"], EMPLOYEE_F["postal_code"], EMPLOYEE_F["city"], EMPLOYEE_F["phone"],
     EMPLOYEE_F["email"], EMPLOYEE_F["iban"], "Analista de Datos", "Datos", "Indefinido",
     dt.date(2022, 2, 1), 34500, None,
     "Contacto de emergencia: Pedro Martínez Ruiz, tel. 611 22 33 44"),
    ("Carlos", "Fernández López", EMPLOYEE_M["id"], dt.date(1985, 11, 2), EMPLOYEE_M["nss"],
     EMPLOYEE_M["address"], EMPLOYEE_M["postal_code"], EMPLOYEE_M["city"], EMPLOYEE_M["phone"],
     EMPLOYEE_M["email"], EMPLOYEE_M["iban"], "Desarrollador de Software Senior", "Tecnología",
     "Indefinido", dt.date(2026, 12, 1), 48000, EMPLOYEE_M["car_plate"],
     "Teletrabajo desde Valencia los lunes y viernes"),
    ("Ahmed", "Benali Haddad", WORKERS_REP["nie"], dt.date(1988, 6, 21), "08/45678901/23",
     "Calle Mayor 10, 3º A", "28013", "Madrid", WORKERS_REP["phone"], "a.benali@example.com",
     "ES12 1465 0100 9112 3456 7890", "Técnico de Sistemas", "Tecnología", "Indefinido",
     dt.date(2019, 9, 16), 31000, "M-4521-ZX", "Delegado de personal. Pasaporte PAB123456"),
    ("María José", "Sánchez Pérez", "23456789B", dt.date(1979, 1, 30), "18/23456789/01",
     "Plaza Nueva 5, 1º D", "18010", "Granada", "+34 958 112 233", "mjsanchez@example.com",
     "ES80 2038 5778 9830 0076 0236", "Responsable de Nóminas", "Recursos Humanos", "Temporal",
     dt.date(2024, 4, 8), 39500, "2876 HJK",
     "Nacida en Granada. IP de acceso VPN 192.168.10.45, IMEI 49-015420-323751-8"),
]

HEADER_FONT = Font(bold=True, color="FFFFFF")
HEADER_FILL = PatternFill("solid", fgColor="305496")


def _sheet(ws, headers, rows, widths):
    ws.append(headers)
    for cell in ws[1]:
        cell.font, cell.fill = HEADER_FONT, HEADER_FILL
    for row in rows:
        ws.append(list(row))
    for col, width in zip("ABCDEFGHIJKLMNOPQRSTUVWXYZ", widths, strict=False):
        ws.column_dimensions[col].width = width
    ws.freeze_panes = "A2"


def _fill_metadata(wb, title):
    # Metadata deliberately filled with personal data to test its removal.
    wb.properties.creator = COMPANY["representative"]
    wb.properties.lastModifiedBy = EMPLOYEE_F["name"]
    wb.properties.title = title
    wb.properties.subject = COMPANY["name"]
    wb.properties.keywords = f"{EMPLOYEE_F['name']}, {EMPLOYEE_M['name']}"
    wb.properties.description = f"Contacto: {COMPANY['email']}"


def employees_workbook():
    wb = Workbook()
    ws = wb.active
    ws.title = "Empleados"
    _sheet(ws,
           ["Nombre", "Apellidos", "DNI/NIE", "Fecha nacimiento", "Nº Seguridad Social", "Dirección",
            "CP", "Ciudad", "Teléfono", "Email", "IBAN", "Puesto", "Departamento", "Tipo contrato",
            "Fecha alta", "Salario bruto anual", "Matrícula vehículo", "Observaciones"],
           EMPLOYEES,
           [12, 18, 12, 14, 18, 34, 8, 12, 16, 28, 32, 30, 18, 14, 12, 18, 16, 60])
    for row in ws.iter_rows(min_row=2):
        row[3].number_format = row[14].number_format = "DD/MM/YYYY"
        row[15].number_format = "#,##0 €"
    # Comment and hyperlink containing personal data (must be removed).
    ws["A2"].comment = Comment(f"Revisado por {COMPANY['representative']}", "RRHH")
    ws["J2"].hyperlink = f"mailto:{EMPLOYEE_F['email']}"

    payroll = wb.create_sheet("Nóminas octubre 2026")
    rows = []
    for e in EMPLOYEES:
        gross = round(e[15] / 14, 2)
        irpf = 0.15 if e[15] < 40000 else 0.19
        rows.append((f"{e[0]} {e[1]}", e[2], "Octubre 2026", gross, f"{int(irpf * 100)} %",
                     round(gross * (1 - irpf - 0.0635), 2)))
    _sheet(payroll, ["Empleado", "DNI/NIE", "Periodo", "Bruto mensual", "IRPF", "Neto"], rows,
           [28, 12, 14, 14, 8, 12])

    _fill_metadata(wb, "Plantilla de empleados")
    path = INPUT_DIR / "plantilla_empleados.xlsx"
    wb.save(path)
    print(f"Generated: {path}")


def incidents_workbook():
    wb = Workbook()
    ws = wb.active
    ws.title = "Incidencias"
    rows = [
        (dt.date(2026, 10, 2), "Laura Martínez Gómez",
         "Comunica cambio de domicilio a Calle Mayor 10, 3º A, 28013 Madrid. Nuevo móvil 622 98 76 54.",
         "Cerrada"),
        (dt.date(2026, 10, 15), "Carlos Fernández López",
         "Se le asigna el vehículo 4821 KLM. Enviar copia del contrato a cfernandez@example.com.",
         "Cerrada"),
        (dt.date(2026, 10, 28), "Ahmed Benali Haddad",
         "Solicita adelanto de nómina de 1.200 euros por motivos familiares. Llamar al 699 12 34 56.",
         "Abierta"),
        (dt.date(2026, 11, 5), "María José Sánchez Pérez",
         "Baja médica del 3 de noviembre de 2026 al 10 de noviembre de 2026. Informa la Sra. Sánchez.",
         "Abierta"),
        (dt.date(2026, 11, 9), "Javier Ortega Ruiz",
         "Revisión de salarios del departamento con el Director de Recursos Humanos.",
         "Pendiente"),
        (dt.date(2026, 11, 10), "Rocío Herrera Campos",
         "Nueva dirección: C/ Larios, 7 - 2º Izq. Pasa a la categoría profesional de jefa de sala.",
         "Cerrada"),
        (dt.date(2026, 11, 11), "Andrei Popescu",
         "Cedido por la empresa usuaria Logística Sur Andalucía, S.A. para trabajar como carretillero.",
         "Abierta"),
    ]
    _sheet(ws, ["Fecha", "Empleado", "Descripción", "Estado"], rows, [12, 28, 95, 12])
    for row in ws.iter_rows(min_row=2):
        row[0].number_format = "DD/MM/YYYY"
    _fill_metadata(wb, "Registro de incidencias RRHH")
    path = INPUT_DIR / "registro_incidencias.xlsx"
    wb.save(path)
    print(f"Generated: {path}")


def time_clock_csv():
    """CSV with headers that do not say what they contain: the anonymizer must
    classify the columns by their contents (names, IDs, coordinates)."""
    rows = [
        ["Ref", "Asignado a", "Identificador", "Entrada", "Salida", "Posición", "Notas"],
        ["F-001", "Laura Martínez Gómez", EMPLOYEE_F["id"], "08:02", "15:05", "40.4203, -3.6773",
         "Sin incidencias"],
        ["F-002", "Carlos Fernández López", EMPLOYEE_M["id"], "09:10", "18:30", "39.4699, -0.3763",
         "Teletrabajo desde casa"],
        ["F-003", "Ahmed Benali Haddad", WORKERS_REP["nie"], "07:55", "16:00", "40.4168, -3.7038",
         "Avisa a Sonia por retraso, móvil 699 12 34 56"],
        ["F-004", "María José Sánchez Pérez", "23456789B", "08:30", "15:30", "37.1773, -3.5986",
         "Firma: M. J. Sánchez Pérez"],
    ]
    path = INPUT_DIR / "fichajes.csv"
    # Semicolon + Windows-1252: what Spanish Excel produces by default.
    with path.open("w", encoding="cp1252", newline="") as fh:
        csv.writer(fh, delimiter=";").writerows(rows)
    print(f"Generated: {path}")


def internal_memo_txt():
    text = (
        "NOTA INTERNA - RECURSOS HUMANOS\n\n"
        "Referencia: AB-2026-00123\n"
        "Asunto: renovación del contrato de LAURA MARTÍNEZ GÓMEZ\n\n"
        "Laura ha solicitado ampliar el teletrabajo. Su responsable, Javier Ortega Ruiz, "
        "lo aprueba. Contacto: laura.martinez91@example.com / 654 321 987.\n"
        "DNI 12.345.678-Z, nº de empleado EMP-0042, BIC CAIXESBBXXX.\n"
        "Fecha de la reunión: 18/11/2026 en Sevilla.\n"
        "Reunión previa con el proveedor Limpiezas Brillo Norte SL en su sede de "
        "Avda. de América, 33 - 5º D, Madrid.\n"
        "A partir de enero Laura ocupará el puesto de coordinadora de analistas.\n"
        "La sustituye amparo zabaleta; avisar a la doctora Iturmendi y a Oksana Kravchuk.\n"
        "Portal del empleado: usuario: lmartinez91 / contraseña: Verano-2026! El PIN es 7306.\n"
        "Furgoneta con bastidor VF1AB000812345678, guardada en la finca de referencia catastral "
        "9872023VH5797S0001WX. Tarjeta sanitaria BBBB910314QT0012.\n"
    )
    path = INPUT_DIR / "nota_interna.txt"
    path.write_text(text, encoding="utf-8")
    print(f"Generated: {path}")


# ---------------------------------------------------------------------------
# More variety: payslip, supplier list and company certificate
# ---------------------------------------------------------------------------
PAYSLIP_EMPLOYER = {
    "name": "Hostelería del Sur, S.L.L.",
    "cif": "B29123456",
    "address": "C/ Larios, 7 - 2º Izq.",
    "postal_code": "29005",
    "city": "Málaga",
    "ccc": "29/7654321/03",
    "workplace": "Paseo Marítimo Pablo Ruiz Picasso s/n",
}

PAYSLIP_EMPLOYEE = {
    "name": "Rocío Herrera Campos",
    "id": "34567890T",
    "nss": "29/34567890/11",
    "category": "Camarera de sala",
    "address": "Calle Real s/n",
    "postal_code": "29700",
    "city": "Vélez-Málaga",
    "iban": "ES66 2100 0813 6101 2345 6789",
}


def payslip_pdf():
    """Payslip laid out as tables: labels and values share a line with the
    other column, as in real payroll software exports."""
    c, e = PAYSLIP_EMPLOYER, PAYSLIP_EMPLOYEE
    cell = ParagraphStyle("Cell", parent=BODY, fontSize=8.5, leading=11, alignment=0, spaceAfter=0)
    grid = TableStyle([("GRID", (0, 0), (-1, -1), 0.5, colors.grey),
                       ("VALIGN", (0, 0), (-1, -1), "TOP")])

    def table(rows, widths):
        tbl = Table([[_p(x, cell) for x in r] for r in rows], colWidths=widths)
        tbl.setStyle(grid)
        return tbl

    f = [
        _p("RECIBO INDIVIDUAL JUSTIFICATIVO DEL PAGO DE SALARIOS", TITLE),
        table([[f"<b>Empresa:</b> {c['name']}", f"<b>Trabajadora:</b> {e['name']}"],
               [f"<b>Domicilio:</b> {c['address']}, {c['postal_code']} {c['city']}",
                f"<b>DNI:</b> {e['id']}"],
               [f"<b>CIF:</b> {c['cif']}", f"<b>Nº afiliación S.S.:</b> {e['nss']}"],
               [f"<b>C.C.C.:</b> {c['ccc']}", f"<b>Categoría:</b> {e['category']}"],
               [f"<b>Centro de trabajo:</b> {c['workplace']}, {c['city']}",
                "<b>Grupo de cotización:</b> 10"],
               ["<b>Periodo:</b> 01/10/2026 a 31/10/2026", "<b>Antigüedad:</b> 15/06/2021"]],
              [8.2 * cm, 8.2 * cm]),
        Spacer(1, 0.4 * cm),
        table([["<b>Concepto</b>", "<b>Devengos</b>", "<b>Deducciones</b>"],
               ["Salario base", "1.320,00 €", ""],
               ["Plus de transporte", "85,50 €", ""],
               ["Horas extraordinarias", "96,00 €", ""],
               ["Contingencias comunes (4,70 %)", "", "70,57 €"],
               ["IRPF (8 %)", "", "120,12 €"],
               ["<b>Líquido a percibir</b>", "<b>1.310,81 €</b>", ""]],
              [8.2 * cm, 4.1 * cm, 4.1 * cm]),
        Spacer(1, 0.4 * cm),
        _p(f"Transferencia a la cuenta {e['iban']}, titular {e['name']}, con domicilio en "
           f"{e['address']}, {e['postal_code']} {e['city']}."),
        _p("Presta servicios como camarera de sala y, los fines de semana, con la categoría "
           "profesional de ayudante de cocina, bajo la supervisión de la jefa de sala."),
        Spacer(1, 0.6 * cm),
        _signatures("Antonio Morales Vega", ("Recibí", e["name"])),
    ]
    _build(INPUT_DIR / "nomina_octubre_2026.pdf", "Nómina octubre 2026", f)


def suppliers_workbook():
    """Supplier list: companies in every legal-form spelling, contacts and
    addresses in columns and in free-text notes."""
    wb = Workbook()
    ws = wb.active
    ws.title = "Proveedores"
    rows = [
        ("Limpiezas Brillo Norte SL", "B48123456", "Itziar Etxeberria Goikoetxea", "944 123 456",
         "itziar@example.com", "Calle Licenciado Poza 31, 2º dcha., 48011 Bilbao",
         "Limpieza de oficinas", "Contrato renovado por Javier Ortega Ruiz."),
        ("Talleres Mecánicos Ebro", "B50987654", "Jorge Lázaro Pina", "976 555 012",
         "taller@example.com", "Polígono Malpica, parcela 12, 50016 Zaragoza",
         "Mantenimiento de la flota", "Revisión del vehículo 4821 KLM por el mecánico de guardia."),
        ("Consultora Atlántica S.A.U.", "A15123456", "Noelia Castro Varela", "+34 981 222 333",
         "ncastro@example.com", "Rúa do Vilar 14, 15705 Santiago de Compostela",
         "Auditoría de protección de datos",
         "Interlocutora: la Sra. Castro, en calidad de responsable de cumplimiento."),
        ("Asociación Cultural Río Verde", "G28123456", "Mar Ibáñez Rubio", "611 444 555",
         "info@example.com", "C/ de la Paz nº 14, bajo, 28012 Madrid", "Actividades de RSC",
         "Colabora como monitor de tiempo libre Ahmed Benali Haddad."),
        ("Construcciones Pérez, S.A.", "A50111222", "Ramón Pérez Gil", "976 333 444",
         "obras@example.com", "Ctra. de Logroño km 5, nave 3, 50011 Zaragoza",
         "Reforma de la sede", "Domicilio social en Avenida de Cataluña, 120, 50014 Zaragoza."),
    ]
    _sheet(ws, ["Razón social", "CIF", "Persona de contacto", "Teléfono", "Email", "Dirección",
                "Servicio", "Observaciones"], rows, [32, 12, 30, 16, 32, 46, 30, 60])

    centres = wb.create_sheet("Centros de trabajo")
    _sheet(centres, ["Centro", "Domicilio social", "Responsable", "Categoría"], [
        ("Sede central", "Calle de Alcalá 145, 4º A, 28009 Madrid", "Javier Ortega Ruiz",
         "Director de Recursos Humanos"),
        ("Almacén", "Polígono Industrial Las Fuentes, nave 7, 50014 Zaragoza", "Andrei Popescu",
         "oficial de 2ª"),
        ("Tienda", "Avda. de América, 33 - 5º D, 28002 Madrid", "Rocío Herrera Campos",
         "jefa de sala"),
    ], [16, 50, 28, 30])

    _fill_metadata(wb, "Proveedores y centros")
    path = INPUT_DIR / "proveedores.xlsx"
    wb.save(path)
    print(f"Generated: {path}")


def company_certificate_txt():
    text = (
        "CERTIFICADO DE EMPRESA\n\n"
        "Dña. Pilar Gutiérrez Soto, en calidad de gerente de Transportes Hermanos García, "
        "con CIF B50123456 y domicilio social en Polígono Industrial Las Fuentes, nave 7, "
        "50014 Zaragoza,\n\n"
        "CERTIFICA:\n\n"
        "Que D. Andrei Popescu, con NIE X1234567L y domicilio en Calle Real s/n, 44001 Teruel, "
        "presta servicios en esta empresa desde el 03/04/2018 con la categoría profesional de "
        "oficial de 2ª, desempeñando el puesto de conductor de reparto.\n"
        "Que anteriormente trabajó como peón especialista en Construcciones Pérez SL, con sede en "
        "C/ del Ebro, 22, bajo, Zaragoza.\n"
        "Que colabora como voluntario con la Fundación Esperanza Viva y con la Asociación "
        "Cultural Río Verde.\n"
        "Que antes trabajó en Iberdrola y prestó servicios para Logística Norte, donde su "
        "superior era el jefe de tráfico.\n"
        "Categoría profesional: Oficial de primera conductor\n"
        "Puesto: Mozo de almacén (sustituciones)\n\n"
        "Y para que conste, se expide en Zaragoza, a 12 de noviembre de 2026.\n\n"
        "Fdo.: Pilar Gutiérrez Soto\n"
    )
    path = INPUT_DIR / "certificado_empresa.txt"
    path.write_text(text, encoding="utf-8")
    print(f"Generated: {path}")


GENERATORS = [employment_agreement, permanent_contract, payslip_pdf, employees_workbook,
              incidents_workbook, suppliers_workbook, time_clock_csv, internal_memo_txt,
              company_certificate_txt]


def main(argv=None) -> int:
    global INPUT_DIR
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("-o", "--output", type=Path, default=INPUT_DIR,
                    help="folder where the sample documents are written (default: data/input/)")
    args = ap.parse_args(argv)
    INPUT_DIR = args.output
    INPUT_DIR.mkdir(parents=True, exist_ok=True)
    for generate in GENERATORS:
        generate()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
