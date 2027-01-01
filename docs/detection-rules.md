# Detection rules

What `offline_anonymizer` detects, how, and what it can miss. The rules themselves are in [`rules.yaml`](../src/offline_anonymizer/rules.yaml); see [configuration.md](configuration.md) for the format.

Four sources, merged in `pii.detect()`: the rules, Presidio's recognizers, the user's dictionary and, only if asked, GLiNER. The first three are deterministic. GLiNER is a local model: it finds names that no rule can, and it can also be wrong. Nothing is sent anywhere to detect.

Accents may be written in one character or in two, as Macs do, and there may be invisible characters inside a value or between two words: all are detected. In a PDF, a word split by a hyphen at the end of a line is read both as one word and as two.

## Labels

Each detected value is replaced by `[TYPE_N]`. The same value gets the same label everywhere in a file, and shorter mentions of a known person reuse that person's label (`J. Ortega`, `Sr. Ortega` and `JAVIER` all become the label of `Javier Ortega Ruiz`). Numbering restarts in every file, so labels cannot be used to link files.

The LLM prefilter is stricter: `Martínez` and `Laura Martínez` get different labels, because each one has to come back as it was written and they could be two people. Only the words of one dictionary entry share a label. Numbering restarts in every request.

## Catalogue

| Type | Examples | How |
|---|---|---|
| `PERSONA` | `D. Javier Ortega Ruiz`, `Fdo.: …`, `Nombre: …`, `Marta Ruiz Navarro`, `LAURA MARTÍNEZ GÓMEZ`, `Pedro Sánchez`, `J. Ortega`, `Sonia` | Titles and signatures; labels such as `Nombre:` or `Contacto de emergencia:`; first-name list followed by capitalized words; capitalized word + surname list; initials + surname; known first names alone; then propagation of every name part, also without its accents and, if it is on the lists and is not an ordinary word, in lower case |
| `CLAVE` | API keys and private keys, `contraseña: Verano-2026!`, `la clave es …`, `El PIN es 7306`, `CVV 582`, `el código de detrás es 582`, `4111 1111 1111 1111 09/29 582`, `código 402 118 por SMS`, `Authorization: Basic …`, `postgres://user:password@host` | Format; for the rest, the word before it. After "es" it has to look like a password (a digit, a sign or mixed case) |
| `DNI` | `12345678Z`, `12.345.678-Z`, `12345678 z`, any groups (`4177 2056 P`), one digit in each box, in words (`el DNI es uno dos tres…`), `identity card AX12345BC` | Format. With unusual separators, only if the letter is right |
| `NIE` | `Y2345678W`, `Y/2345678/W` | Format. With unusual separators, only if the letter is right |
| `NIF` | `K1234567L` (K/L/M) | Format |
| `CIF` | `B87654321` | Format |
| `PASAPORTE` | `pasaporte PAB123456`, `passport 512345678`, the lines `P<ESPRUIZ<<MARTA<<<` at its foot | Context + format |
| `TARJETA_SANITARIA` | `Tarjeta sanitaria BBBB910314QT0012`, four letters and 10 to 12 digits | Context + format |
| `CATASTRO` / `CUPS` / `BASTIDOR` | `9872023VH5797S0001WX`, `ES0021…`, `bastidor VF1AB000812345678` | Format |
| `REFERENCIA` | `Referencia: AB-2026-00123`, `Expediente nº 2026/0123`, `Nº de cliente: 4471`, `código de contrato C-0098`, `autos n.º 417/2026`, `NHC 4400123`, `AB/26-0098/C` | Context (reference, case, contract, policy, invoice, order, customer, court case, medical record…) + a code of three characters or more with a digit; letters, year and number with a `/`, also without context; then propagation |
| `ID_EMPLEADO` | `nº de empleado EMP-0042` | Context |
| `NSS` | `28/12345678/90` | Format |
| `CCC` | `28/1234567/89` | Format |
| `IBAN` / `BIC` / `CUENTA` / `TARJETA` | `ES91 2100 …`, `BIC CAIXESBBXXX`, 20-digit account, 16-digit card and the expiry date next to it, `**** 1881` | Format (BIC needs context). An IBAN of 34 countries is also found with any case and separators, if its control digits are right |
| `TELEFONO` | `654 321 987`, `+34 912 345 678`, `699 12 34 56`, foreign `+44 …`, `611·000·422`, `61O OOO 422` (letters O), in words (`seis uno uno…`, `seiscientos once, cero cero…`) | Format |
| `EMAIL` / `URL` / `USUARIO` | `ana@example.com`, `ana @ mail . example`, `ana(at)mail(dot)example`, `www.x.es/path`, `wa.me/34611…`, `@handle` | Format |
| `IP` / `MAC` / `COORDENADAS` | `192.168.10.45`, `00:1A:2B:3C:4D:5E`, `40.4203, -3.6773`, `41,1234 N, 2,1234 E` | Format |
| `IMEI` | `IMEI 49-015420-323751-8` | Context + format |
| `MATRICULA` | `4821 KLM`, `M-4521-ZX` | Format |
| `NACIMIENTO` | `fecha de nacimiento 14/03/1991`, `nacida el 2 de mayo de 1990` | Context + date |
| `FECHA` | `14/03/1991`, `2026-11-12`, `3 de noviembre de 2026`, `noviembre de 2026`, `diecisiete de marzo de 1984`, `March 3rd, 1979`, date cells | Format |
| `EDAD` / `NACIONALIDAD` / `ESTADO_CIVIL` | `35 años de edad`, `nacionalidad española`, `estado civil soltera` | Context |
| `DOMICILIO` | `Calle de Alcalá 145, 4º A`, `C/ Mayor, 10, 2º izq.`, `c/ de la Paz nº 14, bajo`, `Calle Real s/n`, `Avda. de América, 33 - 5º D`, `Polígono Industrial Las Fuentes, nave 7`, `Calle Gran Vía 28, Esc. 2, 4º Dcha.`, `Rambla …`, `Rúa …`, `km 12,5 de la carretera N-9340`, `Cortijo de la Umbría`, `Lindenallee 7, 10999 Berlin`, `8 avenue des Tilleuls`, `Via dei Tigli 4` | Street type (any case) + number or `s/n` (comma allowed) + staircase/floor/door/unit; street without number after `domicilio en`, `Dirección:`, `Centro de trabajo:`, `sede en` |
| `CP` | `28009 Madrid`, `C.P. 28009` | Format + context |
| `LUGAR` | `Madrid`, `En Sevilla, a …`, `nacida en Granada`, city after a postal code | Location list + context |
| `CARGO` | `Director de Recursos Humanos`, `Oficial de 1ª`, `categoría profesional: Peón especialista`, `como camarero de sala`, `puesto: Mozo de almacén`, `puesto de dependiente`, `la jefa de sala` | Job-title and trade words (`JOB_TITLES`, capitalized anywhere, any case after `como`, `categoría`, `puesto`, `en calidad de`…); any words after an explicit `categoría`/`puesto`/`profesión` phrase until a punctuation mark, a form label or a linking word; lower-case titles that are never adjectives (`JOB_TITLES_STRICT`) after an article or possessive |
| `EMPRESA` | `Soluciones Digitales Iberia S.L.`, `Tecnologías Avanzadas, S.L.`, `Construcciones Pérez SL`, `Consultora Atlántica S.A.U.`, `Hostelería del Sur S.L.L.`, `… S. Coop.`, `… C.B.`, `Fundación Esperanza Viva`, `Transportes Hermanos García`, `razón social: …`, `trabaja en Logística Norte`, `Iberdrola` | Legal-form suffix (with or without dots, after a comma); organisation words (`ORG_WORDS`: Fundación, Asociación, Grupo, Transportes, Talleres…); context (`la mercantil`, `la empresa`, `razón social:`, `cliente:`); employment verbs (`trabaja en`, `presta servicios para`, `contratado por`, `cedido a`…, never a place or a first name); list of well-known companies (`KNOWN_COMPANIES`, extend it with your clients and suppliers) |
| `IMPORTE` | `34.500 euros`, `40 €` | Amount + currency |

