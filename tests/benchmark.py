"""Invented sentences to measure how many names are hidden, and how many other words with them.

    python tests/benchmark.py            # the rules
    python tests/benchmark.py --names    # the rules and GLiNER (downloaded before)

It says how many names were left, how many texts without data changed, the time and the memory.
"""
import argparse
import re
import time

# (sentence, words of the names in it). No real person: first names and surnames put together
PEOPLE = [
    ("Asistieron Breogán Lamela Outón, Itxaro Zulaika y Meritxell Puigdemont Sala.",
     "Breogán Lamela Outón Itxaro Zulaika Meritxell Puigdemont Sala"),
    ("El informe lo firma Aurembiaix Capdevila i Rovirosa.", "Aurembiaix Capdevila Rovirosa"),
    ("Hoy ha llamado Wenceslao Tordesillas preguntando por su pedido.", "Wenceslao Tordesillas"),
    ("Se incorporan Yaroslava Lysenko y Tariq Al-Masri al turno de noche.", "Yaroslava Lysenko Tariq Masri"),
    ("Entrega las llaves a Nkechi Obiorah antes de las tres.", "Nkechi Obiorah"),
    ("La vecina del tercero, Hermelinda Buitrago, se ha quejado.", "Hermelinda Buitrago"),
    ("Pregunta por Txomin en recepción.", "Txomin"),
    ("El turno de Iratxe lo cubre Ugaitz.", "Iratxe Ugaitz"),
    ("Dossier preparado por Phạm Quỳnh Anh y Li Xiuying.", "Phạm Quỳnh Anh Li Xiuying"),
    ("El arquitecto Baldiri Escarré visitará la obra.", "Baldiri Escarré"),
    ("La doctora Mondragón pidió otra analítica.", "Mondragón"),
    ("El doctor Echeandía no pasa consulta los lunes.", "Echeandía"),
    ("Please call Mrs. Philippa Hargreaves tomorrow.", "Philippa Hargreaves"),
    ("Your contact is Mr. Desmond Achterberg.", "Desmond Achterberg"),
    ("La senyora Remei Vilamajor viu sola.", "Remei Vilamajor"),
    ("El señor Zurbarán y la señora Orellana pagaron a medias.", "Zurbarán Orellana"),
    ("Titular: Eufrasio Mondéjar Tébar", "Eufrasio Mondéjar Tébar"),
    ("La paciente Obdulia Santacana Rius refiere dolor.", "Obdulia Santacana Rius"),
    ("Como testigo figura Leopoldo Aranburu.", "Leopoldo Aranburu"),
    ("Va con su hijo Bruno y su nuera Shirin.", "Bruno Shirin"),
    ("Su hermana remedios vive cerca.", "remedios"),
    ("ayer estuve con gervasio monteagudo en la obra", "gervasio monteagudo"),
    ("he hablado con saturnino y dice que sí", "saturnino"),
    ("dile a nekane urrutikoetxea que venga", "nekane urrutikoetxea"),
    ("soy eulogio, el del taller", "eulogio"),
    ("me llamo fuencisla barrantes y quiero darme de baja", "fuencisla barrantes"),
    ("GOROSTIZA LANDÁZURI, MARÍA JESÚS", "GOROSTIZA LANDÁZURI MARÍA JESÚS"),
    ("DE LA CALZADA MIÑAMBRES, EUTIQUIO", "CALZADA MIÑAMBRES EUTIQUIO"),
    ("Firmado: P. Q. R.", "P. Q. R."),
    ("Todos le llaman Kike, alias «el Rápido».", "Kike Rápido"),
    ("Convocados: Sørensen, Popović y Dąbrowski.", "Sørensen Popović Dąbrowski"),
    ("El acta la redactó Miroslava Jovanović-Petrović.", "Miroslava Jovanović Petrović"),
    ("Paga Fermín U. T. antes del viernes.", "Fermín U. T."),
    ("El conductor era Abdoulaye Diabaté.", "Abdoulaye Diabaté"),
    ("Contratamos a Gurpreet Dhillon y a Rosângela Teixeira.", "Gurpreet Dhillon Rosângela Teixeira"),
    ("Estuvo Consuelo Prado con Pilar Campos.", "Consuelo Prado Pilar Campos"),
    ("Las hermanas Baroja no contestan.", "Baroja"),
    ("Quedan pendientes Ochagavía y Mendiluce.", "Ochagavía Mendiluce"),
    ("Hay que avisar a Tesfaye Gebremariam.", "Tesfaye Gebremariam"),
    ("La finca es de los Villaescusa desde 1950.", "Villaescusa"),
]
# Nothing to hide here, although many words are also names
NOBODY = [
    "La rosa del jardín se secó y el pilar central aguanta.",
    "Boletín Oficial del Estado, Ley Orgánica de Protección de Datos y Estatuto de los Trabajadores.",
    "El Tribunal Supremo y la Agencia Tributaria publicaron la Resolución.",
    "CLÁUSULA PRIMERA. OBJETO DEL CONTRATO. El presente Contrato Marco regula el Servicio.",
    "La base de datos tarda mucho en responder cuando hay muchas consultas.",
    "El campo de la izquierda y la torre blanca se ven desde la sierra.",
    "Hizo tres series de doce en la ronda 3 y le cuesta 40 minutos.",
    "Microsoft Excel y Raspberry Pi funcionan con la versión 0.41.2.",
    "Paga la cuota en abril o en julio, sin esperar al Domingo de Ramos.",
    "La Seguridad Social y el Departamento de Recursos Humanos responden en 15 días.",
    "Victoria clara del equipo local en el Mercado Central.",
    "El plazo de garantía es de tres años desde la entrega.",
    "Norma Técnica de Edificación, Anexo Segundo, Tabla Resumen.",
    "Convenio Colectivo de Hostelería y Plan General Contable.",
    "La contraseña es obligatoria y la clave está en la planificación.",
    "Doctor, me duele la cabeza; señor, pase por favor.",
    "Se reunió el Consejo de Administración en la Sala Grande.",
    "Gracias por su paciencia. Un cordial saludo. Atentamente.",
    "El conde vivía en un palacio con nieves perpetuas.",
    "Escribe una función en Python que ordene una lista de números.",
]


