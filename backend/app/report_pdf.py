"""Plantilla oficio monocroma. Renderizado en memoria, una paginación por alumno."""
from datetime import datetime, timedelta, timezone
from io import BytesIO
import re
from unicodedata import normalize
from zipfile import ZIP_DEFLATED, ZipFile

from reportlab.lib.units import cm
from reportlab.pdfbase.pdfmetrics import stringWidth
from reportlab.pdfgen.canvas import Canvas

WIDTH, HEIGHT = 612, 936
M = 1.5 * cm
W = WIDTH - 2 * M
X = (M, M + .22 * W, M + .86 * W, WIDTH - M)
FONT, BOLD = "Helvetica", "Helvetica-Bold"
STEP = 14
STAMP = "BORRADOR — Calificaciones sujetas a modificaciones"


def wrap(text, width, font=FONT, size=10):
    """Texto plano, también para campos con etiquetas, saltos o palabras largas."""
    for paragraph in text.splitlines():
        line = ""
        for word in paragraph.split():
            candidate = (line + " " + word).strip()
            if stringWidth(candidate, font, size) <= width:
                line = candidate
                continue
            if line:
                yield line
            line = ""
            for ch in word:
                if stringWidth(line + ch, font, size) > width:
                    yield line
                    line = ""
                line += ch
        if line:
            yield line


def heading(data, student):
    lines = [(line, BOLD, 15, 19) for line in wrap(data["school"], W, BOLD, 15)]
    lines.append(("Boletín de calificaciones", BOLD, 13, 22))
    if data["draft"]:
        lines.append((STAMP, BOLD, 10, 17))
    context = f"Año académico {data['year']}    ·    Periodo {data['period']}    ·    Jornada de la mañana"
    lines.append((context, FONT, 11, 23))
    identity = [
        f"Nombres: {student['first']}     Apellidos: {student['last']}",
        f"Tipo de documento: {student.get('kind') or '—'}     Número de documento: {student.get('document') or '—'}"
        f"     Grado: {student.get('grade') or '—'}     Salón: {data['label']}",
        "Director de grupo: —",
    ]
    for i, text in enumerate(identity):
        font = BOLD if i == 0 else FONT
        lines.extend((s, font, 10, 15) for s in wrap(text, W - 20, font))
    return lines


def goal_lines(name, description):
    width = X[2] - X[1] - 30
    titles = list(wrap(name + (":" if description else ""), width, BOLD)) or [""]
    for i, title in enumerate(titles[:-1]):
        yield i == 0, title, ""
    title = titles[-1]
    # Aprovechar el espacio tras el título sin dividir la primera palabra.
    first, _, rest = description.partition("\n")
    words = first.split()
    free = width - stringWidth(title, BOLD, 10) - 3
    count = 0
    for word in words:
        free -= stringWidth((" " if count else "") + word, FONT, 10)
        if free < 0:
            break
        count += 1
    yield len(titles) == 1, title, " ".join(words[:count])
    for line in wrap(" ".join(words[count:]) + "\n" + rest, width):
        yield False, "", line


def paginate(lines, capacity):
    pages = [[]]
    remaining = capacity
    for item in lines:
        name = list(wrap(item["name"], X[1] - X[0] - 16, BOLD))
        content = []
        for goal in item["goals"]:
            if content:
                content.append((False, "", ""))
            content.extend(goal_lines(*goal))
        # Una materia normal pasa entera a la hoja siguiente.
        size = max(len(name), len(content), 1)
        if size > remaining and pages[-1]:
            pages.append([])
            remaining = capacity
        offset = 0
        while offset < size:
            take = min(size - offset, remaining)
            # Separar por logros completos si cabe al menos uno en esta hoja.
            if offset + take < len(content) and not content[offset + take][0]:
                starts = [i for i in range(offset + 1, offset + take) if content[i][0]]
                if starts:
                    take = starts[-1] - offset
            labels = name[offset:offset + take]
            if not labels and offset and len(name) <= take:
                labels = name
            pages[-1].append((labels, content[offset:offset + take],
                              item["grade"] if not offset else "", take))
            remaining -= take + 1
            offset += take
            if offset < size:
                pages.append([])
                remaining = capacity
    return pages