### Names

A list with thousands of names (`names.txt`, read by `people.py`) goes after the rules above. Many names are also words ("rosa", "campos"), so a word on the list is not enough on its own. A person is:

- a first name followed by capitalized words (`Uxía Seoane Freire`); if the first name is also a word, one of the surnames must not be (`Rosa Quintanilla`, but not `Rosa Roja`);
- a first name or a surname that is not a word, alone in the middle of a sentence (`avisa a Echevarría`);
- `SURNAMES, NAME`, as in a list;
- in lower case, a first name and a surname (`amparo zabaleta`), or a first name after "soy", "me llamo", "con"…;
- what goes after a title (`doctora`, `Mr.`, `senyora`), a relative (`su hija Noa`), a role (`titular`, `paciente`) or a nickname (`alias`), whether or not it is on the list.

Letters of another alphabet that look the same, invisible characters and spaces between the letters of a known name do not stop it. `python tests/benchmark.py` measures it with invented names; `--names` adds GLiNER.

### What a PDF does not show

Text of the colour of its background, and what is in a layer that is turned off, is taken out of the PDF, because it can be copied. Vertical text is read apart. The columns of a table are not joined into one value.

### Spreadsheets (Excel / CSV)

1. **By header**: columns whose header contains a keyword from `excel_columns` are fully replaced.
2. **By content**: columns with unknown headers are fully replaced if at least 60 % of their values are each a single sensitive item of the same type (e.g. a column `Identificador` full of DNIs).
3. **Several tables in one sheet**: a row of short texts is taken for a new header if there is an empty row or a title above it, or if two of its cells are exactly keywords. What a table hides stays hidden further down, so more than needed can be hidden, never less.
4. **Name columns**: `Nombre` + `Apellidos` in the same row are one person.
5. **Everything else**: text cells go through the free-text rules; numbers that match an identifier (a phone stored as a number) are replaced; date cells become `[FECHA_N]`; sheet names and headers are anonymized too.
6. **Only cells come out**: the result is a new `.xlsx` with the cells, their format and the layout. Charts, macros, pivot tables, drop-down lists, filters, conditional formats, defined names, comments and images are left out, because each keeps its own copy of the data.