def measure(rules) -> tuple[list[str], int, list[str]]:
    """(names left, how many there were, texts without names that changed)."""
    from offline_anonymizer import pii

    left, total = [], 0
    for text, names in PEOPLE:
        out = _hide(pii, text, rules)
        words = names.split()
        total += len(words)
        left += [w for w in words if re.search(rf"(?<!\w){re.escape(w)}(?!\w)", out)]
    changed = [out for text in NOBODY if (out := _hide(pii, text, rules)) != text]
    return left, total, changed


def _hide(pii, text: str, rules) -> str:
    known = pii.build_known(pii.detect(text, rules), rules)
    return pii.anonymize_text(text, rules, known, pii.Labeler())


def main() -> None:
    from offline_anonymizer.pii import load_rules

    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--names", action="store_true")
    rules = load_rules()
    if ap.parse_args().names:
        from offline_anonymizer.names import NameFinder
        start = time.perf_counter()
        finder, ask = NameFinder(), __import__("offline_anonymizer.names", fromlist=["x"])
        import os
        only, ask.MIN_SCORE = os.getenv("ONLY"), float(os.getenv("SCORE", "0.6"))
        if os.getenv("ASK"):
            ask.LABELS = {"person": "PERSONA"}
        rules.detectors.append(lambda t: tuple(x for x in finder.find(t) if not only or x[2] == only))
        print(f"model loaded in {time.perf_counter() - start:.1f} s")
    start = time.perf_counter()
    left, total, changed = measure(rules)
    print(f"hidden {total - len(left)} of {total} words of names; left: {', '.join(left)}")
    print(f"changed without a reason {len(changed)} of {len(NOBODY)}: {changed}")
    print(f"{time.perf_counter() - start:.1f} s for {len(PEOPLE) + len(NOBODY)} sentences")
    page = " ".join(text for text, _ in PEOPLE for _ in "ab")[:3000]
    start = time.perf_counter()
    for i in range(3):
        _hide(__import__("offline_anonymizer.pii", fromlist=["pii"]), f"{i} {page}", rules)
    print(f"{(time.perf_counter() - start) / 3:.2f} s for a page of 3,000 characters")
    try:
        import resource
        print(f"{resource.getrusage(resource.RUSAGE_SELF).ru_maxrss // 1024} MB of memory at most")
    except ImportError:
        pass  # Windows


if __name__ == "__main__":
    main()