def draw_report(pdf, data, student, date):
    header = heading(data, student)
    top = HEIGHT - M - sum(h for _, _, _, h in header) - 72
    # Reservar convivencia y pie incluso en la página de mayor ocupación.
    capacity = int((top - M - 76) // STEP) - 1
    if capacity < 2:
        raise ValueError("La identificación excede el espacio del encabezado.")
    pages = paginate(student["lines"], capacity)
    for index, page in enumerate(pages, 1):
        pdf.setLineWidth(.55)
        y = HEIGHT - M
        for text, font, size, height in header:
            pdf.setFont(font, size)
            if height == 15:
                pdf.drawString(M + 10, y - size, text)
            else:
                pdf.drawCentredString(WIDTH / 2, y - size, text)
            y -= height
            if height == 23:
                pdf.line(M, y, WIDTH - M, y)
                y -= 13
        pdf.setFont(BOLD, 10)
        pdf.rect(M, top, W, 34)
        for x in X[1:3]:
            pdf.line(x, top, x, top + 34)
        pdf.drawString(M + 8, top + 13, "Asignatura")
        pdf.drawString(X[1] + 8, top + 13, "Logros evaluados")
        center = (X[2] + X[3]) / 2
        pdf.drawCentredString(center, top + 19, "Nota")
        pdf.drawCentredString(center, top + 7, "definitiva")
        y = top
        for labels, goals, grade, count in page:
            bottom = y - (count + 1) * STEP
            for x in X:
                pdf.line(x, y, x, bottom)
            pdf.line(M, bottom, WIDTH - M, bottom)
            pdf.setFont(BOLD, 10)
            for i, name in enumerate(labels):
                pdf.drawString(M + 8, y - 17 - STEP * i, name)
            pdf.setFont(FONT, 10)
            for i, (bullet, title, text) in enumerate(goals):
                baseline = y - 17 - STEP * i
                if bullet:
                    pdf.drawString(X[1] + 9, baseline, "•")
                start = X[1] + 20
                if title:
                    pdf.setFont(BOLD, 10)
                    pdf.drawString(start, baseline, title)
                    start += stringWidth(title, BOLD, 10) + 3
                    pdf.setFont(FONT, 10)
                pdf.drawString(start, baseline, text)
            pdf.setFont(BOLD, 11)
            pdf.drawCentredString(center, (bottom + y) / 2 - 4, grade)
            y = bottom
        if index == len(pages):
            pdf.rect(M, y - 42, W, 28)
            pdf.setFont(BOLD, 10)
            pdf.drawString(M + 8, y - 32, "Convivencia")
            pdf.drawCentredString(center, y - 32, "—")
        pdf.line(M, M + 20, WIDTH - M, M + 20)
        pdf.setFont(FONT, 10)
        pdf.drawString(M, M + 3, "Fecha de generación: " + date)
        pdf.drawRightString(WIDTH - M, M + 3, f"Página {index} de {len(pages)}")
        pdf.showPage()


def render(data, students, date):
    out = BytesIO()
    pdf = Canvas(out, pagesize=(WIDTH, HEIGHT), pageCompression=1)
    pdf.setTitle("Boletín de calificaciones")
    for student in students:
        draw_report(pdf, data, student, date)
    pdf.save()
    return out.getvalue()


def safe(text):
    ascii_text = normalize("NFKD", text).encode("ascii", "ignore").decode()
    return re.sub("[^a-zA-Z0-9]+", "_", ascii_text).strip("_")[:45] or "SinNombre"


def generate(data, students, kind):
    date = datetime.now(timezone(timedelta(hours=-5))).strftime("%d/%m/%Y")
    base = f"{data['year']}_P{data['period']}_{safe(data['label'])}"
    suffix = "_Borrador" if data["draft"] else ""
    group = f"Boletines_{base}{suffix}"
    if kind == "pdf":
        return group + ".pdf", render(data, students, date)
    def filename(student):
        return f"Boletin_{base}_{safe(student['last'])}_{safe(student['first'])}"

    if kind == "individual":
        return filename(students[0]) + suffix + ".pdf", render(data, students, date)
    out = BytesIO()
    used = set()
    with ZipFile(out, "w", ZIP_DEFLATED) as archive:
        for student in students:
            prefix = filename(student)
            name = prefix + suffix + ".pdf"
            n = 1
            while name.casefold() in used:
                n += 1
                name = f"{prefix}_{n}{suffix}.pdf"
            used.add(name.casefold())
            content = render(data, [student], date)
            archive.writestr(name, content)
    return group + ".zip", out.getvalue()