## Limitations

- **LLM requests: context identifies too.** "The only pharmacist in that village" has nothing to hide for a rule. What is sent is pseudonymised, not anonymous.
- **LLM requests: numbers in the arguments of a tool** come back as text (`"654321987"`).
- **`--names` in documents** is used to anonymize, not to verify: `verify` checks only with the deterministic sources.

- **Names without any clue.** A name that is not on the lists, has no title, relative or label and does not appear elsewhere in the file (or in a name column) is missed. In the benchmark, made on purpose with uncommon names, the rules hide about two thirds of the words. `--names` finds more; `dictionary.yaml` is for the ones you know.
- **`--names` can take common words for a name.** In the tests, "La base de datos" comes out as a company. People without a name ("El trabajador", "Doctor") are left alone, but a word that starts a sentence ("Camarero, la cuenta") can still be taken for one.
- **False positives.** Capitalized phrases made of a list name and another capitalized word can be taken for a person. Add the offending word to `NOT_A_NAME`.
- **Scanned PDFs.** There is no OCR. With `pdf.remove_images: true` (default) scanned pages are blanked; with `false` they are kept and fail verification.
- **Unsupported formats.** `.docx`, `.odt`, `.ods`, images and e-mails are not processed (they are reported as unsupported).
- **Free-text context.** Sensitive facts expressed in prose (a diagnosis, a disciplinary reason) are not personal identifiers and are not detected.
- **Layout.** PDF text is read line by line from left to right; multi-column layouts may join unrelated words, which can cause misses or false positives. Common form labels (`FORM_LABELS`: `Domicilio`, `Categoría`, `Centro`…) are never taken as part of a name, company or job title, which limits the damage.
- **Codes without their label.** A code is found by the word before it, or the three or four digits of a card also by what is said of them ("the back") or by the card number and expiry date before them. Alone, or under the header of a table in a PDF, it is missed, unless it appears elsewhere in the file with its label.
- **Narrow labels.** In a PDF every label has the same size of letter. Between two words with no free space its letters are made narrower, and only for very short values also smaller: the text around it is never covered.
- **Ambiguous job titles without context.** Lower-case words that are also adjectives (`técnico`, `comercial`, `oficial`, `responsable`, `auxiliar`…) are only detected after a context phrase (`como`, `categoría`, `puesto`…) or when capitalized, to avoid hiding `documento oficial` or `responsable del tratamiento`.
- **Company names without any clue.** A company name with no legal form, no organisation word, no context phrase or employment verb and not in `KNOWN_COMPANIES` is missed (it is still propagated if detected once elsewhere in the file).

Always review anonymized documents before sharing them.
