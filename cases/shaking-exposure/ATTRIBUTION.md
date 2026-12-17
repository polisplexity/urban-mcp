# Data credits and changes

## Metro station points

Sistema de Transporte Colectivo, Secretaría de Movilidad (SEMOVI), Gobierno de la Ciudad de México. [Ubicación de líneas y estaciones del Sistema de Transporte Colectivo Metro](https://datos.cdmx.gob.mx/dataset/lineas-y-estaciones-del-metro), [KMZ resource](https://datos.cdmx.gob.mx/dataset/1b014317-ddb1-46c7-ac79-7330c652abe3/resource/b9b61c06-8325-4df1-85c6-10c3aa7af1ac/download/b9b61c06-8325-4df1-85c6-10c3aa7af1ac.zip), last modified 28 August 2026, accessed 17 December 2026. The portal marks this dataset CC-BY-4.0-ESP, [Creative Commons Attribution 4.0 International](https://creativecommons.org/licenses/by/4.0/deed.es).

`stops.csv` is an adapted extract. We kept the line-stop ID, line, sequence, published name and point longitude and latitude, renamed columns and converted KML to CSV. We omitted the line shapes and other fields. We added modelled shaking estimates only in the derived results. Preserve this credit, license link and change notice when sharing the station data or derived tables.

## Historical shaking

U.S. Geological Survey, [ShakeMap Atlas v4](https://earthquake.usgs.gov/data/shakemap/atlas/), [event us2000ar20](https://earthquake.usgs.gov/earthquakes/eventpage/us2000ar20), 19 September 2017. [Atlas grid version 1](https://earthquake.usgs.gov/product/shakemap/us2000ar20/atlas/1594399976203/download/grid.xml), accessed 17 December 2026. USGS-produced scientific data are [in the public domain in the United States](https://www.usgs.gov/faqs/what-usgs-policy-release-scientific-data-are-any-usgs-products-restricted). Only the USGS numerical grid is used, with no third-party map graphics or individual reports.

`grid.json` is a rectangular subset of the published node coordinates and modelled Modified Mercalli intensities. We stored intensity in integer tenths and ordered rows south to north. No interpolation or hazard recalculation was applied.

The repository code license does not replace the source data terms. Neither publisher endorses this analysis.
