# Madrid consultations, 2004–2013

Source: Ayuntamiento de Madrid, [Participación ciudadana. Consultas ciudadanas](https://datos.madrid.es/dataset/205908-0-consultas-ciudadanas). The survey data and adapted tables retain [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). The repository code license is separate. No endorsement is implied.

| Publisher asset | Retrieved on 17 December 2026, UTC | Bytes | SHA-256 |
| --- | --- | ---: | --- |
| [CSV](https://datos.madrid.es/dataset/205908-0-consultas-ciudadanas/resource/205908-1-consultas-ciudadanas-csv/download/205908-1-consultas-ciudadanas-csv.csv) | 10:23:12 | 4,673 | `2451766a25c7f45e80a89fef05d9466d7d9f317c558ca2118b80db7d2d6e621a` |
| [Workbook](https://datos.madrid.es/dataset/205908-0-consultas-ciudadanas/resource/205908-0-consultas-ciudadanas-xls/download/205908-0-consultas-ciudadanas-xls.xls) | 10:24:20 | 23,552 | `ee97fb24d2c741df7f15169f4fca261a2c341430f8f667de2b7879b0954e88f0` |

The [data dictionary](https://datos.madrid.es/dataset/205908-0-consultas-ciudadanas/resource/205908-2-consultas-ciudadanas/download/estructurads_consultasciudadanas.pdf) describes columns 1, 2, 4, 5 and 6. The [preparation script](../../urban_mcp_participation/prepare.py) reads the semicolon-separated Latin-1 CSV, removes six empty records, keeps only the district label, month, survey total and channel counts, preserves blanks and converts Spanish month labels to YYYY-MM. Dates identify consultations only within this extract. There is no geometry or spatial join.

The catalog and the note on row 25 of the workbook's FICHA GENERAL sheet identify the June 2004 Centro consultation as mobile. Its 882 responses are moved from the raw online column to mobile. The other labels, including Salamanca I and Salamanca II, remain as published. Rows are sorted by month. The resulting [UTF-8 CSV](surveys.csv) with LF line endings has SHA-256 `19b4e66d402319aa7968376c255af5c0061d6732119066324c093c64b691efa4`. No response text, demographic breakdown, personal record or margin of error is included.
