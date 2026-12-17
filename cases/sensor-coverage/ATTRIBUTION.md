# Hamburg bicycle detections

Freie und Hansestadt Hamburg, Behörde für Verkehr und Mobilitätswende. [Verkehrsdaten Rad (Infrarotdetektoren) Hamburg](https://suche.transparenz.hamburg.de/dataset/verkehrsdaten-rad-infrarotdetektoren-hamburg20), catalog entry dated 2 March 2026. Data and derived tables retain [Datenlizenz Deutschland – Namensnennung – Version 2.0 (dl-de/by-2-0)](https://www.govdata.de/dl-de/by-2-0). The repository code license does not apply to the municipal data. No certification or endorsement is implied.

| SensorThings 1.1 GET | UTC acquisition on 17 December 2026 | Bytes | SHA-256 |
| --- | --- | ---: | --- |
| [Datastream with Sensor, Thing and ObservedProperty](<https://iot.hamburg.de/v1.1/Datastreams(26417)?$expand=Sensor,Thing,ObservedProperty>) | 09:23:55 | 2,734 | `1a5cc868bf4661885f33458c924eef477416b350005b166b8dc232b5ccef3474` |
| [One complete page of observations](<https://iot.hamburg.de/v1.1/Datastreams(26417)/Observations?$filter=phenomenonTime%20ge%202026-12-06T23:00:00Z%20and%20phenomenonTime%20lt%202026-12-13T23:00:00Z&$select=@iot.id,phenomenonTime,resultTime,result,resultQuality&$orderby=phenomenonTime%20asc&$count=true&$top=700>) | 09:24:04 | 90,820 | `a1a1da641db43452f144e5a66361ed831ce3d8635664e4ecb69f7a152d9e7458` |

Changes include selecting one station and one week, converting the four returned observation fields to [CSV](observations.csv), binding station metadata in [prepare.py](../../urban_mcp_sensor/prepare.py) and calculating time differences, coverage and rolling sums. No geometry or spatial join is used. The 672 raw observation identifiers, interval strings, result timestamps and integer counts are unchanged. The UTF-8 table with LF line endings has SHA-256 `0183d5757106b07b0d49ce33a7f6c9692f7e06fe196269a93587bcfdab473244`.

The catalog describes limited retention of quarter-hour values and potential retrospective updates. The public queries can return different bytes later. Routine tests use the attributed extract offline.
